"""에이전트 요청 로그 (data_dir/agent_requests.jsonl) 와 요약 통계.

'에이전트 연결' 앱의 3단계 기능(에이전트별 유입·전환 대시보드)을 미리 체험하기 위한 것이다.
연락처 같은 개인정보는 로그에 남기기 전에 가린다.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .store import mask_phone, now

FUNNEL = ("search_products", "add_to_cart", "prepare_checkout", "confirmed")


def log_path(data_dir: Path) -> Path:
    return data_dir / "agent_requests.jsonl"


def scrub(args: dict[str, Any]) -> dict[str, Any]:
    out = dict(args)
    if "phone" in out:
        out["phone"] = mask_phone(str(out["phone"]))
    for k in ("customer_name", "address"):
        if k in out:
            out[k] = "(가림)"
    return out


def record(data_dir: Path, agent: str, tool: str, args: dict[str, Any], ok: bool, note: str = "") -> None:
    entry = {"ts": now(), "agent": agent, "tool": tool, "args": scrub(args), "ok": ok}
    if note:
        entry["note"] = note
    with log_path(data_dir).open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read(data_dir: Path) -> list[dict[str, Any]]:
    p = log_path(data_dir)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def stats(entries: list[dict[str, Any]], confirmed_orders: int = 0) -> dict[str, Any]:
    by_agent = Counter(e["agent"] for e in entries)
    by_tool = Counter(e["tool"] for e in entries)
    blocked = sum(1 for e in entries if e.get("note") == "blocked")
    queries = Counter(
        e["args"].get("query", "").strip()
        for e in entries
        if e["tool"] == "search_products" and e["args"].get("query", "").strip()
    )
    funnel = {t: sum(1 for e in entries if e["tool"] == t and e["ok"]) for t in FUNNEL[:-1]}
    funnel["confirmed"] = confirmed_orders
    return {
        "total": len(entries),
        "blocked": blocked,
        "by_agent": by_agent.most_common(),
        "by_tool": by_tool.most_common(),
        "top_queries": queries.most_common(10),
        "funnel": funnel,
    }
