# /// script
# requires-python = ">=3.11"
# dependencies = ["duckdb==2.0.1"]
# ///
"""로컬 파일을 DuckDB 로 바로 질문한다 — PostgreSQL 없이 (load.py 와 달리 적재 단계가 없다).

    uv run tools/db/duck.py                          # REPL (세미콜론으로 끝낸다 · .tables · .schema 뷰 · .quit)
    uv run tools/db/duck.py "SELECT study, count(*) FROM ledger GROUP BY 1"   # 한 번만 실행
    uv run tools/db/duck.py --csv "SELECT ..." > out.csv                      # CSV 로 내보내기

시작할 때 파일을 **뷰**로 등록한다(복사 안 함 — 질문할 때마다 파일을 읽으니 늘 최신이다):

  리서치 캐시 (QA_RESEARCH_RUNS, 기본 <저장소 본체>/ml/research/runs — ml/research/README.md)
    ledger            ledger.jsonl 실험 장부 (ts, study, name, params JSON, metrics JSON, git, notes)
    <파일이름>         그 아래 모든 *.parquet (예: monthly_2005 → 월말 패널). 이름 규칙은 아래 sanitize
  파이프라인 기록 (QUANT_VAULT 의 personal/10-market, 기본 운영 클론)
    regimes · paper_books · paper_positions · agent_ratings · decisions · headlines · backtest
    그 밖의 *.csv 는 csv_<파일이름> 으로
  없는 파일은 건너뛴다(이 맥에 캐시가 없을 수 있다). 시작 때 무엇을 등록했는지 한 줄씩 보여 준다.

🔴 읽기 전용이다. 단일 SELECT(WITH·FROM-first·UNION 포함)·DESCRIBE·SUMMARIZE·SHOW·EXPLAIN 만 받는다 —
CREATE·INSERT·COPY·ATTACH·SET 은 거절한다. DB 는 메모리(:memory:)라 끝나면 사라지고 원본 파일은 건드리지 않는다.
다만 SELECT 는 read_csv('경로') 같은 함수로 **다른 로컬 파일도 읽을 수 있다** — 내 맥에서 내가 돌리는 도구라 막지 않았다.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent


def _main_root() -> Path:
    """저장소 본체 경로 — ml/research/panel.py 와 같은 규칙: worktree 안에서도 본체의 캐시를 본다."""
    p = str(HERE.parents[1])
    mark = "/.claude/worktrees/"
    return Path(p.split(mark)[0]) if mark in p else Path(p)


RUNS = Path(os.environ.get("QA_RESEARCH_RUNS", _main_root() / "ml" / "research" / "runs"))
VAULT = Path(os.environ.get("QUANT_VAULT", Path.home() / "orca/projects/quant_auto"))
MARKET = VAULT / "personal/10-market"

# 허용하는 첫 단어 — DESCRIBE·SHOW·SUMMARIZE 는 DuckDB 가 SELECT 로 분류하지 않아 따로 받는다
OK_FIRST = {"describe", "show", "summarize", "explain"}


def sanitize(name: str) -> str:
    n = re.sub(r"\W+", "_", name).strip("_").lower()
    return f"t_{n}" if not n or n[0].isdigit() else n


def lit(p: Path) -> str:
    return "'" + str(p).replace("'", "''") + "'"


def register(con: duckdb.DuckDBPyConnection) -> list[str]:
    """뷰 등록. 반환: 사람이 읽을 등록 내역."""
    made: list[str] = []

    def view(name: str, sql: str, note: str):
        con.execute(f'CREATE OR REPLACE VIEW "{name}" AS {sql}')
        n = con.sql(f'SELECT count(*) FROM "{name}"').fetchall()[0][0]
        made.append(f"  {name:<22}{n:>9,}행  {note}")

    def jsonl(name: str, rel: str, cols: str | None = None):
        p = MARKET / rel
        if not p.exists():
            return
        extra = f", columns={cols}" if cols else ""
        view(name, f"SELECT * FROM read_json({lit(p)}, format='newline_delimited'{extra})", rel)

    # ── 리서치 캐시 ──
    lg = RUNS / "ledger.jsonl"
    if lg.exists():
        view("ledger", f"SELECT * FROM read_json({lit(lg)}, format='newline_delimited', columns={{"
                       "ts:'TIMESTAMP', study:'VARCHAR', name:'VARCHAR', params:'JSON', metrics:'JSON',"
                       "git:'VARCHAR', notes:'VARCHAR'})", "ledger.jsonl (metrics->>'키' 로 꺼낸다)")
    used = set()
    for f in sorted(RUNS.rglob("*.parquet")) if RUNS.exists() else []:
        nm = sanitize(f.stem)
        if nm in used or nm in {"ledger"}:        # 같은 이름이면 부모 폴더를 붙인다
            nm = sanitize(f"{f.parent.name}_{f.stem}")
        used.add(nm)
        view(nm, f"SELECT * FROM read_parquet({lit(f)})", str(f.relative_to(RUNS)))

    # ── 파이프라인 기록 ──
    jsonl("regimes", "_buildup/regime-log.jsonl")
    jsonl("paper_books", "_paper/book-log.jsonl",
          "{date:'DATE', run_date:'DATE', kind:'VARCHAR', book:'MAP(VARCHAR, DOUBLE)',"
          " assumed_entry:'MAP(VARCHAR, DOUBLE)', bench_price:'DOUBLE', note:'VARCHAR'}")
    if "paper_books" in {r.split()[0] for r in made}:
        # 북 한 줄 → 종목 한 줄 (tools/db/schema.sql 의 paper_positions 와 같은 모양)
        view("paper_positions",
             'SELECT b.date, b.kind, e.key AS ticker, e.value AS weight, b.assumed_entry[e.key] AS entry_px'
             ' FROM paper_books b, UNNEST(map_entries(b.book)) AS t(e)', "paper_books 를 종목별로 편 것")
    jsonl("agent_ratings", "_agents/agent-log.jsonl")
    jsonl("decisions", "_decisions/decisions.jsonl")
    jsonl("headlines", "_headlines/headlines.jsonl")
    bt = MARKET / "_backtest/latest.json"
    if bt.exists():
        view("backtest", f"SELECT * FROM read_json({lit(bt)})", "_backtest/latest.json")
    for f in sorted(MARKET.rglob("*.csv")) if MARKET.exists() else []:
        view(sanitize("csv_" + f.stem), f"SELECT * FROM read_csv({lit(f)}, header=true)", str(f.relative_to(MARKET)))
    return made


def check_readonly(con: duckdb.DuckDBPyConnection, sql: str) -> str | None:
    """읽기 전용이 아니면 거절 사유, 괜찮으면 None."""
    try:
        stmts = con.extract_statements(sql)
    except duckdb.Error as e:
        return f"SQL 을 읽지 못했다: {e}"
    if not stmts:
        return "빈 문장"
    for s in stmts:
        first = s.query.lstrip().split(None, 1)[0].lower().rstrip(";") if s.query.strip() else ""
        if s.type != duckdb.StatementType.SELECT and first not in OK_FIRST:
            return f"읽기 전용이다 — {first.upper() or '?'} 문은 못 쓴다 (SELECT·WITH·DESCRIBE·SUMMARIZE·SHOW·EXPLAIN 만)"
    return None


def run(con: duckdb.DuckDBPyConnection, sql: str, as_csv: bool = False) -> int:
    bad = check_readonly(con, sql)
    if bad:
        print(bad, file=sys.stderr)
        return 1
    try:
        for s in con.extract_statements(sql):
            rel = con.sql(s.query)
            if rel is None:
                continue
            if as_csv:
                w = csv.writer(sys.stdout)
                w.writerow(rel.columns)
                w.writerows(rel.fetchall())
            else:
                rel.show(max_rows=60, max_width=160)
    except duckdb.Error as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    return 0


def repl(con: duckdb.DuckDBPyConnection):
    print("duck> 세미콜론(;)으로 끝낸다 · .tables · .schema <뷰> · .quit")
    buf = ""
    while True:
        try:
            line = input("duck> " if not buf else "  ... ")
        except (EOFError, KeyboardInterrupt):
            print()
            return
        t = line.strip()
        if not buf and t.startswith("."):
            if t in (".quit", ".exit", ".q"):
                return
            if t == ".tables":
                run(con, "SELECT view_name AS view FROM duckdb_views() WHERE NOT internal ORDER BY 1")
            elif t.startswith(".schema"):
                parts = t.split()
                run(con, f'DESCRIBE "{parts[1]}"' if len(parts) > 1 else "SELECT view_name, sql FROM duckdb_views() WHERE NOT internal")
            else:
                print("모르는 명령")
            continue
        buf += line + "\n"
        if buf.rstrip().endswith(";"):
            run(con, buf)
            buf = ""


def main() -> int:
    ap = argparse.ArgumentParser(description="로컬 파일을 DuckDB 로 질문 (읽기 전용)")
    ap.add_argument("sql", nargs="?", help="한 번만 실행할 SQL. 없으면 REPL")
    ap.add_argument("--csv", action="store_true", help="결과를 CSV 로 stdout 에")
    a = ap.parse_args()
    con = duckdb.connect(":memory:")
    made = register(con)
    log = sys.stderr if (a.sql or a.csv) else sys.stdout
    print(f"[duck] 뷰 {len(made)}개 (duckdb {duckdb.__version__}) · 리서치 캐시 {RUNS} · 기록 {MARKET}", file=log)
    if not made:
        print("  등록된 파일이 없다 — QA_RESEARCH_RUNS / QUANT_VAULT 를 확인", file=log)
    elif not a.sql:
        print("\n".join(made), file=log)
    if a.sql:
        return run(con, a.sql, a.csv)
    repl(con)
    return 0


if __name__ == "__main__":
    sys.exit(main())
