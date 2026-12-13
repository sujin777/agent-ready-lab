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

`confirm`으로 주문을 결재(확정)하면 **그 주문을 만들기까지 에이전트가 쓴 사용량**이 함께 나옵니다.

```text
주문 ORD-D2AC7C 확정 완료 (148,000원). 재고를 차감했습니다.
이 주문의 AI 에이전트 사용량: 에이전트 claude-code · 요청 5회 (검색 2, 담기 2, 주문서 1) · 검색어: 겨울 러닝 재킷 / 기모 타이츠 · 소요 3초
```

같은 에이전트의 직전 주문 이후부터 이번 주문서까지 매장에 보낸 요청을 셉니다. 매장은 손님 쪽 에이전트가 쓴 토큰·요금을 볼 수 없으므로 "매장에 보낸 요청" 기준입니다. `orders`에도 주문마다 에이전트와 요청 수가 표시됩니다.

`stats`는 에이전트별 요청 수, 도구별 호출 수, 많이 검색한 말, 전환 흐름(검색 → 담기 → 주문서 → 확정), 확정 주문당 평균 에이전트 요청 수를 보여 줍니다. "에이전트 연결 앱"의 대시보드 기능을 미리 체험하는 것입니다. 연락처·이름·주소는 로그에 남기 전에 가립니다.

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

### 2) Claude에게 자동으로 묻기 (API 키 불필요)

```bash
aeo run my-shop.yaml --web
```

- 설치된 Claude Code(`claude -p`)로 묻기 때문에 **API 키가 필요 없습니다.** 대신 사용량은 Claude 요금제에 포함됩니다.
- `--web`은 웹 검색을 허용합니다. 실제 매장을 진단할 때는 켜는 것이 현실에 가깝습니다.
- `--limit 3`으로 앞의 몇 개만 먼저 시험해 볼 수 있습니다.
- 결과는 지금 폴더의 `runs/`(원본 답)와 `reports/`(HTML·Markdown 리포트)에 저장됩니다.

### 3) 다른 AI로 묻기: ChatGPT API, 로컬 모델

| `--provider` | 무엇으로 묻나 | 필요한 것 | 비용 |
|---|---|---|---|
| `claude-cli` (기본) | 설치된 Claude Code | 로그인된 `claude` | 구독 사용량 (리포트에는 API 정가 환산 금액 표시) |
| `openai` | OpenAI 호환 API | `OPENAI_API_KEY` 환경 변수, `--model` | 사용한 만큼 과금 |
| `ollama` | 내 컴퓨터의 로컬 모델 ([Ollama](https://ollama.com)) | Ollama 실행, `--model` | 0원 |

```bash
aeo run my-shop.yaml --provider openai --model gpt-4o-mini --price-in 0.15 --price-out 0.6 --max-cost 1
```

```bash
aeo run my-shop.yaml --provider ollama --model llama3.1
```

- `--price-in` / `--price-out`: 입력·출력 단가 (USD / 100만 토큰). 요금은 자주 바뀌므로 기본값이 없습니다. 각 서비스 요금표에서 확인해 넣으세요. 넣지 않으면 토큰 수만 기록합니다. (위 예시 단가는 형식을 보여 주기 위한 값입니다.)
- `--base-url`: 다른 OpenAI 호환 서비스 주소. `--api-key-env`: 키가 든 환경 변수 이름.
- `--web`은 `claude-cli`에서만 동작합니다.

### 4) AI 사용량과 비용

진단을 돌릴 때마다 **토큰 수와 비용**이 질문별로 출력되고, 리포트의 "AI 사용량" 표와 누적 장부(`~/.agent-ready-lab/usage.jsonl`)에 남습니다.

```bash
aeo usage --month 2026-12 --by model
```

| 옵션 | 내용 |
|---|---|
| `--max-cost 0.5` | 이번 실행 비용이 0.5달러에 도달하면 남은 질문은 묻지 않음 |
| `--model haiku` | Claude Code에서 더 저렴한 모델로 묻기 |
| `aeo usage --by provider\|model\|agent\|run\|billing` | 누적 사용량을 기준별로 합계 |

과금 방식은 세 가지로 구분해 보여 줍니다: **사용량 과금(API)** 은 실제 청구 금액, **구독**은 API 정가로 환산한 참고 금액(따로 청구되지 않음), **로컬 모델**은 0원.

> 실측 예 (2026-12-13, 질문 2개, API 정가 환산): 기본 모델 $0.21, `--model haiku` $0.006. Claude Code는 매번 긴 기본 지시문을 함께 보내므로 짧은 질문도 1회 수만 토큰이 듭니다. 대량 진단은 저렴한 모델이나 API·로컬 모델을 쓰고, 최종 확인만 상위 모델로 하세요.

### 5) ChatGPT·제미나이·뮤즈·네이버 앱 답은 직접 붙여 넣기

다른 서비스는 이용약관상 자동 질의가 허용되지 않을 수 있으므로, 앱에서 직접 묻고 답을 붙여 넣는 방식을 씁니다.

```bash
aeo template my-shop.yaml --agents "ChatGPT,Gemini,메타 뮤즈,네이버" --out answers.csv
```

`answers.csv`를 엑셀로 열어 각 칸에 답을 붙여 넣고 저장한 뒤:

```bash
aeo import my-shop.yaml answers.csv
```

### 6) 여러 결과를 한 리포트로 합치기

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
| `src/agent_ready_lab/aeo/` | 질문 실행(claude-cli·OpenAI 호환·Ollama), 언급 분석, 리포트 |
| `src/agent_ready_lab/aeo/usage.py` | AI 사용량 누적 장부와 집계 |
| `src/agent_ready_lab/aeo/questions/` | 업종별 기본 질문 세트 |

## 라이선스

MIT
