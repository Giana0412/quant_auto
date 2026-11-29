-- quant_auto 의 personal/10-market 파일들을 담는 PostgreSQL 스키마 (KAN-36)
--
-- 원본은 계속 jsonl 파일이다. 이 DB 는 **질문하려고 만드는 사본**이라
-- load.py 가 매번 통째로 지우고 다시 채운다(멱등). 손으로 고친 행은 다음 적재 때 사라진다.
--
-- 설계 메모
--   · 모델 북(book-log.jsonl)은 한 줄에 종목 여러 개가 dict 로 들어 있다.
--     그대로 넣으면 "META 를 며칠이나 담았나" 같은 질문이 어려워서
--     paper_books(하루 한 행) + paper_positions(종목당 한 행)로 쪼갰다 — 정규화.
--   · 가격(prices)은 파일에 없어서 load.py 가 yfinance 로 받는다. 수익률 질문의 재료다.
--   · 날짜는 전부 date, 시각은 timestamptz. 문자열로 두면 정렬·기간 계산이 틀린다.

DROP SCHEMA IF EXISTS market CASCADE;
CREATE SCHEMA market;
SET search_path = market;

-- 시장 레짐 — 하루 한 줄 (_buildup/regime-log.jsonl)
CREATE TABLE regimes (
    date         date PRIMARY KEY,
    above_ma50   boolean NOT NULL,          -- 벤치가 50일선 위인가
    breadth_pct  numeric(5,1),              -- 스크리닝 종목 중 벤치를 이긴 비율(%)
    top_group    text,                      -- 로테이션 1등 그룹
    vix          numeric(6,2),
    stretched_n  integer                    -- RSI 과열 종목 수
);

-- 모델 북 — 그날의 북 하나 (_paper/book-log.jsonl)
CREATE TABLE paper_books (
    date         date,
    kind         text,                      -- defensive(수비형) 등
    run_date     date,                      -- 기록한 날 (date 의 다음 날인 경우가 많다)
    bench_price  numeric(12,4),
    note         text,
    PRIMARY KEY (date, kind)
);

-- 모델 북 안의 종목 — 북 하나에 여러 행
CREATE TABLE paper_positions (
    date           date,
    kind           text,
    ticker         text,
    weight         numeric(6,4) NOT NULL CHECK (weight > 0 AND weight <= 0.2),  -- 대회 규정: 종목당 20% 상한
    assumed_entry  numeric(12,4),           -- 그날 종가 진입 가정
    PRIMARY KEY (date, kind, ticker),
    FOREIGN KEY (date, kind) REFERENCES paper_books (date, kind) ON DELETE CASCADE
);

-- TradingAgents 등급 (_agents/agent-log.jsonl)
CREATE TABLE agent_ratings (
    id            serial PRIMARY KEY,
    date          date NOT NULL,            -- 기준일(종가 날짜)
    run_date      date,
    ticker        text NOT NULL,
    rating        text NOT NULL,            -- Buy / Overweight / Hold / Underweight / Sell
    weight        numeric(6,4),             -- 그날 북 안의 비중
    price_target  text,                     -- 'not provided' 가 많아서 숫자가 아니라 text
    horizon       text,
    secs          integer,                  -- 한 종목 돌리는 데 걸린 초
    backend       text,
    quick_model   text,
    deep_model    text,
    analysts      text[],                   -- 배열 타입. ANY(analysts) 로 찾는다
    summary       text,
    UNIQUE (date, ticker)
);

-- 종목 헤드라인 (_headlines/headlines.jsonl) — 가장 큰 표(약 1.8만 행)
CREATE TABLE headlines (
    id         text PRIMARY KEY,
    ticker     text NOT NULL,
    date       date NOT NULL,
    published  timestamptz,
    publisher  text,
    kind       text,
    title      text NOT NULL,
    excess     numeric(10,6),               -- 이후 horizon 거래일 동안 벤치 대비 초과수익. 아직 모르면 NULL
    horizon    integer,
    rel        text[],                      -- 기사에 같이 걸린 티커들 (적재 때 정제 — load.py clean_tickers)
    rel_raw    text[]                       -- yfinance relatedTickers 원본. 'forecast'·'chart' 같은 태그가 섞여 있다(KAN-37)
);
CREATE INDEX headlines_ticker_date ON headlines (ticker, date);

-- 결정·질문 로그 (_decisions/decisions.jsonl)
CREATE TABLE decisions (
    id          text PRIMARY KEY,           -- D-001, Q-010 ...
    date        date NOT NULL,
    kind        text NOT NULL,              -- decision / question
    status      text,
    title       text NOT NULL,
    detail      text,
    owner       text,
    source      text,
    due         date,
    supersedes  text REFERENCES decisions (id) DEFERRABLE INITIALLY DEFERRED  -- 자기 참조: 어떤 결정을 뒤집었나
);

-- 매크로 일정 (.automation/macro-calendar.json)
CREATE TABLE macro_events (
    id           serial PRIMARY KEY,
    date         date,                      -- NULL = 날짜 미정
    name         text NOT NULL,
    kind         text,
    confirmed    boolean NOT NULL,
    watch_days   integer,
    watch        text,
    source       text,
    auto_source  text,                      -- 있으면 수집기가 넣은 것, 없으면 손으로 넣은 것
    note         text
);

-- 일별 종가 (load.py 가 yfinance 로 받는다)
CREATE TABLE prices (
    ticker  text,
    date    date,
    close   numeric(12,4) NOT NULL,
    PRIMARY KEY (ticker, date)
);

-- 읽기 전용 계정 — 슬랙 #dev 봇(personal_wiki tools/hub.py)이 사람이 쓴 SQL 을 이 계정으로 돌린다.
-- 스키마를 통째로 지우고 다시 만들기 때문에 권한도 매번 다시 준다.
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'quant_ro') THEN CREATE ROLE quant_ro LOGIN; END IF;
  -- 테스트 DB(quant_test)·CI 에서도 같은 파일을 쓰니 DB 이름을 박지 않는다
  EXECUTE format('GRANT CONNECT ON DATABASE %I TO quant_ro', current_database());
END $$;
GRANT USAGE ON SCHEMA market TO quant_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA market TO quant_ro;
ALTER ROLE quant_ro SET search_path = market;
ALTER ROLE quant_ro SET default_transaction_read_only = on;
ALTER ROLE quant_ro SET statement_timeout = '10s';
