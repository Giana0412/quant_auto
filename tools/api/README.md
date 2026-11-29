# tools/api — quant DB 읽기 API (실습 ③ · KAN-38)

②에서 만든 PostgreSQL `quant`(market 스키마)를 **HTTP 로 꺼내 보는** 작은 FastAPI 서버.
연습 문제 6·7·9·10번 쿼리가 그대로 엔드포인트가 됐다. 목표는 PyCharm 으로 서버를 띄우고, 디버거로 멈춰 보고,
테스트를 돌리고, GitHub Actions 가 같은 테스트를 PR 마다 돌리는 흐름을 손에 익히는 것.

| 엔드포인트 | 하는 일 | 연습 문제 |
|---|---|---|
| `GET /health` | DB 연결 확인 + 레짐 행 수 | |
| `GET /regimes?limit=10` | 최근 레짐 (1~365) | 1 |
| `GET /regimes/changes` | 로테이션 1등이 바뀐 날 | 6 (`lag`) |
| `GET /books/latest` · `/books/{date}` | 모델 북과 종목·비중 | 4 |
| `GET /ratings/scorecard?horizon=5` | TradingAgents 등급별 초과수익·적중률 | 7 (`lead`·CTE) |
| `GET /headlines?ticker=NVDA&start=&end=` | 종목 헤드라인 (인덱스 사용) | 10 |
| `GET /questions/overdue` | 기한 지난 열린 질문 | 9 |

## 띄우기

```bash
cd tools/api
uv sync                                         # .venv 생성 (fastapi·uvicorn·psycopg + pytest·ruff)
uv run uvicorn quant_api.main:app --reload      # http://127.0.0.1:8000/docs
```

- 접속 계정은 **읽기 전용 `quant_ro`** (tools/db/schema.sql). 코드에서도 `conn.read_only = True` — 두 겹.
- 다른 DB 를 보려면 `QUANT_DSN=postgresql:///quant uv run uvicorn ...`.
- `/docs` 는 FastAPI 가 타입 힌트에서 자동으로 만든 문서(Swagger UI). "Try it out" 으로 바로 호출된다.

## 테스트

```bash
createdb quant_test          # 한 번만
uv run pytest -v             # 14개, 2~3초
uv run ruff check .          # 린트
```

테스트는 **진짜 데이터가 아니라 손으로 계산할 수 있는 합성 데이터**(`tests/conftest.py`)로 돈다.
예: AAA 100→110(+10%), ACWI 50→51(+2%) → Overweight 초과수익 = **+8.00%p** 를 API 가 정확히 내는지.
진짜 데이터는 매일 바뀌어서 "정답"을 못 박는다 — 숫자를 아는 작은 세계를 만들어 검증하는 게 요점.
스키마는 운영과 같은 `tools/db/schema.sql` 을 그대로 쓴다(테스트용 스키마를 따로 두면 둘이 갈라진다).

CI: `.github/workflows/ci.yml` — push·PR 마다 GitHub 가 postgres 컨테이너를 띄우고 같은 테스트를 돌린다.
PR 화면 아래 체크(✅/❌)와 저장소 **Actions** 탭에서 로그를 본다.

## PyCharm 으로 해 볼 것

PyCharm 을 열고 **Open → `tools/api` 폴더**.

1. **인터프리터 잡기** — 오른쪽 아래 `<No interpreter>` → *Add New Interpreter → Add Local Interpreter →
   Select existing* → `tools/api/.venv/bin/python`. 이제 import 빨간 줄이 사라진다.
2. **실행 구성** — 오른쪽 위 *Edit Configurations → + → FastAPI*(없으면 *Python*: module `uvicorn`,
   parameters `quant_api.main:app --reload`). ▶ 로 실행, 아래 Run 창에 로그.
3. **HTTP 클라이언트** — `requests.http` 를 열고 요청 왼쪽 ▶. Postman/Bruno 없이 IDE 안에서 호출된다.
   마지막 `limit=0` 요청이 왜 422 인지 응답을 읽어 보자(`Query(ge=1)`).
4. **디버거** 🔴 — `main.py` 의 `scorecard()` 안 `return` 줄 번호 옆을 클릭해 빨간 점(브레이크포인트) →
   🐞 Debug 로 실행 → `requests.http` 에서 scorecard 호출. 멈춘 상태에서 *Variables* 창의 `horizon` 을 보고,
   *Evaluate Expression*(⌥F8)으로 `conn.execute("select count(*) from prices").fetchone()` 을 돌려 본다.
5. **테스트 실행** — `tests/test_api.py` 의 함수 옆 ▶ 로 하나만, 폴더 우클릭 → *Run 'pytest in tests'* 로 전부.
   일부러 `main.py` 의 `* 100` 을 `* 10` 으로 바꾸고 어떤 테스트가 왜 깨지는지 본 다음 되돌린다.
6. **리팩터링 도구** — `scorecard` 이름에 커서 → ⇧F6(Rename) → `rating_scorecard`. 쓰는 곳이 같이 바뀐다.
   ⌘B(정의로 가기), ⌥F7(쓰는 곳 찾기)도.
7. **Git 창** — ⌘9. 브랜치 만들기, 변경 비교(diff), 커밋을 IDE 에서.

## 연습 과제 (직접)

1. `GET /macro/upcoming?days=14` — 앞으로 N일 안의 `macro_events` (날짜 미정 제외). **테스트부터** 쓰고
   (실패 확인) 구현해서 통과시키기 — TDD.
2. 연습 8번(모델 북 성적)을 `GET /books/performance` 로. 파이썬 `paper_track.py score` 와 숫자 대조.
3. 요청마다 연결을 여는 `db.get_conn` 을 `psycopg_pool.ConnectionPool` 로 바꾸고, Bruno 나 `ab`/`hey` 로
   초당 요청 수가 얼마나 달라지는지 재 보기.
4. Bruno 컬렉션(`tools/bruno/`)에 `API` 폴더를 만들고 scorecard 응답에 테스트(`res.status === 200`,
   등급 3개) 달기 — ①과 ③ 잇기.
