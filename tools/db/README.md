# PostgreSQL — personal/10-market 을 SQL 로 (KAN-36)

파이프라인이 쌓는 jsonl 파일들을 로컬 PostgreSQL 에 옮겨 **SQL 로 질문**한다.
원본은 계속 파일이고, DB 는 다시 만들 수 있는 사본이다.

| 파일 | 무엇 |
|---|---|
| `schema.sql` | 표 정의 — 기본 키·외래 키·CHECK·인덱스·배열 타입. 설계 메모가 주석에 있다 |
| `load.py` | 파일 → DB. 매번 스키마를 지우고 다시 채운다(멱등, 한 트랜잭션). 가격은 yfinance |
| `practice/questions.md` | 연습 문제 10개 (쉬운 것 → 윈도 함수·실행 계획) |
| `practice/answers.sql` | 정답 |

## 표

| 표 | 원본 | 행 (2026-11-29) |
|---|---|---|
| `regimes` | `_buildup/regime-log.jsonl` | 54 |
| `paper_books` · `paper_positions` | `_paper/book-log.jsonl` (한 줄 → 북 1 + 종목 N 으로 정규화) | 32 · 192 |
| `agent_ratings` | `_agents/agent-log.jsonl` | 67 |
| `headlines` | `_headlines/headlines.jsonl` | 18,491 |
| `decisions` | `_decisions/decisions.jsonl` | 16 |
| `macro_events` | `.automation/macro-calendar.json` | 70 |
| `prices` | yfinance — 북·등급에 나온 종목 + ACWI 종가 | ~3,400 |

## DuckDB — 적재 없이 파일에 바로 (`duck.py`)

PostgreSQL 은 적재(`load.py`)가 필요하고 서버가 떠 있어야 한다. `duck.py` 는 **파일을 뷰로 등록만** 하고
바로 SQL 을 던진다 — 서버도 적재도 없고, 질문할 때마다 파일을 읽으니 늘 최신이다. 🔴 읽기 전용(단일 SELECT·DESCRIBE·
SUMMARIZE·SHOW·EXPLAIN 만, 나머지는 거절). 연구 캐시처럼 큰 parquet 을 훑거나 장부를 빨리 보는 용도다.

```bash
uv run tools/db/duck.py                     # REPL — 세미콜론으로 끝낸다 · .tables · .schema 뷰 · .quit
uv run tools/db/duck.py "SELECT ..."        # 한 번만 (--csv 면 CSV 로 stdout)
```

| 뷰 | 원본 |
|---|---|
| `ledger` | `$QA_RESEARCH_RUNS/ledger.jsonl` — 실험 장부 (기본 `ml/research/runs`, ml/research/README.md). `metrics`·`params` 는 JSON → `metrics->>'키'` |
| 그 아래 모든 `*.parquet` | 파일 이름 그대로 (예: `monthly_2005`, 하위 폴더 파일도 — `edgar/filings.parquet` → `filings`) |
| `regimes` · `paper_books` · `agent_ratings` · `decisions` · `headlines` · `backtest` | `personal/10-market/` 의 같은 이름 파일 (`QUANT_VAULT` 로 위치 변경) |
| `paper_positions` | `paper_books` 를 종목별로 편 것 (Postgres 의 같은 이름 표와 같은 모양) |
| `csv_<이름>` | `personal/10-market` 아래 `*.csv` 가 있으면 |

없는 파일의 뷰는 안 만든다(이 맥에 연구 캐시가 없을 수 있다). 시작 때 뷰와 행 수를 보여 준다.

```sql
-- 장부: 연구마다 몇 번 시도했나 (시도 횟수 N = 다중검정 보정의 N)
SELECT study, count(*) AS attempts, min(ts) AS first, max(ts) AS last FROM ledger GROUP BY 1 ORDER BY 2 DESC;

-- 장부: 한 연구의 지표를 JSON 에서 꺼내 정렬
SELECT name, (metrics->>'ls_c10_t')::DOUBLE AS t FROM ledger WHERE study = 'beta_label' ORDER BY t DESC LIMIT 10;

-- parquet: 월별 커버리지 (월말 패널에 종목이 몇 개씩 있나)
SELECT strftime(date, '%Y-%m') AS month, count(DISTINCT ticker) AS tickers, count(*) AS rows
FROM monthly_2005 GROUP BY 1 ORDER BY 1;

-- 기록: 북에 가장 오래 담긴 종목
SELECT ticker, count(*) AS n_snapshots, round(avg(weight), 3) AS avg_w FROM paper_positions GROUP BY 1 ORDER BY 2 DESC LIMIT 10;

-- 기록: 에이전트 등급 분포와 달마다 VIX
SELECT rating, count(*) FROM agent_ratings GROUP BY 1;
SELECT strftime(date, '%Y-%m') AS month, round(avg(vix), 1) AS avg_vix, round(avg(breadth_pct), 1) AS avg_breadth FROM regimes GROUP BY 1 ORDER BY 1;
```

## 설치 (한 번)

```bash
brew install postgresql@17 && brew services start postgresql@17   # 로그인할 때마다 자동으로 뜬다
/opt/homebrew/opt/postgresql@17/bin/createdb quant
brew install --cask dbeaver-community
```

## 적재

```bash
uv run tools/db/load.py               # 처음 한 번 + 데이터가 쌓였을 때마다
uv run tools/db/load.py --no-prices   # 🔴 prices 표가 빈 채로 남는다(스키마를 통째로 다시 만들어서)
```

`uv run` 이 파일 머리의 `# /// script` 블록을 읽어 psycopg·yfinance 를 임시 환경에 깐다 — venv 를 따로 안 만든다.
데이터는 운영 클론(`~/orca/projects/quant_auto/personal`)에서 읽는다. 다른 곳이면 `QUANT_VAULT=...`.

## DBeaver 연결

1. 왼쪽 위 **플러그 아이콘(New Database Connection)** → **PostgreSQL** → Next
2. Host `localhost` · Port `5432` · Database `quant` · Username = 맥 계정 이름(`whoami`) · Password 비움
   - Homebrew PostgreSQL 은 이 맥 안에서 오는 접속을 비밀번호 없이 받는다(`trust`). 외부에선 못 들어온다.
3. 처음이면 **Download driver** 를 누르라고 한다 — 누른다
4. **Test Connection** → Connected → Finish
5. 왼쪽 트리 `quant → Databases → quant → Schemas → market → Tables`

자주 쓰는 것
- 표 더블클릭 → **Data** 탭(엑셀처럼 보기·필터) / **Properties**(컬럼·키) / **ER Diagram**
- `⌘ + ]` 새 SQL 편집기 · `⌘ + Enter` 커서가 있는 쿼리 하나 실행 · `⌥ + X` 스크립트 전체 실행
- 결과 그리드 우클릭 → **Export Data** (CSV·엑셀)

## psql 로도

```bash
/opt/homebrew/opt/postgresql@17/bin/psql quant
quant=# SET search_path = market;
quant=# \dt            -- 표 목록
quant=# \d agent_ratings
```
