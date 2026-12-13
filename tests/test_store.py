import pytest

from agent_ready_lab.paths import data_dir
from agent_ready_lab.shop.store import ShopError, Store, mask_phone


def store():
    return Store.open(data_dir())


def test_search_filters_and_sorts():
    s = store()
    res = s.search("쿠션", max_price=200000)
    assert [p["id"] for p in res] == ["RS-101", "RS-105"]
    cheap = s.search(category="러닝화", sort="price_asc", limit=2)
    assert cheap[0]["id"] == "RS-106"
    assert all(p["category"] == "러닝화" for p in cheap)
    # 280 사이즈 재고가 없는 RS-101 은 빠진다
    assert "RS-101" not in [p["id"] for p in s.search("쿠션", size="280")]
    # 품절 상품은 재고 사이즈가 비어 있다
    assert s.search("LED")[0]["in_stock_sizes"] == []


def test_search_rejects_unknown_sort():
    with pytest.raises(ShopError):
        store().search(sort="cheapest")


def test_cart_validates_size_and_stock():
    s = store()
    with pytest.raises(ShopError, match="사이즈가 없습니다"):
        s.add_to_cart("RS-101", "300")
    with pytest.raises(ShopError, match="재고가 부족"):
        s.add_to_cart("RS-101", "280")
    s.add_to_cart("RS-102", "270")
    with pytest.raises(ShopError, match="재고가 부족"):
        s.add_to_cart("rs-102", "270")  # 재고 1개, 이미 장바구니에 1개


def test_cart_pricing_and_free_shipping():
    s = store()
    cart = s.add_to_cart("AC-303".replace("303", "302"), "m")  # 18,000원 < 3만 원
    assert cart["shipping"] == 3000 and cart["total"] == 21000
    cart = s.add_to_cart("AC-301", "free")
    assert cart["subtotal"] == 43000 and cart["shipping"] == 0
    cart = s.remove_from_cart("AC-301", "FREE")
    assert len(cart["items"]) == 1


def test_checkout_requires_human_confirmation():
    s = store()
    s.add_to_cart("RS-103", "260", 2)
    o = s.prepare_checkout("홍길동", "010-1234-5678", "서울시 어딘가")
    assert o["status"] == "확정 대기" and "demo-shop confirm" in o["next_step"]
    assert s.cart()["items"] == []
    assert s.stock_of("RS-103")["260"] == 7  # 아직 재고 차감 안 됨

    reopened = store()  # 상태가 파일로 유지된다
    reopened.confirm(o["order_id"])
    assert reopened.stock_of("RS-103")["260"] == 5
    with pytest.raises(ShopError, match="이미"):
        reopened.confirm(o["order_id"])


def test_checkout_validation_and_cancel():
    s = store()
    with pytest.raises(ShopError, match="비어"):
        s.prepare_checkout("a", "01012345678", "b")
    s.add_to_cart("AP-201", "M")
    with pytest.raises(ShopError, match="연락처"):
        s.prepare_checkout("홍길동", "123", "서울")
    o = s.prepare_checkout("홍길동", "01012345678", "서울")
    assert s.cancel(o["order_id"])["status"] == "취소"


def test_mask_phone():
    assert mask_phone("010-1234-5678") == "010****5678"
