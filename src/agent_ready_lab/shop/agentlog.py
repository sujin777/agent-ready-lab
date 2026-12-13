"""에이전트 요청 로그 (data_dir/agent_requests.jsonl) 와 요약 통계.

'에이전트 연결' 앱의 3단계 기능(에이전트별 유입·전환 대시보드)을 미리 체험하기 위한 것이다.
연락처 같은 개인정보는 로그에 남기기 전에 가린다.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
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


TOOL_LABEL = {
    "get_store_info": "매장 정보",
    "search_products": "검색",
    "get_product": "상세",
    "add_to_cart": "담기",
    "view_cart": "장바구니",
    "remove_from_cart": "빼기",
    "prepare_checkout": "주문서",
    "get_order_status": "주문 상태",
}


def activity_for_checkout(entries: list[dict[str, Any]], agent: str) -> dict[str, Any]:
    """방금 주문서를 만든 에이전트가 그 주문까지 쓴 사용량.

    같은 에이전트의 직전 주문서 이후부터 이번 주문서까지의 요청을 센다.
    (매장은 에이전트의 토큰 사용량을 알 수 없으므로 매장에 보낸 요청을 기준으로 한다.)
    """
    mine = [e for e in entries if e["agent"] == agent]
    checkouts = [i for i, e in enumerate(mine) if e["tool"] == "prepare_checkout" and e["ok"]]
    start = checkouts[-2] + 1 if len(checkouts) >= 2 else 0
    window = mine[start:]
    tools = Counter(e["tool"] for e in window)
    queries = [e["args"].get("query", "") for e in window if e["tool"] == "search_products"]
    first, last = window[0]["ts"], window[-1]["ts"]
    return {
        "agent": agent,
        "requests": len(window),
        "failed": sum(1 for e in window if not e["ok"]),
        "by_tool": dict(tools),
        "queries": [q for q in queries if q],
        "first_ts": first,
        "last_ts": last,
        "seconds": int((datetime.fromisoformat(last) - datetime.fromisoformat(first)).total_seconds()),
    }


def describe_activity(a: dict[str, Any]) -> str:
    tools = ", ".join(f"{TOOL_LABEL.get(t, t)} {n}" for t, n in a["by_tool"].items())
    mins, secs = divmod(a["seconds"], 60)
    parts = [
        f"에이전트 {a['agent']}",
        f"요청 {a['requests']}회 ({tools})",
        f"실패 {a['failed']}회" if a["failed"] else "",
        f"검색어: {' / '.join(a['queries'])}" if a["queries"] else "",
        f"소요 {mins}분 {secs}초" if mins else f"소요 {secs}초",
    ]
    return " · ".join(p for p in parts if p)
