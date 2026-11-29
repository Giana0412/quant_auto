import datetime as dt

import psycopg
import pytest

from quant_api.db import get_conn


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "regimes": 4}


def test_regimes_newest_first_and_limit(client):
    rows = client.get("/regimes", params={"limit": 2}).json()
    assert [r["date"] for r in rows] == ["2026-01-08", "2026-01-07"]


@pytest.mark.parametrize("limit", [0, 366, "abc"])
def test_regimes_rejects_bad_limit(client, limit):
    assert client.get("/regimes", params={"limit": limit}).status_code == 422


def test_regime_changes_only_the_switch_day(client):
    assert client.get("/regimes/changes").json() == [
        {"date": "2026-01-07", "prev_top": "기술", "top_group": "에너지"}]


def test_latest_book(client):
    b = client.get("/books/latest").json()
    assert b["date"] == "2026-01-09"
    assert [(p["ticker"], float(p["weight"])) for p in b["positions"]] == [("CCC", 0.2), ("AAA", 0.15), ("BBB", 0.15)]


def test_missing_book_is_404(client):
    assert client.get("/books/2026-01-06").status_code == 404
    assert client.get("/books/latest", params={"kind": "aggressive"}).status_code == 404


def test_scorecard_matches_hand_calculation(client):
    rows = {r["rating"]: r for r in client.get("/ratings/scorecard").json()}
    # AAA 100→110 (+10%) vs ACWI 50→51 (+2%) = +8%p · BBB 100→95 (−5%) − 2% = −7%p
    assert float(rows["Overweight"]["avg_excess_pct"]) == 8.0
    assert float(rows["Overweight"]["hit_rate_pct"]) == 100
    assert float(rows["Underweight"]["avg_excess_pct"]) == -7.0
    assert float(rows["Underweight"]["hit_rate_pct"]) == 0
    assert "Hold" not in rows          # 01-08 + 5거래일은 데이터 밖
    assert list(rows) == ["Overweight", "Underweight"]   # 초과수익 내림차순


def test_scorecard_horizon_one_day(client):
    rows = {r["rating"]: r for r in client.get("/ratings/scorecard", params={"horizon": 1}).json()}
    assert float(rows["Overweight"]["avg_excess_pct"]) == 1.0      # 100→101, 벤치 0
    assert float(rows["Hold"]["avg_excess_pct"]) == 0.97           # 01-08→01-09: 103→104 (+0.97%), 벤치 50→50
    assert rows["Hold"]["n"] == 1


def test_headlines_date_window(client):
    rows = client.get("/headlines", params={"ticker": "aaa", "start": "2026-01-06", "end": "2026-01-10"}).json()
    assert [r["title"] for r in rows] == ["AAA guides up"]


def test_overdue_questions(client):
    rows = client.get("/questions/overdue").json()
    assert [r["id"] for r in rows] == ["Q-001"]
    assert rows[0]["days_overdue"] == (dt.date.today() - dt.date(2020, 1, 1)).days


def test_api_connection_is_read_only(db):
    gen = get_conn()            # FastAPI 가 하는 것처럼 의존성 제너레이터를 직접 돌린다
    conn = next(gen)            # (gen 을 변수로 잡아 둬야 한다 — 버리면 바로 닫힌다)
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        conn.execute("DELETE FROM regimes")
    gen.close()


def test_schema_enforces_20pct_cap(db):
    """대회 규정(종목당 20%)이 DB 의 CHECK 제약으로 막히는지."""
    with psycopg.connect(db) as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO market.paper_positions VALUES ('2026-01-05', 'defensive', 'ZZZ', 0.25, NULL)")
