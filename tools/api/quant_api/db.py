"""DB 연결 — 요청마다 연결 하나를 열고 닫는다(단순함 우선. 연결 풀은 README 의 연습 과제)."""
import os
from collections.abc import Iterator

import psycopg
from psycopg.rows import dict_row

# 기본은 읽기 전용 계정 quant_ro (tools/db/schema.sql). 테스트는 QUANT_DSN 으로 quant_test 를 가리킨다.
DEFAULT_DSN = "postgresql://quant_ro@/quant"


def dsn() -> str:
    return os.environ.get("QUANT_DSN", DEFAULT_DSN)


def get_conn() -> Iterator[psycopg.Connection]:
    """FastAPI 의존성: `conn: Conn` 으로 받으면 요청이 끝날 때 닫힌다."""
    with psycopg.connect(dsn(), row_factory=dict_row, options="-c search_path=market") as conn:
        conn.read_only = True   # API 는 읽기만 한다 — 실수로 UPDATE 를 써도 DB 가 막는다
        yield conn
