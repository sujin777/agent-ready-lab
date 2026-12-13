"""AI 사용량 집계와 누적 장부(data_dir/usage.jsonl).

리포트에는 이번 실행의 사용량을, `aeo usage` 에는 월별 누적 사용량을 보여 준다.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..paths import data_dir
from .core import Answer

BILLING_LABEL = {
    "api": "사용량 과금 (API)",
    "subscription": "구독 (금액은 API 정가 환산, 실제 청구 아님)",
    "local": "로컬 모델 (0원)",
    "": "기록 없음",
}


def ledger_path() -> Path:
    return data_dir() / "usage.jsonl"


def record(answers: list[Answer], run_name: str) -> None:
    with ledger_path().open("a", encoding="utf-8") as f:
        for a in answers:
            if a.error or a.provider in ("", "manual"):
                continue
            entry = {k: v for k, v in asdict(a).items() if k not in ("text", "question")}
            entry["run"] = run_name
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_ledger() -> list[dict[str, Any]]:
    p = ledger_path()
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def summarize(items: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """key 별 호출 수, 토큰, 비용 합계. 비용을 모르는 호출이 있으면 cost_known=False."""
    groups: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"calls": 0, "input": 0, "output": 0, "cached": 0, "cost": 0.0, "unknown_cost": 0, "billing": set()}
    )
    for it in items:
        g = groups[str(it.get(key) or "-")]
        g["calls"] += 1
        g["input"] += int(it.get("input_tokens") or 0)
        g["output"] += int(it.get("output_tokens") or 0)
        g["cached"] += int(it.get("cached_tokens") or 0)
        if it.get("cost_usd") is None:
            g["unknown_cost"] += 1
        else:
            g["cost"] += float(it["cost_usd"])
        g["billing"].add(it.get("billing") or "")
    out = []
    for name, g in sorted(groups.items()):
        out.append(
            {
                key: name,
                **{k: g[k] for k in ("calls", "input", "output", "cached", "unknown_cost")},
                "cost": round(g["cost"], 4),
                "billing": ", ".join(BILLING_LABEL.get(b, b) for b in sorted(g["billing"])),
            }
        )
    return out


def answer_usage(answers: list[Answer]) -> list[dict[str, Any]]:
    """리포트용: 에이전트별 이번 실행 사용량 (수동 입력·오류 제외)."""
    rows = [asdict(a) for a in answers if not a.error and a.provider not in ("", "manual")]
    return summarize(rows, "agent")


def fmt_cost(row: dict[str, Any]) -> str:
    if row["unknown_cost"] and row["unknown_cost"] == row["calls"]:
        return "단가 미설정"
    text = f"${row['cost']:.4f}"
    if row["unknown_cost"]:
        text += f" (+단가 미설정 {row['unknown_cost']}건)"
    return text
