# /// script
# requires-python = ">=3.11"
# dependencies = ["psycopg[binary]>=3.2", "yfinance>=0.2.50"]
# ///
"""personal/10-market 의 jsonl 과 macro-calendar.json 을 PostgreSQL 로 옮긴다 (KAN-36).

    uv run tools/db/load.py                # schema.sql 로 표를 새로 만들고 전부 다시 채운다
    uv run tools/db/load.py --no-prices    # yfinance 를 건너뛴다(오프라인)

원본은 파일이고 DB 는 사본이다 — 매번 DROP 후 다시 만든다(멱등). 한 트랜잭션이라
중간에 실패하면 이전 상태 그대로 남는다.

환경 변수
    QUANT_VAULT  personal/ 와 .automation/ 이 있는 클론 (기본: 운영 클론)
    DATABASE_URL 접속 문자열 (기본: postgresql:///quant — 이 맥의 로컬 소켓, 내 계정)
"""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

import psycopg

HERE = Path(__file__).resolve().parent
VAULT = Path(os.environ.get("QUANT_VAULT", Path.home() / "orca/projects/quant_auto"))
MARKET = VAULT / "personal/10-market"
DSN = os.environ.get("DATABASE_URL", "postgresql:///quant")
BENCH = "ACWI"  # market_metrics.BENCH_TICKER — 브리핑의 '벤치마크'


def jsonl(rel: str) -> list[dict]:
    p = MARKET / rel
    if not p.exists():
        print(f"  (없음) {rel}")
        return []
    return [json.loads(line) for line in p.open(encoding="utf-8") if line.strip()]


def as_list(v) -> list[str] | None:
    """analysts·rel 은 대개 리스트지만 문자열로 저장된 줄도 있다."""
    if v is None:
        return None
    if isinstance(v, str):
        try:
            v = ast.literal_eval(v)
        except (ValueError, SyntaxError):
            return [v]
    return [str(x) for x in v]


TICKER = re.compile(r"\^?[A-Z0-9][A-Z0-9.=-]{0,14}")


def clean_tickers(v: list[str] | None) -> list[str] | None:
    """relatedTickers 에서 티커만 남긴다(KAN-37).

    yfinance 가 'forecast'·'chart'·'insider-trades' 같은 태그와 "LMT\\nNASDAQ" 처럼
    거래소가 붙은 값을 섞어 준다(14,427건 중 62건). 원본은 rel_raw 에 그대로 둔다.
    """
    if v is None:
        return None
    out = []
    for x in v:
        head = x.split()[0] if x.strip() else ""
        if TICKER.fullmatch(head) and head not in out:
            out.append(head)
    return out


def num(v):
    """'None'·'not provided' 같은 문자열은 NULL 로."""
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load(cur, no_prices: bool) -> dict[str, int]:
    n: dict[str, int] = {}

    rows = jsonl("_buildup/regime-log.jsonl")
    # 같은 날짜가 두 번 찍힌 날이 있다(손으로 다시 돌린 날). 마지막 줄이 이긴다.
    by_date = {r["date"]: r for r in rows}
    cur.executemany(
        "INSERT INTO regimes VALUES (%s,%s,%s,%s,%s,%s)",
        [(r["date"], r.get("above_ma50"), num(r.get("breadth_pct")), r.get("top_group"),
          num(r.get("vix")), r.get("stretched_n")) for r in by_date.values()])
    n["regimes"] = len(by_date)

    books = {(r["date"], r.get("kind", "defensive")): r for r in jsonl("_paper/book-log.jsonl")}
    cur.executemany(
        "INSERT INTO paper_books VALUES (%s,%s,%s,%s,%s)",
        [(d, k, r.get("run_date"), num(r.get("bench_price")), r.get("note")) for (d, k), r in books.items()])
    pos = [(d, k, t, w, num(r.get("assumed_entry", {}).get(t)))
           for (d, k), r in books.items() for t, w in r.get("book", {}).items()]
    cur.executemany("INSERT INTO paper_positions VALUES (%s,%s,%s,%s,%s)", pos)
    n["paper_books"], n["paper_positions"] = len(books), len(pos)

    ratings = {(r["date"], r["ticker"]): r for r in jsonl("_agents/agent-log.jsonl")}
    cur.executemany(
        """INSERT INTO agent_ratings (date, run_date, ticker, rating, weight, price_target, horizon,
               secs, backend, quick_model, deep_model, analysts, summary)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        [(r["date"], r.get("run_date"), r["ticker"], r["rating"], num(r.get("weight")), r.get("price_target"),
          r.get("horizon"), r.get("secs"), r.get("backend"), r.get("quick"), r.get("deep"),
          as_list(r.get("analysts")), r.get("summary")) for r in ratings.values()])
    n["agent_ratings"] = len(ratings)

    heads = {r["id"]: r for r in jsonl("_headlines/headlines.jsonl")}
    with cur.copy("COPY headlines (id, ticker, date, published, publisher, kind, title, excess, horizon, rel, rel_raw) FROM STDIN") as cp:
        for r in heads.values():
            cp.write_row((r["id"], r["ticker"], r["date"], r.get("published"), r.get("publisher"), r.get("kind"),
                          r["title"], num(r.get("excess")), r.get("horizon"),
                          clean_tickers(as_list(r.get("rel"))), as_list(r.get("rel"))))
    n["headlines"] = len(heads)

    dec = jsonl("_decisions/decisions.jsonl")
    cur.executemany(
        "INSERT INTO decisions VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        [(r["id"], r["date"], r["kind"], r.get("status"), r["title"], r.get("detail"), r.get("owner"),
          r.get("source"), r.get("due") or None, r.get("supersedes") or None) for r in dec])
    n["decisions"] = len(dec)

    cal = json.loads((VAULT / ".automation/macro-calendar.json").read_text(encoding="utf-8"))["events"]
    cur.executemany(
        """INSERT INTO macro_events (date, name, kind, confirmed, watch_days, watch, source, auto_source, note)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        [(e.get("date"), e["name"], e.get("kind"), bool(e.get("confirmed")), e.get("watch_days"),
          e.get("watch"), e.get("source"), e.get("auto_source"), e.get("note")) for e in cal])
    n["macro_events"] = len(cal)

    if not no_prices:
        n["prices"] = load_prices(cur)
    return n


def load_prices(cur) -> int:
    import yfinance as yf

    cur.execute("SELECT ticker FROM paper_positions UNION SELECT ticker FROM agent_ratings")
    tickers = sorted({t for (t,) in cur.fetchall()} | {BENCH})
    cur.execute("SELECT least((SELECT min(date) FROM paper_books), (SELECT min(date) FROM agent_ratings))")
    start = (cur.fetchone()[0] or dt.date.today()) - dt.timedelta(days=7)
    print(f"  yfinance: {len(tickers)}종목 · {start} 부터")
    df = yf.download(tickers, start=start.isoformat(), progress=False, auto_adjust=True)["Close"]
    rows = [(t, d.date(), float(v)) for t in df.columns for d, v in df[t].dropna().items()]
    with cur.copy("COPY prices (ticker, date, close) FROM STDIN") as cp:
        for r in rows:
            cp.write_row(r)
    return len(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-prices", action="store_true")
    args = ap.parse_args()
    if not MARKET.exists():
        sys.exit(f"데이터 폴더 없음: {MARKET} (QUANT_VAULT 확인)")

    with psycopg.connect(DSN) as conn:          # 블록을 정상으로 빠져나가면 commit, 예외면 rollback
        with conn.cursor() as cur:
            cur.execute((HERE / "schema.sql").read_text(encoding="utf-8"))
            n = load(cur, args.no_prices)
            # 통계를 새로 모은다. 안 하면 플래너가 행 수를 크게 틀리게 짐작한다
            # (practice 10번에서 rows=28 추정 vs 229 실제로 보인다).
            cur.execute("ANALYZE")
    width = max(map(len, n))
    for k, v in n.items():
        print(f"  market.{k:<{width}}  {v:>6,}행")


if __name__ == "__main__":
    main()
