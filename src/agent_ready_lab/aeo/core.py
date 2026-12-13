"""AEO(Agent Engine Optimization) 진단의 데이터 구조, 질문 파일, 언급 분석."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml


@dataclass
class QuestionSet:
    industry: str
    brand: str
    aliases: list[str]
    competitors: list[str]
    questions: list[str]

    @classmethod
    def load(cls, path: Path, brand: str | None = None, competitors: list[str] | None = None) -> QuestionSet:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        questions = [str(q).strip() for q in data.get("questions") or [] if str(q).strip()]
        if not questions:
            raise ValueError(f"{path}: questions 가 비어 있습니다")
        qs = cls(
            industry=str(data.get("industry", "")),
            brand=str(brand or data.get("brand") or "").strip(),
            aliases=[str(a) for a in data.get("aliases") or []] if not brand else [],
            competitors=competitors if competitors is not None else [str(c) for c in data.get("competitors") or []],
            questions=questions,
        )
        if not qs.brand:
            raise ValueError("진단할 brand 가 없습니다 (질문 파일의 brand 또는 --brand)")
        return qs


@dataclass
class Answer:
    question: str
    agent: str
    text: str
    ts: str = field(default_factory=lambda: datetime.now(UTC).astimezone().isoformat(timespec="seconds"))
    error: str = ""
    # AI 사용량. 예전 결과 파일에는 없으므로 기본값을 둔다.
    provider: str = ""
    model: str = ""
    billing: str = ""  # api(사용량 과금) / subscription(구독, 금액은 API 환산) / local(로컬 모델, 0원)
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float | None = None  # 모르면 None (단가 미설정)


def save_answers(path: Path, answers: list[Answer]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for a in answers:
            f.write(json.dumps(asdict(a), ensure_ascii=False) + "\n")


def load_answers(paths: list[Path]) -> list[Answer]:
    out = []
    for p in paths:
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append(Answer(**json.loads(line)))
    return out


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def find_mentions(text: str, names: dict[str, list[str]]) -> list[tuple[str, int]]:
    """text 안에서 각 이름(별칭 포함)이 처음 나온 위치. 띄어쓰기 차이는 무시한다.

    names: {대표 이름: [대표 이름, 별칭...]}. 위치 순으로 정렬해 돌려준다.
    """
    hay = _norm(text)
    found = []
    for key, variants in names.items():
        positions = [hay.find(_norm(v)) for v in variants if _norm(v)]
        positions = [p for p in positions if p >= 0]
        if positions:
            found.append((key, min(positions)))
    return sorted(found, key=lambda x: x[1])


@dataclass
class Row:
    question: str
    agent: str
    mentioned: bool
    rank: int | None  # 언급된 이름들 중 우리 브랜드의 순서 (1부터)
    mentioned_names: list[str]
    snippet: str
    error: str = ""


def snippet_around(text: str, needles: list[str], width: int = 70) -> str:
    flat = re.sub(r"\s+", " ", text).strip()
    low = flat.lower()
    for n in needles:
        i = low.find(n.lower())
        if i >= 0:
            a, b = max(0, i - width), min(len(flat), i + len(n) + width)
            return ("…" if a else "") + flat[a:b] + ("…" if b < len(flat) else "")
    return flat[: width * 2] + ("…" if len(flat) > width * 2 else "")


def analyze(qs: QuestionSet, answers: list[Answer]) -> dict[str, Any]:
    names = {qs.brand: [qs.brand, *qs.aliases]}
    names.update({c: [c] for c in qs.competitors if c != qs.brand})
    rows: list[Row] = []
    for a in answers:
        if a.error:
            rows.append(Row(a.question, a.agent, False, None, [], "", a.error))
            continue
        found = [k for k, _ in find_mentions(a.text, names)]
        mentioned = qs.brand in found
        rows.append(
            Row(
                question=a.question,
                agent=a.agent,
                mentioned=mentioned,
                rank=found.index(qs.brand) + 1 if mentioned else None,
                mentioned_names=found,
                snippet=snippet_around(a.text, names[qs.brand] if mentioned else []),
            )
        )

    agents = sorted({r.agent for r in rows})
    per_agent = {}
    for ag in agents:
        rs = [r for r in rows if r.agent == ag and not r.error]
        hits = [r for r in rs if r.mentioned]
        share: dict[str, int] = {}
        for r in rs:
            for n in r.mentioned_names:
                share[n] = share.get(n, 0) + 1
        per_agent[ag] = {
            "answered": len(rs),
            "errors": sum(1 for r in rows if r.agent == ag and r.error),
            "mentioned": len(hits),
            "mention_rate": round(100 * len(hits) / len(rs), 1) if rs else 0.0,
            "avg_rank": round(sum(r.rank for r in hits) / len(hits), 2) if hits else None,
            "share_of_voice": sorted(share.items(), key=lambda kv: -kv[1]),
        }
    return {"question_set": asdict(qs), "agents": agents, "per_agent": per_agent, "rows": [asdict(r) for r in rows]}
