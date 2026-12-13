"""데모 쇼핑몰 MCP 서버.

AI 에이전트(Claude Code, Claude Desktop 등)가 이 서버에 연결하면 상품을 검색하고, 장바구니에 담고,
주문서를 '확정 대기' 상태로 만들 수 있다. 확정은 사람이 `demo-shop confirm` 으로 한다.

정책(차단·허용) 실험:
    DEMO_SHOP_BLOCKED_AGENTS="claude-code,cursor"   이름에 포함되면 차단
    DEMO_SHOP_ALLOWED_AGENTS="claude-code"          설정하면 이 목록만 허용
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import Context, MCPServer

from ..paths import data_dir as default_data_dir
from . import agentlog
from .store import ShopError, Store

INSTRUCTIONS = """\
데모 러닝샵(가상 매장) 의 상품 검색·장바구니·주문 준비 도구입니다.
- 상품을 추천할 때는 search_products 로 실제 재고가 있는 상품만 고르세요.
- 사이즈가 필요한 상품은 사용자에게 사이즈를 확인한 뒤 add_to_cart 를 호출하세요.
- prepare_checkout 은 주문을 '확정 대기' 로만 만듭니다. 결제·확정은 사용자가 직접 해야 하며,
  에이전트가 주문이 완료됐다고 말하면 안 됩니다.
"""


def agent_name(ctx: Context | None) -> str:
    """연결한 MCP 클라이언트(에이전트)의 이름. 알 수 없으면 'unknown'."""
    try:
        params = ctx.session.client_params  # type: ignore[union-attr]
        info = getattr(params, "client_info", None) or getattr(params, "clientInfo", None)
        name = getattr(info, "name", None)
        return str(name) if name else "unknown"
    except Exception:
        return "unknown"


def _env_list(name: str) -> list[str]:
    return [x.strip().lower() for x in os.environ.get(name, "").split(",") if x.strip()]


def blocked_reason(agent: str) -> str | None:
    a = agent.lower()
    allowed = _env_list("DEMO_SHOP_ALLOWED_AGENTS")
    if allowed and not any(x in a for x in allowed):
        return f"이 매장은 승인된 에이전트만 허용합니다 (현재 에이전트: {agent})."
    if any(x in a for x in _env_list("DEMO_SHOP_BLOCKED_AGENTS")):
        return f"이 매장은 '{agent}' 에이전트의 접근을 차단했습니다."
    return None


def build_server(data_dir: Path | None = None) -> MCPServer:
    ddir = data_dir or default_data_dir()
    server = MCPServer(name="demo-running-shop", title="데모 러닝샵", instructions=INSTRUCTIONS)

    def handle(ctx: Context | None, tool: str, args: dict[str, Any], fn: Callable[[Store], Any]) -> dict[str, Any]:
        agent = agent_name(ctx)
        reason = blocked_reason(agent)
        if reason:
            agentlog.record(ddir, agent, tool, args, ok=False, note="blocked")
            return {"ok": False, "error": reason}
        store = Store.open(ddir)
        try:
            result = fn(store)
        except ShopError as e:
            agentlog.record(ddir, agent, tool, args, ok=False, note=str(e))
            return {"ok": False, "error": str(e)}
        agentlog.record(ddir, agent, tool, args, ok=True)
        if tool == "prepare_checkout":
            # 사람이 결재(확정)할 때 볼 수 있도록, 이 주문을 만든 에이전트 사용량을 주문에 붙인다.
            activity = agentlog.activity_for_checkout(agentlog.read(ddir), agent)
            store.attach_activity(result["order_id"], activity)
        return {"ok": True, "result": result}

    @server.tool(title="매장 정보")
    def get_store_info(ctx: Context) -> dict[str, Any]:
        """매장 소개, 배송비·무료배송 기준, 교환·반품 정책, 고객센터 시간을 알려 준다."""
        return handle(ctx, "get_store_info", {}, lambda s: s.info)

    @server.tool(title="상품 검색")
    def search_products(
        ctx: Context,
        query: str = "",
        category: str | None = None,
        min_price: int | None = None,
        max_price: int | None = None,
        size: str | None = None,
        sort: str = "relevance",
        limit: int = 5,
    ) -> dict[str, Any]:
        """상품을 검색한다.

        query: 검색어 (예: "쿠션 장거리", "겨울 러닝"). 비우면 전체.
        category: 러닝화 / 러닝웨어 / 액세서리
        min_price, max_price: 원 단위 가격 범위
        size: 이 사이즈 재고가 있는 상품만 (신발 "260", 의류 "M")
        sort: relevance | price_asc | price_desc | rating
        """
        args = {
            "query": query,
            "category": category,
            "min_price": min_price,
            "max_price": max_price,
            "size": size,
            "sort": sort,
            "limit": limit,
        }
        return handle(ctx, "search_products", args, lambda s: s.search(**args))

    @server.tool(title="상품 상세")
    def get_product(ctx: Context, product_id: str) -> dict[str, Any]:
        """상품 상세 설명, 태그, 사이즈별 재고를 알려 준다."""
        return handle(ctx, "get_product", {"product_id": product_id}, lambda s: s.detail(product_id))

    @server.tool(title="장바구니 담기")
    def add_to_cart(ctx: Context, product_id: str, size: str, quantity: int = 1) -> dict[str, Any]:
        """장바구니에 상품을 담는다. 사이즈는 사용자에게 확인한 값을 넣는다."""
        args = {"product_id": product_id, "size": size, "quantity": quantity}
        return handle(ctx, "add_to_cart", args, lambda s: s.add_to_cart(product_id, size, quantity))

    @server.tool(title="장바구니 보기")
    def view_cart(ctx: Context) -> dict[str, Any]:
        """장바구니 상품, 합계, 배송비, 결제 예정 금액을 보여 준다."""
        return handle(ctx, "view_cart", {}, lambda s: s.cart())

    @server.tool(title="장바구니에서 빼기")
    def remove_from_cart(ctx: Context, product_id: str, size: str) -> dict[str, Any]:
        """장바구니에서 해당 상품·사이즈를 뺀다."""
        args = {"product_id": product_id, "size": size}
        return handle(ctx, "remove_from_cart", args, lambda s: s.remove_from_cart(product_id, size))

    @server.tool(title="주문서 만들기 (확정 대기)")
    def prepare_checkout(ctx: Context, customer_name: str, phone: str, address: str) -> dict[str, Any]:
        """장바구니로 주문서를 '확정 대기' 상태로 만든다. 결제·확정은 사용자가 직접 해야 한다."""
        args = {"customer_name": customer_name, "phone": phone, "address": address}
        return handle(ctx, "prepare_checkout", args, lambda s: s.prepare_checkout(customer_name, phone, address))

    @server.tool(title="주문 상태")
    def get_order_status(ctx: Context, order_id: str) -> dict[str, Any]:
        """주문 번호로 주문 상태(확정 대기 / 확정 / 취소)를 확인한다."""
        return handle(ctx, "get_order_status", {"order_id": order_id}, lambda s: s.order_status(order_id))

    return server
