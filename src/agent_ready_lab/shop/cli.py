"""demo-shop: 데모 쇼핑몰 MCP 서버 실행과 관리 명령."""

from __future__ import annotations

import argparse
import sys
import unicodedata

from ..paths import data_dir
from . import agentlog
from .store import ShopError, Store, won


def pad(text: str, width: int) -> str:
    """한글 등 전각 문자를 2칸으로 계산해 왼쪽 정렬한다."""
    w = sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)
    return text + " " * max(0, width - w)


def _orders(store: Store) -> int:
    orders = list(store.state["orders"].values())
    if not orders:
        print("주문이 없습니다.")
        return 0
    for o in orders:
        items = ", ".join(f"{i['name']} {i['size']} x{i['quantity']}" for i in o["items"])
        act = o.get("agent_activity")
        who = f"  ← {act['agent']} 요청 {act['requests']}회" if act else ""
        print(f"{o['id']}  [{o['status']}]  {won(o['total'])}  {o['created_at']}  {items}{who}")
    return 0


def _stats(store: Store) -> int:
    confirmed = sum(1 for o in store.state["orders"].values() if o["status"] == "확정")
    s = agentlog.stats(agentlog.read(data_dir()), confirmed)
    print(f"에이전트 요청 {s['total']}건 (차단 {s['blocked']}건)\n")
    print("에이전트별:")
    for name, n in s["by_agent"] or [("-", 0)]:
        print(f"  {pad(name, 30)} {n}")
    print("\n도구별:")
    for name, n in s["by_tool"] or [("-", 0)]:
        print(f"  {pad(name, 30)} {n}")
    print("\n많이 검색한 말:")
    for q, n in s["top_queries"] or [("-", 0)]:
        print(f"  {pad(q, 30)} {n}")
    confirmed_acts = [
        o["agent_activity"] for o in store.state["orders"].values() if o["status"] == "확정" and o.get("agent_activity")
    ]
    if confirmed_acts:
        avg = sum(a["requests"] for a in confirmed_acts) / len(confirmed_acts)
        print(f"\n확정 주문 {len(confirmed_acts)}건의 주문당 평균 에이전트 요청: {avg:.1f}회")
    f = s["funnel"]
    print(
        f"\n전환 흐름: 검색 {f['search_products']} → 담기 {f['add_to_cart']} "
        f"→ 주문서 {f['prepare_checkout']} → 확정 {f['confirmed']}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="demo-shop", description="에이전트 연결 데모 쇼핑몰")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="MCP 서버 실행 (stdio). 명령 없이 실행해도 같음")
    sub.add_parser("orders", help="주문 목록")
    c = sub.add_parser("confirm", help="주문 확정 (사람 승인)")
    c.add_argument("order_id")
    x = sub.add_parser("cancel", help="확정 대기 주문 취소")
    x.add_argument("order_id")
    sub.add_parser("stats", help="에이전트 요청 통계")
    sub.add_parser("reset", help="장바구니·주문·재고·로그 초기화")
    sub.add_parser("where", help="데이터 저장 위치 출력")
    args = parser.parse_args(argv)

    if args.cmd in (None, "serve"):
        from .server import build_server

        build_server().run()
        return 0

    store = Store.open(data_dir())
    try:
        if args.cmd == "orders":
            return _orders(store)
        if args.cmd == "confirm":
            o = store.confirm(args.order_id)
            print(f"주문 {o['id']} 확정 완료 ({won(o['total'])}). 재고를 차감했습니다.")
            act = o.get("agent_activity")
            if act:
                print(f"이 주문의 AI 에이전트 사용량: {agentlog.describe_activity(act)}")
            else:
                print("이 주문의 AI 에이전트 사용량: 기록 없음")
        elif args.cmd == "cancel":
            o = store.cancel(args.order_id)
            print(f"주문 {o['id']} 취소했습니다.")
        elif args.cmd == "stats":
            return _stats(store)
        elif args.cmd == "reset":
            store.reset()
            agentlog.log_path(data_dir()).unlink(missing_ok=True)
            print("초기화했습니다.")
        elif args.cmd == "where":
            print(data_dir())
    except ShopError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
