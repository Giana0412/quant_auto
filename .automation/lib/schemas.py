#!/usr/bin/env python3
"""체인이 매일 쓰는 데이터 파일의 스키마 검증 (pandera) — 건강검진(health-check.sh)이 부른다.

── 왜 만들었나 ───────────────────────────────────────────────────────────
건강검진은 "파일이 생겼나"만 본다. 파일이 있어도 **안이 망가진** 경우는 못 잡는다 —
이 저장소가 겪은 실패가 전부 그 모양이었다.
  · 휴장일에 직전 거래일 숫자가 오늘 것처럼 나갔다 (README '묵은 시장 데이터')
  · 모델 북의 비중 합이 101% 로 나왔다 (§paper_track: 1/198 을 4자리로 자르면)
  · 종목 진입가가 비어 채점에서 조용히 빠졌다 (§paper_track '가격 없음')
  · 유니버스가 바뀐 날 브레드스가 분모째 달라졌다
그래서 **값의 모양**(열·타입·범위·널·신선도)을 스키마로 적어 두고 매일 맞춰 본다.

── 무엇을 보나 (personal/10-market 아래) ────────────────────────────────────
  _buildup/regime-log.jsonl   레짐 로그   — 브레드스 0~100, VIX 5~100, 날짜 유일, 신선도
  _paper/book-log.jsonl       페이퍼 북   — 비중 합·상한, 진입가 빠짐 없음, 기준 종가 신선도
  _agents/agent-log.jsonl     에이전트 등급 — 등급 값, 비중 0~1, 요약 비어 있지 않음
  _backtest/latest.json       백테스트 캐시 — 적중 ≤ 기간, 적중률 0~100, MDD ≤ 0
  data/YYMMDD-시장데이터.md   그날 브리핑 입력 — 날짜·레짐 줄·종목 후보·모델 포트폴리오 표

시장데이터는 LLM 이 쓴 마크다운이라 줄 모양이 날마다 조금씩 다르다. 그래서 **찾은 것만**
검증하고 못 찾은 것은 건너뛴다(파일 자체가 없는 건 건강검진이 따로 🔴 로 센다).

── 신선도 (휴장 처리) ────────────────────────────────────────────────────
체인은 KST 06:00 = 미 동부 전날 17:00 에 돈다. 기대하는 마지막 종가일 = 점검일 전날 기준
가장 가까운 평일. 미국 휴장일 달력은 안 쓴다 — 대신 **영업일로 1일 늦은 것까지는 정상**
(휴장 하루)으로 보고, 2영업일 이상 늦으면 묵은 데이터로 본다. 달력을 안 쓰는 이유는
체인이 의존성 하나(달력 패키지)에 또 기대면 그 패키지가 깨질 때 점검이 조용해지기 때문이다.

── 경고 수준 ─────────────────────────────────────────────────────────────
2026-11-30 도입 — 첫날부터 체인을 막지 않는다. 위반은 건강검진 로그에 `경고:` 줄로
남고(🔴 가 아니라서 오류 카운트에 안 섞인다) 정상 메시지 밑에 한 줄 붙는다. 한 달 돌려 본
뒤 오탐이 없으면 PROBLEMS(🔴)로 올린다.

사용:
  .automation/.venv/bin/python .automation/lib/schemas.py [YYMMDD] [--vault DIR] [--strict]
    출력: 위반 한 줄씩 `경고: <출처> — <내용>`. 없으면 `OK`. 종료코드는 기본 0, --strict 면 위반 시 1.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import warnings
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
import pandera.pandas as pa  # noqa: E402

DEFAULT_VAULT = Path.home() / "orca/projects/quant_auto"
RATINGS = ["Buy", "Overweight", "Hold", "Underweight", "Sell"]
BOOK_KINDS = ["defensive", "equal_weight"]
STALE_BDAYS = 2          # 기대 종가일보다 영업일로 이만큼 이상 늦으면 묵은 데이터


# ── 신선도 ────────────────────────────────────────────────────────────────

def expected_close(target: date) -> date:
    """점검일(KST 아침)에 받을 수 있는 가장 최근 미국 종가일 = 전날 이전의 가장 가까운 평일."""
    d = target - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def bday_lag(last: date, expected: date) -> int:
    """last 가 expected 보다 영업일로 며칠 늦나 (같거나 앞서면 0)."""
    if last >= expected:
        return 0
    return int(np.busday_count(last.isoformat(), expected.isoformat()))


# ── 스키마 ────────────────────────────────────────────────────────────────

REGIME = pa.DataFrameSchema({
    "date": pa.Column("datetime64[ns]", nullable=False, unique=True, coerce=True),
    "above_ma50": pa.Column(bool, nullable=False, coerce=True),
    "breadth_pct": pa.Column(float, pa.Check.in_range(0, 100), nullable=False, coerce=True),
    "top_group": pa.Column(str, pa.Check.str_length(min_value=1), nullable=False, coerce=True),
    "vix": pa.Column(float, pa.Check.in_range(5, 100), nullable=False, coerce=True),
    "stretched_n": pa.Column(int, pa.Check.ge(0), nullable=False, coerce=True),
}, strict=False)

# 북 한 스냅샷 = 한 줄. 종목별 값은 _flatten_book 이 요약해 둔다.
BOOK = pa.DataFrameSchema({
    "date": pa.Column("datetime64[ns]", nullable=False, coerce=True),
    "run_date": pa.Column("datetime64[ns]", nullable=False, coerce=True),
    "kind": pa.Column(str, pa.Check.isin(BOOK_KINDS), nullable=False),
    "n_pos": pa.Column(int, pa.Check.ge(1), nullable=False),
    # 방어형은 섹터 상한 때문에 현금이 남아 합이 1 보다 작다(0.78~0.99). 1 을 넘으면 반올림 사고.
    "w_sum": pa.Column(float, pa.Check.in_range(0.5, 1.0005), nullable=False, coerce=True),
    "w_max": pa.Column(float, pa.Check.in_range(0, 0.2001), nullable=False, coerce=True),
    "n_no_entry": pa.Column(int, pa.Check.eq(0), nullable=False),     # 진입가 없는 종목
    "min_entry": pa.Column(float, pa.Check.gt(0), nullable=False, coerce=True),
    "bench_price": pa.Column(float, pa.Check.gt(0), nullable=False, coerce=True),
}, checks=[
    pa.Check(lambda d: d["date"] <= d["run_date"], element_wise=False, name="date<=run_date",
             error="기준 종가일이 실행일보다 미래"),
    pa.Check(lambda d: ~d["kind"].eq("equal_weight") | d["w_sum"].between(0.99, 1.0005),
             name="equal_weight_sum~1", error="동일가중인데 비중 합이 1 이 아님"),
], unique=["date", "kind"], strict=False)

AGENT = pa.DataFrameSchema({
    "ticker": pa.Column(str, pa.Check.str_matches(r"^[A-Z0-9][A-Z0-9.\-]{0,9}$"), nullable=False),
    "rating": pa.Column(str, pa.Check.isin(RATINGS), nullable=False),
    "summary": pa.Column(str, pa.Check.str_length(min_value=20), nullable=False),   # 빈 요약
    "date": pa.Column("datetime64[ns]", nullable=False, coerce=True),
    "weight": pa.Column(float, pa.Check.in_range(0, 1), nullable=False, coerce=True),
    "secs": pa.Column(float, pa.Check.gt(0), nullable=False, coerce=True),
}, strict=False)

BACKTEST = pa.DataFrameSchema({
    "as_of": pa.Column("datetime64[ns]", nullable=False, coerce=True),
    "periods": pa.Column(int, pa.Check.ge(1), nullable=False, coerce=True),
    "hits": pa.Column(int, pa.Check.ge(0), nullable=False, coerce=True),
    "hit_rate": pa.Column(float, pa.Check.in_range(0, 100), nullable=False, coerce=True),
    "mdd": pa.Column(float, pa.Check.le(0), nullable=False, coerce=True),
}, checks=[pa.Check(lambda d: d["hits"] <= d["periods"], name="hits<=periods")], strict=False)

# 시장데이터.md 의 '레짐' 줄 → 한 줄짜리 표
MKT_HEAD = pa.DataFrameSchema({
    "bench": pa.Column(float, pa.Check.gt(0), nullable=False, coerce=True),
    "vol30": pa.Column(float, pa.Check.in_range(0, 300), nullable=False, coerce=True),
    "vix": pa.Column(float, pa.Check.in_range(5, 100), nullable=True, coerce=True),
}, strict=False)

# '모델 포트폴리오' 표 (비중은 % 단위 숫자)
MKT_BOOK = pa.DataFrameSchema({
    "티커": pa.Column(str, pa.Check.str_matches(r"^[A-Z0-9][A-Z0-9.\-]{0,9}$"), nullable=False),
    "비중": pa.Column(float, pa.Check.in_range(0, 20.5), nullable=False, coerce=True),
    "소속": pa.Column(str, pa.Check.str_length(min_value=1), nullable=False, required=False),
    "섹터": pa.Column(str, pa.Check.str_length(min_value=1), nullable=False, required=False),
}, checks=[pa.Check(lambda d: d["비중"].sum() <= 100.5, name="weights_sum<=100")], strict=False)

# '종목 후보' 표 — 숫자 칸이 비거나 nan 이면 안 된다
MKT_CAND = pa.DataFrameSchema({
    # 표 모양은 날마다 조금씩 다르다(구분 열 유무 등) — 있는 열만 본다
    "구분": pa.Column(str, pa.Check.isin(["상위", "하위"]), nullable=False, required=False),
    "티커": pa.Column(str, pa.Check.str_length(min_value=1), nullable=False),
    "scr(위험조정)": pa.Column(float, pa.Check.in_range(-30, 30), nullable=False, coerce=True, required=False),
    "1개월": pa.Column(float, pa.Check.in_range(-100, 1000), nullable=False, coerce=True, required=False),
    "베타": pa.Column(float, pa.Check.in_range(-5, 15), nullable=False, coerce=True, required=False),
}, strict=False)


# ── 읽기 ──────────────────────────────────────────────────────────────────

def _jsonl(p: Path) -> pd.DataFrame:
    rows = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    return pd.DataFrame(rows)


def _flatten_book(rows: list[dict]) -> pd.DataFrame:
    out = []
    for r in rows:
        book, entry = r.get("book") or {}, r.get("assumed_entry") or {}
        w = list(book.values())
        out.append(dict(
            date=r.get("date"), run_date=r.get("run_date") or r.get("date"), kind=r.get("kind"),
            n_pos=len(book), w_sum=float(sum(w)) if w else np.nan, w_max=float(max(w)) if w else np.nan,
            n_no_entry=sum(1 for s in book if not entry.get(s)),
            min_entry=float(min((entry[s] for s in book if entry.get(s)), default=np.nan)),
            bench_price=r.get("bench_price"),
        ))
    return pd.DataFrame(out)


def _md_tables(text: str) -> dict[str, pd.DataFrame]:
    """'## 제목' 아래 마크다운 표 → DataFrame (칸은 문자열 그대로, 빈 칸은 '').

    같은 절 안에 '**상위**'·'**하위**' 처럼 표가 둘로 갈려도, 첫 표와 머리글이 같으면 이어 붙인다.
    """
    out: dict[str, pd.DataFrame] = {}
    for sec in re.split(r"(?m)^## ", text)[1:]:
        title, _, body = sec.partition("\n")
        blocks, cur = [], []
        for l in body.splitlines():
            if l.startswith("|"):
                cur.append(l)
            elif cur:
                blocks.append(cur)
                cur = []
        if cur:
            blocks.append(cur)
        frames = []
        for b in blocks:
            if len(b) < 3:
                continue
            cells = [[c.strip() for c in l.strip().strip("|").split("|")] for l in b]
            rows = [r for r in cells[2:] if len(r) == len(cells[0])]
            # 구분 행('── 상위 ──' 같은 소제목 줄)은 데이터가 아니다
            rows = [r for r in rows if not (r[0].startswith("**") or r[0].startswith("──"))]
            if rows:
                frames.append(pd.DataFrame(rows, columns=cells[0]))
        if frames:
            first = frames[0]
            out.setdefault(title.strip(), pd.concat([f for f in frames if list(f.columns) == list(first.columns)],
                                                    ignore_index=True))
    return out


def _num(s: pd.Series) -> pd.Series:
    """'+22.1%'·'8.1%'·'-0.0' → 숫자. 못 읽으면 NaN (스키마가 nullable=False 로 잡는다)."""
    return pd.to_numeric(s.astype(str).str.replace(r"[%\s+]", "", regex=True), errors="coerce")


# ── 위반 수집 ─────────────────────────────────────────────────────────────

TABLE_CHECKS = {"hits<=periods", "multiple_fields_uniqueness", "date<=run_date", "equal_weight_sum~1",
                "weights_sum<=100"}


def _check(schema: pa.DataFrameSchema, df: pd.DataFrame, src: str) -> list[str]:
    try:
        schema.validate(df, lazy=True)
        return []
    except pa.errors.SchemaErrors as e:
        fc = e.failure_cases
        msgs, seen = [], set()
        for _, r in fc.iterrows():
            col = r.get("column")
            if r.get("check") in TABLE_CHECKS:      # 표 전체 검사는 열마다 되풀이돼 나온다 — 한 번만
                col = None
            what = f"{col}: {r.get('check')}" if isinstance(col, str) else f"{r.get('check')}"
            if what in seen:
                continue
            seen.add(what)
            n = int((fc["check"] == r.get("check")).sum() if col is None
                    else ((fc["check"] == r.get("check")) & (fc["column"] == col)).sum())
            case = r.get("failure_case")
            ex = "" if col is None or case is None or (isinstance(case, float) and np.isnan(case)) else f" 예: {case!r}"
            msgs.append(f"{src} — {what} 위반 {n}건{ex}")
        return msgs
    except pa.errors.SchemaError as e:     # lazy 가 아닌 경로(열 자체가 없을 때 등)
        return [f"{src} — {e}"]


def _fresh(last: pd.Timestamp, target: date, src: str, label: str) -> list[str]:
    lag = bday_lag(last.date(), expected_close(target))
    if lag >= STALE_BDAYS:
        return [f"{src} — {label} {last.date()} 가 기대 종가일 {expected_close(target)} 보다 영업일 {lag}일 묵음"]
    return []


# ── 파일별 점검 ───────────────────────────────────────────────────────────

def check_regime(mk: Path, target: date) -> list[str]:
    p, src = mk / "_buildup/regime-log.jsonl", "regime-log"
    if not p.exists():
        return [f"{src} — 파일 없음"]
    df = _jsonl(p)
    out = _check(REGIME, df, src)
    if "date" not in df or df["date"].isna().all():
        return out
    last = pd.to_datetime(df["date"]).max()
    # 기록일은 '실행일'(KST)이라 점검일과 비교한다 — 며칠째 안 쌓였나
    gap = (target - last.date()).days
    if gap > 4:
        out.append(f"{src} — 마지막 줄 {last.date()} 가 점검일 {target} 보다 {gap}일 전 (체인이 안 쌓음)")
    # 화~금(KST) 실행인데 직전 줄과 값이 소수점까지 같으면 묵은 값을 다시 적은 것(휴장일 함정).
    # 토·일·월 실행은 같은 금요일 종가를 받으니 같은 게 정상이다.
    d = df.assign(date=pd.to_datetime(df["date"])).sort_values("date").tail(2)
    if len(d) == 2:
        a, b = d.iloc[0], d.iloc[1]
        same = (a["vix"], a["breadth_pct"]) == (b["vix"], b["breadth_pct"])
        if same and b["date"].weekday() in (1, 2, 3, 4):
            out.append(f"{src} — {b['date'].date()} 줄이 직전 줄과 VIX·브레드스가 똑같음 (휴장 묵은 값?)")
    return out


def check_book(mk: Path, target: date) -> list[str]:
    p, src = mk / "_paper/book-log.jsonl", "book-log"
    if not p.exists():
        return [f"{src} — 파일 없음"]
    rows = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    df = _flatten_book(rows)
    out = _check(BOOK, df, src)
    if "date" in df and df["date"].notna().any():
        out += _fresh(pd.to_datetime(df["date"]).max(), target, src, "마지막 기준 종가")
    return out


def check_agents(mk: Path, target: date) -> list[str]:
    p, src = mk / "_agents/agent-log.jsonl", "agent-log"
    if not p.exists():
        return [f"{src} — 파일 없음"]
    return _check(AGENT, _jsonl(p), src)


def check_backtest(mk: Path, target: date) -> list[str]:
    p, src = mk / "_backtest/latest.json", "backtest"
    if not p.exists():
        return []          # 첫 월요일 전엔 원래 없다 (건강검진도 정상으로 본다)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return [f"{src} — JSON 파싱 실패: {e}"]
    return _check(BACKTEST, pd.DataFrame([{k: d.get(k) for k in ("as_of", "periods", "hits", "hit_rate", "mdd")}]), src)


def check_market_md(mk: Path, yymmdd: str) -> list[str]:
    p, src = mk / f"data/{yymmdd}-시장데이터.md", f"{yymmdd}-시장데이터"
    if not p.exists():
        return []          # 없는 건 건강검진이 이미 🔴 로 센다 — 여기선 중복해서 세지 않는다
    text, out = p.read_text(encoding="utf-8"), []
    want = f"20{yymmdd[:2]}-{yymmdd[2:4]}-{yymmdd[4:]}"
    m = re.search(r"(?m)^date:\s*(\S+)", text)
    if not m:
        out.append(f"{src} — frontmatter date 없음")
    elif m.group(1) != want:
        out.append(f"{src} — frontmatter date {m.group(1)} ≠ 파일명 날짜 {want}")
    h = re.search(r"벤치마크\s+([\d.,]+)\s*·\s*30일변동성\s+([\d.]+)%", text)
    v = re.search(r"VIX\s+([\d.]+)", text)
    if h:
        out += _check(MKT_HEAD, pd.DataFrame([dict(
            bench=float(h.group(1).replace(",", "")), vol30=float(h.group(2)),
            vix=float(v.group(1)) if v else np.nan)]), f"{src} 레짐 줄")
    tabs = _md_tables(text)
    if "모델 포트폴리오" in tabs:
        t = tabs["모델 포트폴리오"].copy()
        t = t[~t["티커"].str.contains("미배분")]      # '(미배분)' 줄은 종목이 아니다
        t["비중"] = _num(t["비중"]) if "비중" in t else np.nan
        out += _check(MKT_BOOK, t, f"{src} 모델 포트폴리오")
    if "종목 후보" in tabs:
        t = tabs["종목 후보"].copy()
        t["티커"] = t["티커"].str.replace(r"\s*⚡.*$", "", regex=True)      # '⚡RSI72' 꼬리표
        for c in ("scr(위험조정)", "1개월", "베타"):
            if c in t:
                t[c] = _num(t[c])
        out += _check(MKT_CAND, t, f"{src} 종목 후보")
    return out


def validate_all(vault: Path, yymmdd: str) -> list[str]:
    target = datetime.strptime(yymmdd, "%y%m%d").date()
    mk = vault / "personal/10-market"
    out: list[str] = []
    for fn in (check_regime, check_book, check_agents, check_backtest):
        try:
            out += fn(mk, target)
        except Exception as e:      # 검증기가 죽어서 점검 전체를 못 보는 일은 없어야 한다
            out.append(f"{fn.__name__} — 검증기 오류 {type(e).__name__}: {e}")
    try:
        out += check_market_md(mk, yymmdd)
    except Exception as e:
        out.append(f"check_market_md — 검증기 오류 {type(e).__name__}: {e}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("사용:")[0].splitlines()[0])
    ap.add_argument("yymmdd", nargs="?", default=None)
    ap.add_argument("--vault", default=None)
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()
    from zoneinfo import ZoneInfo
    yymmdd = a.yymmdd or datetime.now(ZoneInfo("Asia/Seoul")).strftime("%y%m%d")
    vault = Path(a.vault) if a.vault else Path(os.environ.get("VAULT_DIR", DEFAULT_VAULT))
    problems = validate_all(vault, yymmdd)
    for p in problems:
        print(f"경고: {p}")
    if not problems:
        print("OK")
    return 1 if (problems and a.strict) else 0


if __name__ == "__main__":
    sys.exit(main())
