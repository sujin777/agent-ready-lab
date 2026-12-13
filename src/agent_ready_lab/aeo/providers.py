"""질문을 에이전트에게 묻는 방법과, 그때 쓴 AI 사용량.

- claude-cli: 설치된 Claude Code(`claude -p`)로 묻는다. API 키가 필요 없다.
  답과 함께 토큰 사용량과 비용(API 정가 환산)을 받는다.
  프로젝트의 CLAUDE.md 등이 답에 섞이지 않도록 빈 임시 폴더에서 실행한다.
- openai: OpenAI 호환 API (ChatGPT API 등). 사용한 만큼 과금된다. 단가를 넣으면 금액을 계산한다.
- ollama: 내 컴퓨터의 로컬 모델 (OpenAI 호환 주소 사용). 비용 0원.
- 수동(manual): 앱에서 직접 물어본 답을 CSV 로 받아 들인다.
"""

from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from .core import Answer

OPENAI_URL = "https://api.openai.com/v1"
OLLAMA_URL = "http://localhost:11434/v1"


@dataclass
class Reply:
    text: str
    provider: str
    model: str = ""
    billing: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float | None = None


@dataclass
class Prices:
    """USD / 100만 토큰. 요금은 자주 바뀌므로 기본값을 두지 않고 사용자가 넣는다."""

    input: float | None = None
    output: float | None = None

    def cost(self, input_tokens: int, output_tokens: int) -> float | None:
        if self.input is None or self.output is None:
            return None
        return round((input_tokens * self.input + output_tokens * self.output) / 1_000_000, 6)


def find_claude() -> str | None:
    return shutil.which("claude") or shutil.which("claude.cmd")


def ask_claude_cli(question: str, web: bool = False, model: str | None = None, timeout: int = 240) -> Reply:
    exe = find_claude()
    if not exe:
        raise RuntimeError("`claude` CLI 를 찾지 못했습니다. Claude Code 를 설치하거나 수동 모드를 쓰세요.")
    cmd = [exe, "-p", question, "--output-format", "json"]
    if web:
        cmd += ["--allowedTools", "WebSearch,WebFetch"]
    if model:
        cmd += ["--model", model]
    with tempfile.TemporaryDirectory(prefix="aeo-") as empty:
        proc = subprocess.run(
            cmd,
            cwd=empty,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    if proc.returncode != 0 and not proc.stdout.strip():
        raise RuntimeError((proc.stderr or "").strip()[:300] or f"종료 코드 {proc.returncode}")
    return parse_claude_json(proc.stdout)


def parse_claude_json(stdout: str) -> Reply:
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"claude 출력이 JSON 이 아닙니다: {stdout.strip()[:200]}") from e
    if data.get("is_error"):
        raise RuntimeError(str(data.get("result") or data.get("subtype") or "claude 오류")[:300])
    usage = data.get("usage") or {}
    models = list((data.get("modelUsage") or {}).keys())
    # ANTHROPIC_API_KEY 로 로그인했으면 API 과금, 아니면 구독(금액은 API 정가 환산)으로 본다.
    billing = "api" if os.environ.get("ANTHROPIC_API_KEY") else "subscription"
    cost = data.get("total_cost_usd")
    return Reply(
        text=str(data.get("result", "")).strip(),
        provider="claude-cli",
        model=", ".join(models),
        billing=billing,
        input_tokens=int(usage.get("input_tokens", 0)) + int(usage.get("cache_creation_input_tokens", 0)),
        output_tokens=int(usage.get("output_tokens", 0)),
        cached_tokens=int(usage.get("cache_read_input_tokens", 0)),
        cost_usd=float(cost) if cost is not None else None,
    )


def ask_openai_compatible(
    question: str,
    model: str,
    base_url: str = OPENAI_URL,
    api_key: str | None = None,
    prices: Prices | None = None,
    local: bool = False,
    timeout: int = 240,
) -> Reply:
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": question}]}).encode("utf-8")
    req = urllib.request.Request(base_url.rstrip("/") + "/chat/completions", data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    if api_key:
        req.add_header("Authorization", f"Bearer {api_key}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"HTTP {e.code}: {detail}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"{base_url} 에 연결하지 못했습니다: {e.reason}") from e
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError(f"응답에 choices 가 없습니다: {str(data)[:200]}")
    usage = data.get("usage") or {}
    inp = int(usage.get("prompt_tokens", 0))
    out = int(usage.get("completion_tokens", 0))
    cached = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0)
    return Reply(
        text=str(choices[0].get("message", {}).get("content", "")).strip(),
        provider="ollama" if local else "openai",
        model=str(data.get("model") or model),
        billing="local" if local else "api",
        input_tokens=inp,
        output_tokens=out,
        cached_tokens=cached,
        cost_usd=0.0 if local else (prices or Prices()).cost(inp, out),
    )


def run_questions(
    questions: Iterable[str],
    agent: str,
    ask: Callable[[str], Reply],
    on_progress: Callable[[int, str, Answer], None] | None = None,
    max_cost_usd: float | None = None,
) -> tuple[list[Answer], str]:
    """질문을 차례로 묻는다. max_cost_usd 에 도달하면 남은 질문은 묻지 않는다.

    (답 목록, 멈춘 이유) 를 돌려준다. 끝까지 물었으면 멈춘 이유는 빈 문자열이다.
    """
    out: list[Answer] = []
    spent = 0.0
    for i, q in enumerate(questions, 1):
        if max_cost_usd is not None and spent >= max_cost_usd:
            return out, f"비용 상한 ${max_cost_usd} 에 도달해 {i - 1}개 질문에서 멈췄습니다 (사용 ${spent:.4f})."
        try:
            r = ask(q)
            a = Answer(
                question=q,
                agent=agent,
                text=r.text,
                provider=r.provider,
                model=r.model,
                billing=r.billing,
                input_tokens=r.input_tokens,
                output_tokens=r.output_tokens,
                cached_tokens=r.cached_tokens,
                cost_usd=r.cost_usd,
            )
            spent += r.cost_usd or 0.0
        except Exception as e:  # noqa: BLE001 - 한 질문이 실패해도 나머지는 계속한다
            a = Answer(question=q, agent=agent, text="", error=str(e))
        out.append(a)
        if on_progress:
            on_progress(i, q, a)
    return out, ""


def write_template(path: Path, questions: list[str], agents: list[str]) -> None:
    """수동 입력용 CSV. 엑셀에서 한글이 깨지지 않도록 UTF-8 BOM 으로 저장한다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["question", *agents])
        for q in questions:
            w.writerow([q, *[""] * len(agents)])


def read_template(path: Path) -> list[Answer]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    if not rows or rows[0][:1] != ["question"]:
        raise ValueError(f"{path}: 첫 줄이 'question,에이전트1,에이전트2...' 형식이 아닙니다")
    agents = rows[0][1:]
    out = []
    for row in rows[1:]:
        if not row or not row[0].strip():
            continue
        for agent, text in zip(agents, row[1:], strict=False):
            if text.strip():
                out.append(Answer(question=row[0].strip(), agent=agent.strip(), text=text.strip(), provider="manual"))
    return out
