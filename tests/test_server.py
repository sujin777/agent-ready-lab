import asyncio
import json

from mcp import Client

from agent_ready_lab.paths import data_dir
from agent_ready_lab.shop import agentlog
from agent_ready_lab.shop.server import build_server


def call(tool, args=None):
    async def go():
        async with Client(build_server(data_dir())) as c:
            r = await c.call_tool(tool, args or {})
            return r.structured_content

    return asyncio.run(go())


def test_tools_are_listed():
    async def go():
        async with Client(build_server(data_dir())) as c:
            return {t.name for t in (await c.list_tools()).tools}

    assert asyncio.run(go()) == {
        "get_store_info",
        "search_products",
        "get_product",
        "add_to_cart",
        "view_cart",
        "remove_from_cart",
        "prepare_checkout",
        "get_order_status",
    }


def test_agent_shopping_flow_and_log():
    r = call("search_products", {"query": "평발 안정화"})
    assert r["ok"] and r["result"][0]["id"] == "RS-105"
    assert call("add_to_cart", {"product_id": "RS-105", "size": "270"})["ok"]
    bad = call("add_to_cart", {"product_id": "RS-105", "size": "999"})
    assert not bad["ok"] and "사이즈" in bad["error"]
    order = call("prepare_checkout", {"customer_name": "홍길동", "phone": "010-1234-5678", "address": "서울"})
    assert order["result"]["status"] == "확정 대기"
    status = call("get_order_status", {"order_id": order["result"]["order_id"]})
    assert status["result"]["status"] == "확정 대기"

    raw = agentlog.log_path(data_dir()).read_text(encoding="utf-8")
    assert "010-1234-5678" not in raw and "홍길동" not in raw and "010****5678" in raw
    s = agentlog.stats(agentlog.read(data_dir()))
    assert s["funnel"] == {"search_products": 1, "add_to_cart": 1, "prepare_checkout": 1, "confirmed": 0}
    assert s["top_queries"] == [("평발 안정화", 1)]


def test_blocked_agent(monkeypatch):
    monkeypatch.setenv("DEMO_SHOP_BLOCKED_AGENTS", "mcp")  # 테스트 클라이언트 이름
    r = call("search_products", {"query": "쿠션"})
    assert not r["ok"] and "차단" in r["error"]
    entry = json.loads(agentlog.log_path(data_dir()).read_text(encoding="utf-8").splitlines()[-1])
    assert entry["note"] == "blocked"


def test_allowlist(monkeypatch):
    monkeypatch.setenv("DEMO_SHOP_ALLOWED_AGENTS", "claude-code")
    r = call("get_store_info")
    assert not r["ok"] and "승인된 에이전트" in r["error"]
    monkeypatch.setenv("DEMO_SHOP_ALLOWED_AGENTS", "claude-code,mcp")
    assert call("get_store_info")["ok"]
