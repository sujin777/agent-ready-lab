import pytest


@pytest.fixture(autouse=True)
def isolated_data(tmp_path, monkeypatch):
    """모든 테스트가 사용자 홈 대신 임시 데이터 폴더를 쓴다."""
    d = tmp_path / "data"
    monkeypatch.setenv("ARL_DATA_DIR", str(d))
    monkeypatch.delenv("DEMO_SHOP_BLOCKED_AGENTS", raising=False)
    monkeypatch.delenv("DEMO_SHOP_ALLOWED_AGENTS", raising=False)
    return d
