-- 연습 문제 정답 — 먼저 questions.md 를 보고 직접 써 본 뒤에 열 것.
-- DBeaver 에서 커서를 쿼리 안에 두고 ⌘+Enter 로 그 쿼리 하나만 실행된다.
SET search_path = market;

-- 1. 최근 10일 레짐
SELECT date, above_ma50, breadth_pct, top_group, vix
FROM regimes
ORDER BY date DESC
LIMIT 10;

-- 2. VIX 가 20 을 넘은 날
SELECT date, vix, top_group
FROM regimes
WHERE vix > 20
ORDER BY vix DESC;

-- 3. 에이전트 등급 분포
SELECT rating, count(*) AS n, round(avg(secs)) AS avg_secs
FROM agent_ratings
GROUP BY rating
ORDER BY n DESC;

-- 4. 모델 북에 가장 자주 담긴 종목 10개
SELECT p.ticker,
       count(*)                       AS days_in_book,
       round(avg(p.weight) * 100, 1)  AS avg_weight_pct,
       min(b.date)                    AS first_day,
       max(b.date)                    AS last_day
FROM paper_positions p
JOIN paper_books b USING (date, kind)
GROUP BY p.ticker
ORDER BY days_in_book DESC, p.ticker
LIMIT 10;

-- 5. 배열 다루기 — 기사 하나에 티커가 3개 이상 걸린 헤드라인
SELECT date, ticker, cardinality(rel) AS n_tickers, rel, title
FROM headlines
WHERE cardinality(rel) >= 3
ORDER BY n_tickers DESC, date DESC
LIMIT 20;

-- 5b. rel 은 적재 때 정제된 값이다. 원본(rel_raw)과 무엇이 달랐나 (KAN-37)
SELECT t AS dropped, count(*) AS n
FROM headlines, unnest(rel_raw) AS t
WHERE NOT t = ANY(coalesce(rel, '{}'))
GROUP BY t
ORDER BY n DESC
LIMIT 15;

-- 6. 윈도 함수 LAG — 로테이션 1등 그룹이 바뀐 날
SELECT date, prev_top, top_group
FROM (
    SELECT date, top_group,
           lag(top_group) OVER (ORDER BY date) AS prev_top
    FROM regimes
) t
WHERE top_group IS DISTINCT FROM prev_top
ORDER BY date;

-- 7. 핵심 질문 — TradingAgents 등급이 맞았나?
--    등급 기준일 종가 → 5거래일 뒤 종가 수익률을, 같은 기간 ACWI 와 비교한다.
WITH px AS (
    SELECT ticker, date, close,
           lead(close, 5) OVER (PARTITION BY ticker ORDER BY date) AS close_5d
    FROM prices
),
r AS (
    SELECT a.date, a.ticker, a.rating,
           s.close_5d / s.close - 1 AS ret_5d,
           b.close_5d / b.close - 1 AS bench_5d
    FROM agent_ratings a
    JOIN px s ON s.ticker = a.ticker AND s.date = a.date
    JOIN px b ON b.ticker = 'ACWI'   AND b.date = a.date
    WHERE s.close_5d IS NOT NULL AND b.close_5d IS NOT NULL
)
SELECT rating,
       count(*)                                    AS n,
       round(avg(ret_5d - bench_5d) * 100, 2)      AS avg_excess_pct,
       round(avg((ret_5d > bench_5d)::int) * 100)  AS hit_rate_pct
FROM r
GROUP BY rating
ORDER BY avg_excess_pct DESC;

-- 8. 모델 북 성적 — 각 북을 다음 북이 나올 때까지 들고 있었다면
WITH book AS (
    SELECT date, kind, lead(date) OVER (PARTITION BY kind ORDER BY date) AS next_date
    FROM paper_books
),
leg AS (
    SELECT b.date, b.next_date,
           sum(p.weight * (pe.close / ps.close - 1)) AS book_ret,
           sum(p.weight)                             AS invested
    FROM book b
    JOIN paper_positions p USING (date, kind)
    JOIN prices ps ON ps.ticker = p.ticker AND ps.date = b.date
    JOIN prices pe ON pe.ticker = p.ticker AND pe.date = b.next_date
    WHERE b.next_date IS NOT NULL
    GROUP BY b.date, b.next_date
)
SELECT l.date, l.next_date,
       round(l.book_ret * 100, 2)                        AS book_pct,
       round((be.close / bs.close - 1) * 100, 2)         AS bench_pct,
       round((l.book_ret - (be.close / bs.close - 1)) * 100, 2) AS excess_pct
FROM leg l
JOIN prices bs ON bs.ticker = 'ACWI' AND bs.date = l.date
JOIN prices be ON be.ticker = 'ACWI' AND be.date = l.next_date
ORDER BY l.date;

-- 9. 날짜 계산 — 기한이 지났는데 아직 열린 질문, 며칠 지났나
SELECT id, title, owner, due, current_date - due AS days_overdue
FROM decisions
WHERE kind = 'question' AND status = 'open' AND due < current_date
ORDER BY days_overdue DESC;

-- 10. 실행 계획 — 인덱스가 하는 일
EXPLAIN ANALYZE SELECT count(*) FROM headlines WHERE ticker = 'NVDA' AND date >= '2026-11-01';
DROP INDEX headlines_ticker_date;
EXPLAIN ANALYZE SELECT count(*) FROM headlines WHERE ticker = 'NVDA' AND date >= '2026-11-01';
CREATE INDEX headlines_ticker_date ON headlines (ticker, date);
