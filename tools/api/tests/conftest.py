"""테스트 DB 준비 — 진짜 데이터(quant) 대신 손으로 계산할 수 있는 작은 합성 데이터(quant_test).

로컬:  createdb quant_test  (한 번)
CI:    .github/workflows/ci.yml 의 postgres 서비스가 quant_test 를 만든다.
스키마는 운영과 같은 tools/db/schema.sql 을 그대로 쓴다 — 테스트용 스키마를 따로 두면 둘이 갈라진다.
"""
import os
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

TEST_DSN = os.environ.get("TEST_DSN", "postgresql:///quant_test")
SCHEMA = Path(__file__).resolve().parents[2] / "db" / "schema.sql"

# 2026-01-05(월) ~ 01-13(화). 주말(10·11일)이 빠져 있어서 lead(close, 5) 는 '5거래일 뒤' = 01-12 가 된다.
DAYS = ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-01-09", "2026-01-12", "2026-01-13"]
PRICES = {
    "AAA":  [100, 101, 102, 103, 104, 110, 111],   # 5일 +10%
    "BBB":  [100, 99, 98, 97, 96, 95, 94],          # 5일 −5%
    "ACWI": [50, 50, 50, 50, 50, 51, 51],           # 5일 +2%
}


def seed(conn: psycopg.Connection) -> None:
    conn.execute(SCHEMA.read_text())
    conn.execute("SET search_path = market")
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO prices VALUES (%s, %s, %s)",
                        [(t, d, c) for t, cs in PRICES.items() for d, c in zip(DAYS, cs)])
        cur.executemany("INSERT INTO agent_ratings (date, ticker, rating) VALUES (%s, %s, %s)", [
            ("2026-01-05", "AAA", "Overweight"),   # 초과 +8%p, 적중
            ("2026-01-05", "BBB", "Underweight"),  # 초과 −7%p, 빗나감
            ("2026-01-08", "AAA", "Hold"),         # 5거래일 뒤 가격이 없다 → 빠져야 한다
        ])
        cur.executemany("INSERT INTO regimes (date, above_ma50, breadth_pct, top_group, vix) VALUES (%s,%s,%s,%s,%s)", [
            ("2026-01-05", True, 55.0, "기술", 15.1),
            ("2026-01-06", True, 52.5, "기술", 16.0),
            ("2026-01-07", False, 40.0, "에너지", 22.3),
            ("2026-01-08", False, 38.0, "에너지", 24.9),
        ])
        cur.executemany("INSERT INTO paper_books (date, kind, note) VALUES (%s, 'defensive', %s)",
                        [("2026-01-05", "첫 북"), ("2026-01-09", "둘째 북")])
        cur.executemany("INSERT INTO paper_positions (date, kind, ticker, weight) VALUES (%s, 'defensive', %s, %s)", [
            ("2026-01-05", "AAA", 0.20), ("2026-01-05", "BBB", 0.10),
            ("2026-01-09", "AAA", 0.15), ("2026-01-09", "BBB", 0.15), ("2026-01-09", "CCC", 0.20),
        ])
        cur.executemany("INSERT INTO headlines (id, ticker, date, title, rel) VALUES (%s, %s, %s, %s, %s)", [
            ("h1", "AAA", "2026-01-05", "AAA beats", ["AAA"]),
            ("h2", "AAA", "2026-01-07", "AAA guides up", ["AAA", "BBB"]),
            ("h3", "AAA", "2026-01-12", "AAA new CEO", ["AAA"]),
            ("h4", "BBB", "2026-01-06", "BBB misses", ["BBB"]),
        ])
        cur.executemany("INSERT INTO decisions (id, date, kind, status, title, due) VALUES (%s, %s, %s, %s, %s, %s)", [
            ("Q-001", "2019-12-01", "question", "open", "오래된 질문", "2020-01-01"),
            ("Q-002", "2026-01-01", "question", "open", "먼 미래 질문", "2999-01-01"),
            ("Q-003", "2019-12-01", "question", "closed", "닫힌 질문", "2020-01-01"),
            ("D-001", "2019-12-01", "decision", "open", "결정", "2020-01-01"),
        ])
    conn.commit()


@pytest.fixture(scope="session")
def db():
    with psycopg.connect(TEST_DSN) as conn:
        seed(conn)
    os.environ["QUANT_DSN"] = TEST_DSN
    yield TEST_DSN


@pytest.fixture(scope="session")
def client(db):
    from quant_api.main import app
    return TestClient(app)
