#!/usr/bin/env python3
"""KR-2 — DART 잠정실적 공시 뒤 drift(PEAD)가 한국 중소형주에서 비용 뒤에도 남는가 (설계 고정 2026-12-02, 결과 보기 전).

── 왜 ──────────────────────────────────────────────────────────────────────
미국 PEAD(ml/pead)는 drift20 Q5−Q1 +0.72%(t 3.6)가 2020년 이후에만 있었고 비용을 다 넣으면 사라졌다. KR-1 에서 한국 중소형주
가격 신호는 전부 탈락했다. 가격이 아닌 **정보 이벤트**(실적)에서는 커버리지가 얇은 한국 중소형주가 늦게 반응하는가.

── 이벤트 ──────────────────────────────────────────────────────────────────
DART 거래소공시 중 공정공시(kind I, detail I002), 보고서명에 "영업(잠정)실적" — 연결·별도 둘 다. 제외: 정정([기재정정]·[첨부정정]),
"(자회사의주요경영사항)", "(월별)". 같은 종목의 이벤트가 30달력일 안에 또 있으면 첫 것만(같은 분기 연결/별도 중복 제거).
접수일 d (시각 없음) → day 0 = d 이상 첫 거래일. 🔴 장중·장후 공시를 구별할 수 없으므로 신호는 **day +1 종가**에 안다고 보고,
보유는 day +2 … +61 (60 세션).
본문 표(document API)에서 "영업이익 / 당해실적" 행의 당기실적·전년동기실적과 단위(원·천원·백만원·억원)를 읽는다.
적격(day −2 기준): KR-1 과 같다 — 시총 근사 101~1000위, 252세션 이력, 거래됨, 직전 60세션 거래 80%, 종가 ≥ 1,000원.

── 신호 2개 (고정) ────────────────────────────────────────────────────────
SUE  (영업이익_당기 − 영업이익_전년동기) / 시총 근사(day −2)          — 실적 숫자의 놀람 (Bernard–Thomas 류, 애널리스트 예상 없음)
EAR  Σ_{day 0..+1} (r_i − r_시장EW)   r_시장EW = 그날 거래된 전 종목 동일가중  — 가격이 읽은 놀람 (Brandt et al. 2008)

── 포트폴리오 (구현 가능, 롱온리) ─────────────────────────────────────────
· 5분위 경계는 **직전 365일** 적격 이벤트의 신호 분포로 정한다(미래 이벤트 안 봄). 직전 이벤트 100개 미만이면 거래 안 함(첫 해는 경계용).
· 신호 ≥ 80분위 이벤트를 day +1 종가에 사서 day +61 종가에 판다. 보유 중인 이름들을 매일 동일가중(같은 종목이 겹치면 한 번만).
· 기준 = 적격 종목 전체 동일가중(KR-1 의 EW, 직전 월말 적격 집합, 비용 안 뺌 — 전략에 불리한 쪽).
· 비용: 진입·청산 각 10bp × 그날 진입/청산 비중 + 청산 비중 × 연도별 거래세(KR-1 표). 보유 중 동일가중 재조정 비용은 무시(근사).
· 보유 이름이 0인 날은 초과수익 0(그날 청산 비용만 뺀다). 폐지 종목 이후 수익 0, 민감도는 비합병 폐지 다음 날 −100% (KR-1 과 같다).

── 판정 (사전 규칙) ────────────────────────────────────────────────────────
1차    월별 Σ(일간 순초과수익) 평균, Newey–West t.
통과   Holm p < 0.05 (2개 한 가족) ∧ 두 하위 구간(진입 2015-09~2020-12 / 2021-01~2026-11) 평균 양수 ∧ 상폐 −100% 에서도 양수.
서술   이벤트 시간 CAR(+2,+61)(시장EW 대비) 분위별 평균과 Q5−Q1 (월별 평균의 NW t). 공시 수·적격 수·파싱 실패 수.
점검   심은 신호: CAR(+2,+61) 자체를 신호로 → 크게 이겨야 정상. 미래 차단: 경계는 과거 이벤트만(테스트).
장부   research.registry, study = "kr-pead", 신호마다 한 줄.

── 사전 기대 ────────────────────────────────────────────────────────────────
한국 문헌은 PEAD 가 존재하고 소형주에서 더 크다고 보고해 왔다. 다만 (1) 잠정실적은 자율 공시라 중소형 중에서도 IR 이 활발한 쪽만
낸다(선택 편향 — 정보가 이미 잘 퍼지는 쪽), (2) 60일 보유라 회전은 KR-1 REV 보다 훨씬 낮다(연 4회). 내 예상: EAR 가 SUE 보다 강하고,
통과 0~1개. 통과하더라도 2021 이후 약화.

실행 (ml/ 에서):
  ../ml/headline-sentiment/.venv/bin/python -m kr.pead fetch    # 적격 이벤트 본문 받아 파싱 (DART 호출, 캐시)
  ../ml/headline-sentiment/.venv/bin/python -m kr.pead run      # → kr/runs/pead.txt
"""
from __future__ import annotations

import argparse
import io
import re
import time

import numpy as np
import pandas as pd

from kr import anomalies as A
from kr import loader as L

STUDY = "kr-pead"
LIST_DIR = L.RUNS / "dart" / "list_I002"
PARSED = L.RUNS / "dart" / "prelim_parsed.parquet"
HOLD = (2, 61)
SPLIT = "2021-01-01"
MIN_PRIOR = 100
SIGNALS = ["SUE", "EAR"]
_UNITS = {"억원": 1e8, "백만원": 1e6, "천원": 1e3, "원": 1.0}


# ── 이벤트 목록 ─────────────────────────────────────────────────────────

def raw_events() -> pd.DataFrame:
    d = pd.concat([pd.read_parquet(f) for f in sorted(LIST_DIR.glob("*.parquet"))], ignore_index=True)
    nm = d["report_nm"].str.replace(r"\s+", "", regex=True)
    keep = nm.str.contains(r"영업\(잠정\)실적", regex=True) & ~nm.str.contains("정정|자회사|월별")
    d = d[keep & d["stock_code"].str.fullmatch(r"\d{6}")].copy()
    d["rcept_dt"] = pd.to_datetime(d["rcept_dt"], format="%Y%m%d")
    return d.sort_values(["stock_code", "rcept_dt", "rcept_no"]).reset_index(drop=True)


def dedupe(d: pd.DataFrame, days: int = 30) -> pd.DataFrame:
    """같은 종목 30일 안 재공시는 첫 것만 (연결·별도 중복)."""
    keep, last = [], {}
    for i, r in d.sort_values(["rcept_dt", "rcept_no"]).iterrows():
        p = last.get(r["stock_code"])
        if p is None or (r["rcept_dt"] - p).days > days:
            keep.append(i)
            last[r["stock_code"]] = r["rcept_dt"]
    return d.loc[sorted(keep)]


def fetch_list(start: str, end: str, refresh_from: str | None = None):
    """공정공시(I002) 목록을 달마다 LIST_DIR/YYYYMM.parquet 로 받는다. 있는 달은 건너뛰되 refresh_from(YYYYMM) 이후 달은 다시 받는다
    (진행 중인 달은 공시가 계속 늘어난다). 🔴 OpenDartReader 요청에는 시간 제한이 없다 → 120초 알람."""
    import signal

    from kr import dart
    LIST_DIR.mkdir(parents=True, exist_ok=True)

    def _alarm(*_):
        raise TimeoutError("dart list timeout")
    signal.signal(signal.SIGALRM, _alarm)
    r = dart.reader()
    end_ts = pd.Timestamp(end)
    for m in pd.date_range(pd.Timestamp(start).replace(day=1), end_ts, freq="MS"):
        f = LIST_DIR / f"{m:%Y%m}.parquet"
        if f.exists() and not (refresh_from and f"{m:%Y%m}" >= refresh_from):
            continue
        e = min(m + pd.offsets.MonthEnd(0), end_ts)
        for _ in range(3):
            try:
                signal.alarm(120)
                d = r.list(start=f"{m:%Y-%m-%d}", end=f"{e:%Y-%m-%d}", kind="I", kind_detail="I002")
                signal.alarm(0)
                break
            except Exception as ex:
                signal.alarm(0)
                print(f"  목록 재시도 {m:%Y-%m} {type(ex).__name__}", flush=True)
                time.sleep(5)
        else:
            print(f"  목록 실패 {m:%Y-%m}", flush=True)
            continue
        d = d.astype(str) if len(d) else pd.DataFrame(columns=["corp_code", "stock_code", "report_nm", "rcept_no", "rcept_dt"])
        d.to_parquet(f)
        print(f"  목록 {m:%Y-%m} ~{e:%m-%d} · {len(d):,}행", flush=True)


# ── 본문 파싱 ───────────────────────────────────────────────────────────

def _num(s) -> float:
    s = str(s).strip().replace(",", "")
    m = re.match(r"^\(?(-?\d+(?:\.\d+)?)\)?", s.replace(" ", ""))
    if not m or s in ("-", "nan"):
        return np.nan
    v = float(m.group(1))
    return -abs(v) if s.startswith("(") and not s.startswith("(-") else v


def parse_doc(html: str) -> dict:
    """잠정실적 본문 → {unit, op_cur, op_yoy, sales_cur, sales_yoy, period}. 못 읽으면 값 NaN, err 에 이유."""
    out = dict(unit=np.nan, op_cur=np.nan, op_yoy=np.nan, sales_cur=np.nan, sales_yoy=np.nan, period=None, err=None)
    um = re.search(r"단위\s*[:：]?\s*(억원|백만원|천원|원)", html)
    if not um:
        out["err"] = "unit"
        return out
    out["unit"] = _UNITS[um.group(1)]
    try:
        tabs = pd.read_html(io.StringIO(html))
    except ValueError:
        out["err"] = "table"
        return out
    for t in tabs:
        t = t.astype(str)
        hdr = [i for i in range(min(len(t), 8)) if t.iloc[i].str.contains("당기실적").any()
               and t.iloc[i].str.contains("전년동기실적").any()]
        if not hdr:
            continue
        h = t.iloc[hdr[0]]
        c_cur = int(np.flatnonzero(h.str.contains("당기실적").to_numpy())[0])
        c_yoy = int(np.flatnonzero(h.str.fullmatch(r"\s*전년동기실적\s*").to_numpy())[0]) \
            if h.str.fullmatch(r"\s*전년동기실적\s*").any() else int(np.flatnonzero(h.str.contains("전년동기실적").to_numpy())[0])
        if hdr[0] + 1 < len(t):
            out["period"] = t.iloc[hdr[0] + 1, c_cur]
        for key, pat in (("op", r"^\s*영업이익\s*$"), ("sales", r"^\s*매출액\s*$")):
            rows = t[t.iloc[:, 0].str.match(pat) & t.iloc[:, 1].str.contains("당해")]
            if len(rows):
                out[f"{key}_cur"] = _num(rows.iloc[0, c_cur])
                out[f"{key}_yoy"] = _num(rows.iloc[0, c_yoy])
        if np.isnan(out["op_cur"]) or np.isnan(out["op_yoy"]):
            out["err"] = "op"
        return out
    out["err"] = "header"
    return out


# ── 패널·적격 ───────────────────────────────────────────────────────────

def attach(ev: pd.DataFrame, D: dict) -> pd.DataFrame:
    """이벤트에 day 0 세션 번호·종목 열 번호·day −2 적격을 붙인다."""
    cal = D["cal"]
    col = {c: j for j, c in enumerate(D["C"].columns)}
    ev = ev.copy()
    ev["j"] = ev["stock_code"].map(col)
    ev = ev[ev["j"].notna()].copy()
    ev["j"] = ev["j"].astype(int)
    ev["t0"] = cal.searchsorted(ev["rcept_dt"].to_numpy())
    ev = ev[(ev["t0"] >= 300) & (ev["t0"] + 1 < len(cal))]
    C, Tr = D["C"].to_numpy(), D["T"].to_numpy()
    ok = np.zeros(len(ev), bool)
    for tt in np.unique(ev["t0"]):
        m = (ev["t0"] == tt).to_numpy()
        e = A.eligible_at(D, C, Tr, tt - 2)
        ok[m] = e[ev["j"].to_numpy()[m]]
    ev["eligible"] = ok
    return ev


def fetch(limit: int | None = None, D: dict | None = None):
    """적격 이벤트 본문을 받아 파싱 결과를 PARSED 에 누적 (재실행 시 이어서). D = 가격 패널(기본 KR-2 표본)."""
    from kr import dart
    D = A.build() if D is None else D
    ev = attach(dedupe(raw_events()), D)
    ev = ev[ev["eligible"]]
    if PARSED.exists():             # 예전 실행이 기록한 받기 실패(fetch:*)는 지우고 다시 받는다
        P0 = pd.read_parquet(PARSED)
        bad = P0["err"].fillna("").str.startswith("fetch:")
        if bad.any():
            P0[~bad].to_parquet(PARSED)
            print(f"  이전 받기 실패 {bad.sum():,}건 지우고 다시 받음", flush=True)
    done = set(pd.read_parquet(PARSED)["rcept_no"]) if PARSED.exists() else set()
    todo = ev[~ev["rcept_no"].isin(done)]
    if limit:
        todo = todo.head(limit)
    print(f"  적격 이벤트 {len(ev):,} · 받을 것 {len(todo):,}", flush=True)
    r = dart.reader()
    buf, t0 = [], time.time()

    def flush():
        if not buf:
            return
        new = pd.DataFrame(buf)
        old = pd.read_parquet(PARSED) if PARSED.exists() else None
        pd.concat([old, new] if old is not None else [new], ignore_index=True).to_parquet(PARSED)
        buf.clear()

    import signal

    def _alarm(*_):
        raise TimeoutError("dart document timeout")
    signal.signal(signal.SIGALRM, _alarm)
    n_to, fails, streak = 0, {}, 0
    for k, rno in enumerate(todo["rcept_no"], 1):
        try:
            signal.alarm(30)        # 🔴 OpenDartReader 요청에는 시간 제한이 없다 — 끊긴 연결에서 무한 대기한 적이 있다
            html = r.document(rno)
            signal.alarm(0)
            streak = 0
        except Exception as e:      # 받기 실패(시간 초과·연결·DART 상태 오류)는 기록하지 않음 → 다음 실행에서 다시 받는다
            signal.alarm(0)
            key = type(e).__name__ + (f":{e.args[0].get('status')}" if e.args and isinstance(e.args[0], dict) else "")
            fails[key] = fails.get(key, 0) + 1
            n_to += 1
            streak += 1
            if streak >= 5:         # 연속 실패 = 요청 제한일 가능성 → 쉬었다 간다
                print(f"  연속 실패 {streak} ({key}) → 60초 대기", flush=True)
                time.sleep(60)
            continue
        try:
            p = parse_doc(html)
        except Exception as e:      # 파싱 실패는 문서 탓 → 기록
            p = dict(err=f"parse:{type(e).__name__}")
        p["rcept_no"] = rno
        p["period"] = None if p.get("period") is None else str(p["period"])
        buf.append(p)
        time.sleep(L.SLEEP)
        if k % 200 == 0:
            flush()
            print(f"  {k}/{len(todo)} · {time.time() - t0:.0f}초", flush=True)
    flush()
    print(f"  받기 실패 {n_to}건 (기록 안 함, 재실행 시 재시도): {fails}")
    P = pd.read_parquet(PARSED)
    print(f"  파싱 결과 {len(P):,} · 실패 {P['err'].notna().sum()} ({P['err'].value_counts().to_dict()})")


# ── 신호·포트폴리오 ─────────────────────────────────────────────────────

def market_ew(R: np.ndarray, Tr: np.ndarray) -> np.ndarray:
    with np.errstate(all="ignore"):
        return np.nanmean(np.where(Tr, R, np.nan), axis=1)


def prior_breaks(day0: np.ndarray, sig: np.ndarray, dates: pd.DatetimeIndex, q: float = 0.8) -> np.ndarray:
    """이벤트마다 직전 365일(같은 날 제외) 이벤트 신호의 q 분위. 표본 MIN_PRIOR 미만이면 NaN. 🔴 미래 이벤트 안 봄."""
    d = dates[day0].to_numpy()
    order = np.argsort(d, kind="stable")
    out = np.full(len(sig), np.nan)
    ds, ss = d[order], sig[order]
    for k, i in enumerate(order):
        lo = np.searchsorted(ds, ds[k] - np.timedelta64(365, "D"), side="left")
        hi = np.searchsorted(ds, ds[k], side="left")
        w = ss[lo:hi]
        w = w[np.isfinite(w)]
        if len(w) >= MIN_PRIOR:
            out[i] = np.quantile(w, q)
    return out


def calendar_port(R: np.ndarray, picks: pd.DataFrame, n_days: int, dates, bench: np.ndarray) -> pd.DataFrame:
    """picks: j, t_in(=day+1, 그날 종가 매수), t_out(=day+61, 그날 종가 매도). 반환: 일별 gross·net·excess·n."""
    hold = [[] for _ in range(n_days)]
    for j, a, b in picks[["j", "t_in", "t_out"]].itertuples(index=False):
        for d in range(a + 1, min(b, n_days - 1) + 1):
            hold[d].append(j)
    gross = np.zeros(n_days)
    cost = np.zeros(n_days)
    n = np.zeros(n_days, int)
    prev = set()
    for d in range(n_days):
        cur = set(hold[d])
        n[d] = len(cur)
        if cur:
            r = np.nan_to_num(R[d, sorted(cur)], nan=0.0)
            gross[d] = r.mean()
        # 체결은 전날 종가: 오늘 보유 집합과 어제 보유 집합 차이 = 어제 종가 거래
        enter, leave = cur - prev, prev - cur
        if d > 0 and (enter or leave):
            w_new = 1 / len(cur) if cur else 0.0
            w_old = 1 / len(prev) if prev else 0.0
            cost[d] = (A.BPS / 1e4) * (len(enter) * w_new + len(leave) * w_old) + A.sell_tax(dates[d - 1]) * len(leave) * w_old
        prev = cur
    net = gross - cost
    ex = np.where(n > 0, net - bench, -cost)        # 보유 0인 날도 그날 청산 비용은 뺀다
    return pd.DataFrame({"gross": gross, "net": net, "ex": ex, "n": n}, index=dates)


def monthly(x: pd.Series) -> pd.Series:
    return x.groupby([x.index.year, x.index.month]).sum()


def month_ends(cal: pd.DatetimeIndex) -> np.ndarray:
    return pd.Series(np.arange(len(cal)), index=cal).groupby([cal.year, cal.month]).max().to_numpy()


def signal_events(D: dict):
    """적격·파싱 성공 이벤트에 SUE·EAR·CAR·t_in·t_out 을 붙인다. 반환 (raw, ev, 가격 매칭 수, 적격 수)."""
    cal = D["cal"]
    C, R, Tr = D["C"].to_numpy(), D["R"].to_numpy(), D["T"].to_numpy()
    nd = len(cal)
    raw = raw_events()
    ev = attach(dedupe(raw), D)
    n_all, n_el = len(ev), int(ev["eligible"].sum())
    ev = ev[ev["eligible"]]
    P = pd.read_parquet(PARSED)
    ev = ev.merge(P, on="rcept_no", how="left")
    ev = ev[ev["op_cur"].notna() & ev["op_yoy"].notna()].copy()
    mkt = market_ew(R, Tr)
    AR = R - mkt[:, None]
    j, t0 = ev["j"].to_numpy(), ev["t0"].to_numpy()
    cap = C[t0 - 2, j] * D["shares"][j]
    ev["SUE"] = (ev["op_cur"] - ev["op_yoy"]) * ev["unit"] / cap
    ev["EAR"] = np.nan_to_num(AR[t0, j]) + np.nan_to_num(AR[t0 + 1, j])
    ok = t0 + HOLD[1] < nd
    car = np.full(len(ev), np.nan)
    for k in np.flatnonzero(ok):
        car[k] = np.nansum(AR[t0[k] + HOLD[0]:t0[k] + HOLD[1] + 1, j[k]])
    ev["CAR"] = car
    ev["t_in"], ev["t_out"] = t0 + 1, np.minimum(t0 + HOLD[1], nd - 1)
    return raw, ev, n_all, n_el


def eligible_ew(D: dict) -> np.ndarray:
    """기준: 직전 월말 적격 종목 동일가중 일간 수익(비용 없음)."""
    cal = D["cal"]
    C, R, Tr = D["C"].to_numpy(), D["R"].to_numpy(), D["T"].to_numpy()
    nd = len(cal)
    bench = np.zeros(nd)
    me = month_ends(cal)
    ends = list(me) + ([nd - 1] if me[-1] != nd - 1 else [])
    for a, b in zip(ends[:-1], ends[1:]):
        if a < 300:
            continue
        e = A.eligible_at(D, C, Tr, a)
        with np.errstate(all="ignore"):
            bench[a + 1:b + 1] = np.nanmean(np.nan_to_num(R[a + 1:b + 1][:, e]), axis=1)
    return bench


def delist_returns(D: dict) -> np.ndarray:
    """상폐 민감도: 비합병 폐지 종목은 마지막 가격 다음 날 −100%."""
    R_dl = D["R"].to_numpy().copy()
    nd = len(D["cal"])
    evl = D["ev"]
    bad = evl["delist_date"].notna() & ~evl["delist_reason"].fillna("").str.contains("|".join(A._MERGER))
    for jj in np.flatnonzero(bad.to_numpy()):
        if D["la"][jj] + 1 < nd:
            R_dl[D["la"][jj] + 1, jj] = -1.0
    return R_dl


def run() -> str:
    from research import registry
    lines = []

    def say(s=""):
        print(s, flush=True)
        lines.append(s)

    D = A.build()
    cal = D["cal"]
    R = D["R"].to_numpy()
    nd = len(cal)
    raw, ev, n_all, n_el = signal_events(D)
    bench = eligible_ew(D)
    R_dl = delist_returns(D)

    say(f"KR-2 한국 중소형주 잠정실적 PEAD — {pd.Timestamp.now():%Y-%m-%d %H:%M}")
    say(f"공시(정정·자회사·월별 제외) {len(raw):,} → 중복 제거·가격 매칭 {n_all:,} → 적격 {n_el:,} → 파싱 성공 {len(ev):,} "
        f"(실패 {n_el - len(ev)})")
    first = cal[ev["t0"].to_numpy()]
    rows = []
    for s in SIGNALS + ["PLANT"]:
        sig = ev["CAR"].to_numpy() if s == "PLANT" else ev[s].to_numpy()
        br = prior_breaks(ev["t0"].to_numpy(), sig, cal)
        pick = ev[np.isfinite(br) & (sig >= br)]
        traded = ev[np.isfinite(br)]
        port = calendar_port(R, pick, nd, cal, bench)
        port_dl = calendar_port(R_dl, pick, nd, cal, bench)
        live = port.index >= cal[traded["t_in"].min()] if len(traded) else np.zeros(nd, bool)
        m = monthly(port["ex"][live])
        mdl = monthly(port_dl["ex"][live])
        t_, p_ = A.nw_t(m.to_numpy())
        idx_dates = pd.to_datetime([f"{y}-{mo:02d}-01" for y, mo in m.index])
        h1 = m[idx_dates < SPLIT].mean()
        h2 = m[idx_dates >= SPLIT].mean()
        # 이벤트 시간 서술: 분위별 CAR (경계는 과거 이벤트, 5분위)
        qs = np.column_stack([prior_breaks(ev["t0"].to_numpy(), sig, cal, q) for q in (0.2, 0.4, 0.6, 0.8)])
        okq = np.isfinite(qs).all(axis=1) & np.isfinite(ev["CAR"].to_numpy())
        qn = np.where(okq, (sig[:, None] >= qs).sum(axis=1) + 1, 0)
        evq = pd.DataFrame({"q": qn, "car": ev["CAR"].to_numpy(), "ym": first.to_period("M")})[okq]
        byq = evq.groupby("q")["car"].mean()
        spread = evq[evq.q == 5].groupby("ym")["car"].mean() - evq[evq.q == 1].groupby("ym")["car"].mean()
        spread = spread.dropna()
        rows.append(dict(signal=s, ex=m.mean(), t=t_, p=p_, h1=h1, h2=h2, ex_dl=mdl.mean(), n_pick=len(pick),
                         n_med=float(np.median(port["n"][live])), gross_ex=monthly((port["gross"] - bench)[live]).mean(),
                         q1=byq.get(1, np.nan), q5=byq.get(5, np.nan), spread=spread.mean(),
                         spread_t=A.nw_t(spread.to_numpy())[0], months=len(m)))
    T = pd.DataFrame(rows)
    fam = T["signal"].isin(SIGNALS)
    T.loc[fam, "holm"] = registry.holm(T.loc[fam, "p"].to_numpy())
    T["pass"] = fam & (T["holm"] < 0.05) & (T["h1"] > 0) & (T["h2"] > 0) & (T["ex_dl"] > 0)
    say(f"진입 {cal[ev['t_in'].min()]:%Y-%m} ~ · 보유 day +2…+61 · 경계 = 직전 365일 이벤트 · 월 수 {int(T['months'].max())}")
    say()
    say(f"{'신호':<6} {'월 순초과':>9} {'NW t':>6} {'p':>7} {'Holm':>7} {'전반':>7} {'후반':>7} {'상폐-100%':>9} {'총초과':>7} "
        f"{'매수 수':>6} {'보유 중앙':>7} │ {'CAR Q1':>7} {'CAR Q5':>7} {'Q5−Q1':>7} {'t':>5}  판정")
    for _, r in T.iterrows():
        verdict = ("통과" if r["pass"] else "탈락") if r.signal in SIGNALS else "점검"
        say(f"{r.signal:<6} {r.ex:+9.2%} {r.t:+6.2f} {r.p:7.3f} {r.get('holm', np.nan):7.3f} {r.h1:+7.2%} {r.h2:+7.2%} "
            f"{r.ex_dl:+9.2%} {r.gross_ex:+7.2%} {r.n_pick:6d} {r.n_med:7.0f} │ {r.q1:+7.2%} {r.q5:+7.2%} {r.spread:+7.2%} "
            f"{r.spread_t:+5.1f}  {verdict}")
        if r.signal in SIGNALS:
            registry.log(STUDY, r.signal, dict(hold=HOLD, q=0.8, prior_days=365, min_prior=MIN_PRIOR, bps=A.BPS,
                                               tax="schedule", band=A.BAND),
                         dict(ex_net_m=r.ex, t=r.t, p=r.p, holm=r.holm, h1=r.h1, h2=r.h2, ex_dl=r.ex_dl,
                              gross_ex=r.gross_ex, n_pick=r.n_pick, car_spread=r.spread, passed=bool(r["pass"])))
    say()
    say("월 순초과 = 매수 포트폴리오(상위 5분위 이벤트, day+2…+61, 매일 동일가중) 순수익 − 적격 EW, 월 합의 평균.")
    say("CAR = day+2…+61 시장EW 대비 누적 초과(이벤트 시간, 비용 전). Q5−Q1 t = 진입월 평균의 NW t. PLANT = CAR 자체를 신호로(점검용).")
    say("판정 = Holm p<0.05 ∧ 두 구간(2015-09~2020 / 2021~) 양수 ∧ 상폐 −100% 에서도 양수.")
    say(f"장부 시도 수 N = {registry.n_trials(STUDY)} (study={STUDY})")
    txt = "\n".join(lines)
    (L.RUNS / "pead.txt").write_text(txt + "\n")
    T.to_csv(L.RUNS / "pead.csv", index=False)
    ev.to_parquet(L.RUNS / "pead_events.parquet")
    return txt


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["fetch", "run"])
    ap.add_argument("--limit", type=int)
    a = ap.parse_args(argv)
    fetch(a.limit) if a.cmd == "fetch" else run()


if __name__ == "__main__":
    main()
