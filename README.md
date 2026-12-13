# Agent-Ready Lab

「AI 수익화 전략 v2 — AI 에이전트 시대 반영」에서 세운 가설을 **내 컴퓨터에서 직접 시험해 보는** 실험실입니다.

| 실험 | 도구 | 확인할 가설 |
|---|---|---|
| 1. 에이전트 연결 | `demo-shop` — 데모 쇼핑몰 MCP 서버 | 가게가 MCP로 연결되어 있으면 AI 에이전트가 상품을 찾아 장바구니에 담고 주문서까지 만든다. 사업자는 어떤 에이전트가 무엇을 했는지 볼 수 있어야 한다 |
| 2. 에이전트 노출 진단 (AEO) | `aeo` — 질문 세트 실행 + 리포트 | AI 에이전트에게 업종 질문을 하면 우리 가게가 나오는가? 경쟁사와 비교해 몇 번째인가? |

> 데모 러닝샵과 상품은 모두 가상입니다. 진단(실험 2)에는 실제 매장 이름을 넣어 쓰세요.

## 준비물

- [uv](https://docs.astral.sh/uv/) (Python을 따로 설치하지 않아도 됩니다)
- [Claude Code](https://docs.claude.com/claude-code) (`claude` 명령)
- git

## 설치

```bash
git clone https://github.com/sujin777/agent-ready-lab.git
```

```bash
cd agent-ready-lab
```

```bash
uv tool install .
```

이제 어느 폴더에서든 `demo-shop`과 `aeo` 명령을 쓸 수 있습니다. 코드를 받아 업데이트한 뒤에는 `uv tool install . --reinstall`을 실행하세요.

---

## 실험 1: 에이전트가 쇼핑하게 해 보기

### 1) Claude Code에 데모 쇼핑몰 연결

```bash
claude mcp add --scope user demo-shop -- demo-shop
```

새 Claude Code 세션을 열고 `/mcp`를 입력하면 `demo-shop`이 연결되어 있는지 볼 수 있습니다.

### 2) 말로 시켜 보기

Claude Code에 이렇게 요청해 보세요.

- "데모 러닝샵에서 20만 원 이하 장거리용 쿠션화 추천해 줘"
- "평발인데 맞는 러닝화 있어? 260 사이즈로 장바구니에 담아 줘"
- "겨울에 밤에 달릴 때 필요한 것들 골라서 3만 원 넘게 담아 줘. 무료배송 되는지도 알려 줘"
- "주문서 만들어 줘. 이름 홍길동, 연락처 010-0000-0000, 주소 서울시 테스트구"

에이전트는 주문을 **'확정 대기'** 상태로만 만들 수 있습니다. 결제와 확정은 사람이 합니다.

### 3) 사업자 입장에서 확인하기

```bash
demo-shop orders
```

```bash
demo-shop confirm ORD-XXXXXX
```

```bash
demo-shop stats
```

`stats`는 에이전트별 요청 수, 도구별 호출 수, 많이 검색한 말, 전환 흐름(검색 → 담기 → 주문서 → 확정)을 보여 줍니다. "에이전트 연결 앱"의 대시보드 기능을 미리 체험하는 것입니다. 연락처·이름·주소는 로그에 남기 전에 가립니다.

### 4) 차단·허용 정책 실험

영상에서 네이버·쿠팡이 승인하지 않은 에이전트를 막은 것처럼, 특정 에이전트를 막아 볼 수 있습니다.

```bash
claude mcp remove --scope user demo-shop
```

```bash
claude mcp add --scope user demo-shop -e DEMO_SHOP_BLOCKED_AGENTS=claude-code -- demo-shop
```

| 환경 변수 | 동작 |
|---|---|
| `DEMO_SHOP_BLOCKED_AGENTS=a,b` | 이름에 a 또는 b가 들어간 에이전트 차단 |
| `DEMO_SHOP_ALLOWED_AGENTS=a,b` | 이 목록에 있는 에이전트만 허용 |

차단된 요청도 `demo-shop stats`에 "차단"으로 집계됩니다.

### 기타 명령

| 명령 | 내용 |
|---|---|
| `demo-shop where` | 데이터 저장 위치 (기본 `~/.agent-ready-lab`, `ARL_DATA_DIR`로 변경) |
| `demo-shop cancel ORD-XXXXXX` | 확정 대기 주문 취소 |
| `demo-shop reset` | 장바구니·주문·재고·로그 초기화 |

### 이 실험으로 볼 것

- 에이전트가 **어떤 정보를 보고** 상품을 골랐나? (가격, 평점, 태그, 설명, 재고)
- 상품 설명·태그를 바꾸면 추천이 달라지나? (`src/agent_ready_lab/shop/catalog.json` 수정 후 `uv tool install . --reinstall`)
- 에이전트가 사이즈를 묻고, 주문을 "완료"라고 말하지 않는 등 **사람 승인 원칙**을 지키나?
- 실제 쇼핑몰을 연결하려면 어떤 데이터가 더 필요한가? → 구축 대행·연결 앱의 요구사항 목록이 됩니다.

---

## 실험 2: 에이전트 노출 진단 (AEO)

### 1) 내 질문 파일 만들기

```bash
aeo copy running-shoes my-shop.yaml
```

`my-shop.yaml`을 열어 `brand`(진단할 실제 매장 이름), `aliases`(다른 표기), `competitors`(경쟁사), `questions`(고객이 실제로 할 법한 질문)를 고칩니다. 기본 제공 질문 파일은 `aeo list`로 볼 수 있습니다 (`running-shoes`, `dermatology`).

### 2) Claude에게 자동으로 묻기

```bash
aeo run my-shop.yaml --web
```

- 설치된 Claude Code(`claude -p`)로 묻기 때문에 **API 키가 필요 없습니다.** 대신 사용량은 Claude 요금제에 포함됩니다.
- `--web`은 웹 검색을 허용합니다. 실제 매장을 진단할 때는 켜는 것이 현실에 가깝습니다.
- `--limit 3`으로 앞의 몇 개만 먼저 시험해 볼 수 있습니다.
- 결과는 지금 폴더의 `runs/`(원본 답)와 `reports/`(HTML·Markdown 리포트)에 저장됩니다.

### 3) ChatGPT·제미나이·뮤즈·네이버 답은 직접 붙여 넣기

다른 서비스는 이용약관상 자동 질의가 허용되지 않을 수 있으므로, 앱에서 직접 묻고 답을 붙여 넣는 방식을 씁니다.

```bash
aeo template my-shop.yaml --agents "ChatGPT,Gemini,메타 뮤즈,네이버" --out answers.csv
```

`answers.csv`를 엑셀로 열어 각 칸에 답을 붙여 넣고 저장한 뒤:

```bash
aeo import my-shop.yaml answers.csv
```

### 4) 여러 결과를 한 리포트로 합치기

```bash
aeo report my-shop.yaml runs/20261213-1042-우리가게.jsonl runs/20261213-1100-우리가게-manual.jsonl
```

### 리포트 읽는 법

| 항목 | 뜻 |
|---|---|
| 언급률 | 우리 이름이 답에 나온 질문의 비율 |
| 평균 순위 | 답에 나온 이름(우리 + 경쟁사) 가운데 우리가 몇 번째로 나왔는지 |
| 가장 많이 언급된 이름 | 에이전트가 이 업종에서 누구를 떠올리는지 (점유율) |

### 주의

- 같은 질문도 실행할 때마다, 사용자마다 답이 달라질 수 있습니다. 판단은 여러 번 실행한 결과로 하세요.
- 이름은 문자열로 찾습니다 (띄어쓰기 차이는 무시). 흔한 단어가 들어간 이름은 `aliases`를 신중하게 정하세요.
- 고객사에 리포트를 낼 때는 측정 날짜, 질문 목록, 에이전트 조건(웹 검색 여부)을 함께 적으세요.

---

## 개발

```bash
uv sync --group dev
```

```bash
uv run pytest
```

```bash
uv run ruff check .
```

| 경로 | 내용 |
|---|---|
| `src/agent_ready_lab/shop/store.py` | 쇼핑몰 로직 (검색, 장바구니, 주문, 사람 승인) |
| `src/agent_ready_lab/shop/server.py` | MCP 서버 (도구 8개, 차단·허용 정책, 요청 로그) |
| `src/agent_ready_lab/shop/catalog.json` | 데모 매장·상품 데이터 |
| `src/agent_ready_lab/aeo/` | 질문 실행, 언급 분석, 리포트 |
| `src/agent_ready_lab/aeo/questions/` | 업종별 기본 질문 세트 |

## 라이선스

MIT
