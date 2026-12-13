"""데모 쇼핑몰의 핵심 로직. MCP와 무관하게 테스트할 수 있도록 분리했다.

상태(장바구니, 주문, 재고)는 data_dir/shop_state.json 에 저장되어 서버를 다시 켜도 유지된다.
주문은 에이전트가 '확정 대기' 상태로만 만들 수 있고, 확정은 사람이 CLI로 한다 (사람 승인 원칙).
"""

from __future__ import annotations

import copy
import json
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path
from typing import Any

SORTS = ("relevance", "price_asc", "price_desc", "rating")


class ShopError(ValueError):
    """에이전트에게 그대로 돌려줄 수 있는 사용자 오류."""


def load_catalog() -> dict[str, Any]:
    text = resources.files("agent_ready_lab.shop").joinpath("catalog.json").read_text(encoding="utf-8")
    return json.loads(text)


def now() -> str:
    return datetime.now(UTC).astimezone().isoformat(timespec="seconds")


def won(n: int) -> str:
    return f"{n:,}원"


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    return digits[:3] + "****" + digits[-4:] if len(digits) >= 8 else "****"


def norm_size(size: str | int) -> str:
    s = str(size).strip()
    return s if s.isdigit() else s.upper()


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[\s,./·]+", text.lower()) if t]


@dataclass
class Store:
    state_path: Path
    catalog: dict[str, Any]
    state: dict[str, Any]

    @classmethod
    def open(cls, data_dir: Path) -> Store:
        catalog = load_catalog()
        path = data_dir / "shop_state.json"
        if path.exists():
            state = json.loads(path.read_text(encoding="utf-8"))
        else:
            state = cls.fresh_state(catalog)
        return cls(path, catalog, state)

    @staticmethod
    def fresh_state(catalog: dict[str, Any]) -> dict[str, Any]:
        return {
            "stock": {p["id"]: copy.deepcopy(p["stock"]) for p in catalog["products"]},
            "cart": [],
            "orders": {},
        }

    def save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")

    def reset(self) -> None:
        self.state = self.fresh_state(self.catalog)
        self.save()

    # ---------- 조회 ----------

    @property
    def info(self) -> dict[str, Any]:
        return self.catalog["store"]

    def product(self, product_id: str) -> dict[str, Any]:
        for p in self.catalog["products"]:
            if p["id"].lower() == product_id.strip().lower():
                return p
        raise ShopError(f"상품 '{product_id}' 을(를) 찾을 수 없습니다. search_products 로 먼저 검색하세요.")

    def stock_of(self, product_id: str) -> dict[str, int]:
        return self.state["stock"][self.product(product_id)["id"]]

    def summary(self, p: dict[str, Any]) -> dict[str, Any]:
        stock = self.stock_of(p["id"])
        return {
            "id": p["id"],
            "name": p["name"],
            "brand": p["brand"],
            "category": p["category"],
            "price": p["price"],
            "price_text": won(p["price"]),
            "rating": p["rating"],
            "reviews": p["reviews"],
            "in_stock_sizes": [s for s, q in stock.items() if q > 0],
        }

    def detail(self, product_id: str) -> dict[str, Any]:
        p = self.product(product_id)
        return {
            **self.summary(p),
            "description": p["description"],
            "tags": p["tags"],
            "stock_by_size": self.stock_of(p["id"]),
        }

    def search(
        self,
        query: str = "",
        category: str | None = None,
        min_price: int | None = None,
        max_price: int | None = None,
        size: str | None = None,
        sort: str = "relevance",
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        if sort not in SORTS:
            raise ShopError(f"sort 는 {', '.join(SORTS)} 중 하나여야 합니다.")
        words = _tokens(query)
        scored = []
        for p in self.catalog["products"]:
            if category and category.strip() not in p["category"]:
                continue
            if min_price is not None and p["price"] < min_price:
                continue
            if max_price is not None and p["price"] > max_price:
                continue
            if size and self.stock_of(p["id"]).get(norm_size(size), 0) <= 0:
                continue
            haystack = " ".join([p["name"], p["brand"], p["category"], p["description"], *p["tags"]]).lower()
            score = sum(1 for w in words if w in haystack)
            if words and score == 0:
                continue
            scored.append((score, p))
        key = {
            "relevance": lambda sp: (-sp[0], -sp[1]["rating"]),
            "price_asc": lambda sp: sp[1]["price"],
            "price_desc": lambda sp: -sp[1]["price"],
            "rating": lambda sp: -sp[1]["rating"],
        }[sort]
        scored.sort(key=key)
        return [self.summary(p) for _, p in scored[: max(1, min(limit, 20))]]

    # ---------- 장바구니 ----------

    def add_to_cart(self, product_id: str, size: str, quantity: int = 1) -> dict[str, Any]:
        p = self.product(product_id)
        size = norm_size(size)
        stock = self.stock_of(p["id"])
        if size not in stock:
            raise ShopError(f"{p['name']} 에는 '{size}' 사이즈가 없습니다. 가능한 사이즈: {', '.join(stock)}")
        if quantity < 1 or quantity > 10:
            raise ShopError("수량은 1~10 사이여야 합니다.")
        in_cart = sum(i["quantity"] for i in self.state["cart"] if i["product_id"] == p["id"] and i["size"] == size)
        if stock[size] < in_cart + quantity:
            raise ShopError(f"{p['name']} {size} 재고가 부족합니다 (재고 {stock[size]}개, 장바구니 {in_cart}개).")
        for item in self.state["cart"]:
            if item["product_id"] == p["id"] and item["size"] == size:
                item["quantity"] += quantity
                break
        else:
            self.state["cart"].append({"product_id": p["id"], "size": size, "quantity": quantity})
        self.save()
        return self.cart()

    def remove_from_cart(self, product_id: str, size: str) -> dict[str, Any]:
        p = self.product(product_id)
        before = len(self.state["cart"])
        size = norm_size(size)
        self.state["cart"] = [i for i in self.state["cart"] if not (i["product_id"] == p["id"] and i["size"] == size)]
        if len(self.state["cart"]) == before:
            raise ShopError("장바구니에 해당 상품·사이즈가 없습니다.")
        self.save()
        return self.cart()

    def _priced(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        lines, subtotal = [], 0
        for i in items:
            p = self.product(i["product_id"])
            amount = p["price"] * i["quantity"]
            subtotal += amount
            lines.append({**i, "name": p["name"], "unit_price": p["price"], "amount": amount})
        threshold, fee = self.info["free_shipping_threshold"], self.info["shipping_fee"]
        shipping = 0 if subtotal == 0 or subtotal >= threshold else fee
        return {
            "items": lines,
            "subtotal": subtotal,
            "shipping": shipping,
            "total": subtotal + shipping,
            "total_text": won(subtotal + shipping),
        }

    def cart(self) -> dict[str, Any]:
        return self._priced(self.state["cart"])

    # ---------- 주문 ----------

    def prepare_checkout(self, customer_name: str, phone: str, address: str) -> dict[str, Any]:
        if not self.state["cart"]:
            raise ShopError("장바구니가 비어 있습니다.")
        if not customer_name.strip() or not address.strip() or len(re.sub(r"\D", "", phone)) < 8:
            raise ShopError("이름, 연락처(숫자 8자리 이상), 주소를 모두 입력해야 합니다.")
        order_id = "ORD-" + secrets.token_hex(3).upper()
        priced = self.cart()
        self.state["orders"][order_id] = {
            "id": order_id,
            "status": "확정 대기",
            "created_at": now(),
            "customer": {"name": customer_name.strip(), "phone": phone.strip(), "address": address.strip()},
            **priced,
        }
        self.state["cart"] = []
        self.save()
        return {
            "order_id": order_id,
            "status": "확정 대기",
            "total_text": priced["total_text"],
            "next_step": (
                "주문은 아직 확정되지 않았습니다. 결제·확정은 사용자가 직접 해야 합니다 "
                f"(데모: 터미널에서 `demo-shop confirm {order_id}`)."
            ),
        }

    def attach_activity(self, order_id: str, activity: dict[str, Any]) -> None:
        self.order(order_id)["agent_activity"] = activity
        self.save()

    def order(self, order_id: str) -> dict[str, Any]:
        o = self.state["orders"].get(order_id.strip().upper())
        if not o:
            raise ShopError(f"주문 '{order_id}' 이(가) 없습니다.")
        return o

    def order_status(self, order_id: str) -> dict[str, Any]:
        o = self.order(order_id)
        return {
            "order_id": o["id"],
            "status": o["status"],
            "total_text": o["total_text"],
            "items": [f"{i['name']} {i['size']} x{i['quantity']}" for i in o["items"]],
        }

    def confirm(self, order_id: str) -> dict[str, Any]:
        """사람이 확정한다: 재고를 다시 확인하고 차감한다."""
        o = self.order(order_id)
        if o["status"] != "확정 대기":
            raise ShopError(f"주문 {o['id']} 은(는) 이미 '{o['status']}' 상태입니다.")
        for i in o["items"]:
            if self.state["stock"][i["product_id"]].get(i["size"], 0) < i["quantity"]:
                raise ShopError(f"{i['name']} {i['size']} 재고가 부족해 확정할 수 없습니다.")
        for i in o["items"]:
            self.state["stock"][i["product_id"]][i["size"]] -= i["quantity"]
        o["status"] = "확정"
        o["confirmed_at"] = now()
        self.save()
        return o

    def cancel(self, order_id: str) -> dict[str, Any]:
        o = self.order(order_id)
        if o["status"] != "확정 대기":
            raise ShopError(f"주문 {o['id']} 은(는) '{o['status']}' 상태라 취소할 수 없습니다.")
        o["status"] = "취소"
        self.save()
        return o
