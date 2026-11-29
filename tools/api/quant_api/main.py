"""quant DB 읽기 API.

실행:  cd tools/api && uv run uvicorn quant_api.main:app --reload
문서:  http://127.0.0.1:8000/docs  (FastAPI 가 OpenAPI 로 자동 생성)
"""
import datetime as dt
from decimal import Decimal
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel

from .db import get_conn

app = FastAPI(title="quant API", version="0.1.0",
              description="quant_auto 데이터(market 스키마)를 읽기 전용으로 보여 준다.")
Conn = Annotated[psycopg.Connection, Depends(get_conn)]
BENCH = "ACWI"


class Regime(BaseModel):
    date: dt.date
    above_ma50: bool
    breadth_pct: Decimal | None
    top_group: str | None
    vix: Decimal | None


class RegimeChange(BaseModel):
    date: dt.date
    prev_top: str | None
    top_group: str | None


class Position(BaseModel):
    ticker: str
    weight: Decimal


class Book(BaseModel):
    date: dt.date
    kind: str
    note: str | None
    positions: list[Position]


class ScoreRow(BaseModel):
    rating: str
    n: int
    avg_excess_pct: Decimal
    hit_rate_pct: Decimal


class Headline(BaseModel):
    date: dt.date
    ticker: str
    publisher: str | None
    title: str
    rel: list[str] | None


class Overdue(BaseModel):
    id: str
    title: str
    due: dt.date
    days_overdue: int


@app.get("/health")
def health(conn: Conn) -> dict:
    n = conn.execute("SELECT count(*) AS n FROM regimes").fetchone()["n"]
    return {"status": "ok", "regimes": n}


@app.get("/regimes")
def regimes(conn: Conn, limit: Annotated[int, Query(ge=1, le=365)] = 10) -> list[Regime]:
    return conn.execute(
        "SELECT date, above_ma50, breadth_pct, top_group, vix FROM regimes ORDER BY date DESC LIMIT %s",
        (limit,)).fetchall()


@app.get("/regimes/changes")
def regime_changes(conn: Conn) -> list[RegimeChange]:
    """로테이션 1등 그룹이 바뀐 날 (연습 6번)."""
    return conn.execute("""
        SELECT date, prev_top, top_group FROM (
            SELECT date, top_group, lag(top_group) OVER (ORDER BY date) AS prev_top FROM regimes
        ) t
        WHERE top_group IS DISTINCT FROM prev_top AND prev_top IS NOT NULL
        ORDER BY date""").fetchall()


@app.get("/books/latest")
def latest_book(conn: Conn, kind: str = "defensive") -> Book:
    row = conn.execute("SELECT max(date) AS d FROM paper_books WHERE kind = %s", (kind,)).fetchone()
    if row["d"] is None:
        raise HTTPException(404, f"{kind} 북이 없어요")
    return book(row["d"], conn, kind)


@app.get("/books/{date}")
def book(date: dt.date, conn: Conn, kind: str = "defensive") -> Book:
    b = conn.execute("SELECT date, kind, note FROM paper_books WHERE date = %s AND kind = %s",
                     (date, kind)).fetchone()
    if b is None:
        raise HTTPException(404, f"{date} {kind} 북이 없어요")
    b["positions"] = conn.execute(
        "SELECT ticker, weight FROM paper_positions WHERE date = %s AND kind = %s ORDER BY weight DESC, ticker",
        (date, kind)).fetchall()
    return b


@app.get("/ratings/scorecard")
def scorecard(conn: Conn, horizon: Annotated[int, Query(ge=1, le=20)] = 5) -> list[ScoreRow]:
    """TradingAgents 등급별 `horizon` 거래일 뒤 벤치 대비 초과수익·적중률 (연습 7번).

    lead(close, h) 는 'h 행 뒤' — prices 에 거래일만 있어서 'h 거래일 뒤'가 된다.
    """
    return conn.execute("""
        WITH px AS (
            SELECT ticker, date, close, lead(close, %(h)s) OVER (PARTITION BY ticker ORDER BY date) AS close_h
            FROM prices
        ), r AS (
            SELECT a.rating, s.close_h / s.close - 1 AS ret, b.close_h / b.close - 1 AS bench
            FROM agent_ratings a
            JOIN px s ON s.ticker = a.ticker AND s.date = a.date
            JOIN px b ON b.ticker = %(bench)s AND b.date = a.date
            WHERE s.close_h IS NOT NULL AND b.close_h IS NOT NULL
        )
        SELECT rating, count(*) AS n,
               round(avg(ret - bench) * 100, 2) AS avg_excess_pct,
               round(avg((ret > bench)::int) * 100) AS hit_rate_pct
        FROM r GROUP BY rating ORDER BY avg_excess_pct DESC""", {"h": horizon, "bench": BENCH}).fetchall()


@app.get("/headlines")
def headlines(conn: Conn, ticker: str, start: dt.date | None = None, end: dt.date | None = None,
              limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[Headline]:
    """(ticker, date) 인덱스를 타는 조회 (연습 10번)."""
    return conn.execute("""
        SELECT date, ticker, publisher, title, rel FROM headlines
        WHERE ticker = %s AND date >= coalesce(%s, '-infinity'::date) AND date <= coalesce(%s, 'infinity'::date)
        ORDER BY date DESC, published DESC NULLS LAST LIMIT %s""",
        (ticker.upper(), start, end, limit)).fetchall()


@app.get("/questions/overdue")
def overdue(conn: Conn) -> list[Overdue]:
    """기한이 지났는데 아직 열린 질문 (연습 9번)."""
    return conn.execute("""
        SELECT id, title, due, current_date - due AS days_overdue FROM decisions
        WHERE kind = 'question' AND status = 'open' AND due < current_date
        ORDER BY days_overdue DESC, id""").fetchall()
