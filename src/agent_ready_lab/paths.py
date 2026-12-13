"""데이터 저장 위치.

기본값은 사용자 홈의 ~/.agent-ready-lab/ 이다. Claude Code 가 MCP 서버를 어느 폴더에서 띄우든
서버와 `demo-shop confirm` 같은 CLI 가 같은 장바구니·주문을 보도록 고정된 위치를 쓴다.
환경 변수 ARL_DATA_DIR 로 바꿀 수 있다.
"""

from __future__ import annotations

import os
from pathlib import Path


def data_dir() -> Path:
    d = Path(os.environ.get("ARL_DATA_DIR") or Path.home() / ".agent-ready-lab")
    d.mkdir(parents=True, exist_ok=True)
    return d
