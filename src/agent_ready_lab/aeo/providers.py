"""질문을 에이전트에게 묻는 방법.

- claude-cli: 설치된 Claude Code(`claude -p`)로 묻는다. API 키가 필요 없다.
  프로젝트의 CLAUDE.md 등이 답에 섞이지 않도록 빈 임시 폴더에서 실행한다.
- 수동(manual): ChatGPT·제미나이·뮤즈 등 앱에서 직접 물어본 답을 CSV 로 받아 들인다.
"""

from __future__ import annotations

import csv
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterable
from pathlib import Path

from .core import Answer


def find_claude() -> str | None:
    return shutil.which("claude") or shutil.which("claude.cmd")


def ask_claude_cli(question: str, web: bool = False, timeout: int = 240) -> str:
    exe = find_claude()
    if not exe:
        raise RuntimeError("`claude` CLI 를 찾지 못했습니다. Claude Code 를 설치하거나 수동 모드를 쓰세요.")
    cmd = [exe, "-p", question, "--output-format", "text"]
    if web:
        cmd += ["--allowedTools", "WebSearch,WebFetch"]
    with tempfile.TemporaryDirectory(prefix="aeo-") as empty:
        proc = subprocess.run(
            cmd, cwd=empty, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout
        )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip()[:300] or f"종료 코드 {proc.returncode}")
    return proc.stdout.strip()


def run_questions(
    questions: Iterable[str],
    agent: str,
    ask: Callable[[str], str],
    on_progress: Callable[[int, str, Answer], None] | None = None,
) -> list[Answer]:
    out = []
    for i, q in enumerate(questions, 1):
        try:
            a = Answer(question=q, agent=agent, text=ask(q))
        except Exception as e:  # 한 질문이 실패해도 나머지는 계속한다
            a = Answer(question=q, agent=agent, text="", error=str(e))
        out.append(a)
        if on_progress:
            on_progress(i, q, a)
    return out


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
                out.append(Answer(question=row[0].strip(), agent=agent.strip(), text=text.strip()))
    return out
