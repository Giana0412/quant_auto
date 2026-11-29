# SQL 연습 문제

DBeaver 에서 `quant` 연결 → SQL 편집기(`⌘ + ]`)를 열고, 맨 위에 `SET search_path = market;` 을 한 번 실행한 뒤 푼다.
정답은 [`answers.sql`](answers.sql) — 막히면 그 번호만 본다.

| # | 질문 | 배우는 것 |
|---|---|---|
| 1 | 최근 10일의 레짐(50일선 위?·브레드스·1등 그룹·VIX)을 최신순으로 | `SELECT` `ORDER BY` `LIMIT` |
| 2 | VIX 가 20 을 넘은 날은? 높은 순으로 | `WHERE` |
| 3 | TradingAgents 등급별로 몇 번 나왔고, 한 종목 평균 몇 초 걸렸나 | `GROUP BY` `count` `avg` |
| 4 | 모델 북에 가장 자주 담긴 종목 10개 — 며칠, 평균 비중, 처음·마지막 날 | `JOIN … USING` 복합 키 |
| 5 | 기사 하나에 티커가 3개 이상 걸린 헤드라인. 덤: `rel_raw`(원본)에는 있는데 `rel`(정제본)에서 빠진 값은? | 배열(`text[]`) `cardinality` `unnest` `ANY` |
| 6 | 로테이션 1등 그룹이 **바뀐 날**만 — 전날 1등과 나란히 | 윈도 함수 `lag()` · `IS DISTINCT FROM` |
| 7 | 🔴 **TradingAgents 등급이 맞았나?** 등급 기준일 → 5거래일 뒤 수익률을 ACWI 와 비교해 등급별 평균 초과수익·적중률 | `WITH`(CTE) · `lead()` · `PARTITION BY` · 자기 테이블 두 번 JOIN |
| 8 | 모델 북을 다음 북이 나올 때까지 들고 있었다면 매번 벤치보다 얼마나 나았나 | 가중합 · 윈도 + 집계 섞기 |
| 9 | 기한이 지났는데 아직 열린 질문, 며칠 지났나 | 날짜 빼기 · `current_date` |
| 10 | 헤드라인에서 NVDA 의 11월 기사 수 — 인덱스가 있을 때와 없을 때 실행 계획 비교 | `EXPLAIN ANALYZE` · 인덱스 |

## 풀고 나서 생각해 볼 것

- **7번** 결과는 Overweight 가 초과수익 +1.4%p·적중률 67% 로 제일 좋게 나온다(2026-11-29 적재 기준).
  그런데 표본이 18건이다. 이걸로 "에이전트를 북에 반영하자"고 할 수 있을까? 몇 건이면 될까?
  (README 의 "백테스트 숫자를 믿지 말 것"과 같은 질문이다.)
- **7번**에서 `lead(close, 5)` 는 "5행 뒤"지 "5일 뒤"가 아니다. 주말·휴장이 빠진 표라서 "5거래일 뒤"가 된다.
  가격이 빠진 날이 있으면 어떻게 틀어질까?
- **8번**은 `paper_track.py score` 가 파이썬으로 하는 계산을 SQL 로 다시 한 것이다. 숫자가 같은지 맞춰 보자.
- **10번**에서 `rows=` (플래너 추정) 와 `actual … rows=` (실제) 를 비교해 보자. `load.py` 마지막의 `ANALYZE` 를
  지우고 다시 적재하면 추정이 얼마나 빗나가는지 볼 수 있다.

## 더 해 볼 것

- DBeaver 에서 `market` 스키마 우클릭 → **View Diagram** — 표 사이 관계(ERD)가 그려진다. `paper_positions → paper_books` 외래 키가 보인다.
- `paper_positions` 에 `weight = 0.25` 인 행을 손으로 넣어 본다 — `CHECK` 제약(대회 규정: 종목당 20%)이 막는다.
- 7번을 **뷰**로 만들기: `CREATE VIEW agent_scorecard AS …` — 다음 적재 때 스키마를 통째로 지우니 뷰도
  `schema.sql` 에 넣어야 남는다.
