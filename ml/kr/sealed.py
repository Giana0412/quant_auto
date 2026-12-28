#!/usr/bin/env python3
"""KR-5 — 봉인 구간(2004–2014)에서 KR-2 EAR 롱온리가 비용 뒤 적격 EW 를 넘는가 (설계 고정 2026-12-28, 결과 보기 전).

── 왜 ──────────────────────────────────────────────────────────────────────
KR-2 의 EAR 통과(월 +0.72%, NW t 2.65, Holm p 0.016)는 2015–2026 한 표본이고, 2015–20 +0.21% / 2021–26 +1.17% 로 후반에 몰려 있다.
KR-3 은 그중 약 절반이 '잠정실적 낸 회사를 공시 뒤 들고 있기' 자체임을 보였다. 같은 표본에서는 다시 시험할 수 없다.
KR-4 전진 추적은 2029-04 에야 판정하고 기대 t ≈ 0.9 로 검정력이 낮다.
2004–2014 의 **잠정실적 이벤트**는 이 저장소의 어떤 연구도 본 적이 없다. (KR-ML 이 같은 기간 가격 피처·HIGH52 를 봤지만
EAR·공시 이벤트는 쓰지 않았다 — 가설이 다르다. 같은 기간 시장 상황은 이미 본 셈이라 '완전한 봉인' 은 아니다.)
여기서 같은 규칙이 통과하면 "2021 이후 한 구간의 운" 이라는 설명이 약해지고, 통과하지 못하면 KR-2 결과가 시기 특수적이라는 쪽이 강해진다.

── 자료·이벤트·유니버스 ────────────────────────────────────────────────────
이벤트  DART 공정공시(kind I, detail I002) "영업(잠정)실적", 접수일 2003-01-01 ~ 2014-12-31. 정정·자회사·월별 제외, 같은 종목 30일 중복 제거 —
        kr.pead 의 필터·dedupe 그대로. 목록은 kr/runs/dart/list_I002_sealed/ (KR-2·4 의 list_I002 와 섞지 않는다).
        🔴 KR-2 와 다른 점: 본문 파싱 성공 조건을 빼다(EAR 은 접수일·가격만 필요, 사용자 결정 2026-12-22 "EAR 1개").
가격    KRX 날짜별 전 종목 ohlcv (kr/krx_daily.py, 2002-01 ~ 2015-03, 폐지 종목 포함, KR-ML 과 같은 캐시).
        수익 = KRX 등락률(분할·병합·증자 조정, 현금배당 제외 = 가격 수익). 기준 EW 도 같은 정의라 초과엔 배당 차이만 남는다.
        코드 재사용은 20세션 넘는 공백으로 생애를 끊는다(kr_ml.split_reuse). 이벤트는 day −2 가 생애 안인 열에 붙인다.
시총    KRX 일별 시가총액(정확) — 사용자 결정 "KRX 정확 시총". KR-1·2 의 근사와 달라 적격 정의가 조금 다르다.
적격    day −2 기준 KR-1 규칙(kr_ml.eligible_at): 시총 101~1000위(보통주·스팩 제외 종목 사이) ∧ 252세션 이력 ∧ 거래됨 ∧
        직전 60세션 거래 80% ∧ 종가 ≥ 1,000원. 보통주·스팩 판정은 day −2 이하 가장 가까운 월말의 KRX 종목 목록(kr_ml.members).
안다    접수일 d → day 0 = d 이상 첫 거래일. 신호는 day +1 종가에 안다, 보유 day +2 … +61 (60세션) — KR-2 그대로.
범위    진입(day +1) 2004-01-01 ~ 2014-12-31. 2003 진입 이벤트는 경계 분포용으로만 쓴다. 2015 이후 진입은 KR-2 표본과 겹쳐 넣지 않는다.
        (마지막 진입 2014-12-30 의 day +61 이 자료 끝 2015-03-31 — 넘으면 assert 로 멈춘다.)
        KR-2 와 작은 차이(경계용 2003 이벤트에만 영향): 이벤트에 t0 ≥ 300 대신 day −2 ≥ 60 + 252세션 이력만 요구,
        2003-01 의 30일 중복 제거는 2002-12 공시를 못 본다.
🔴 제목 필터의 빈틈(결과 전에 확인, 2026-12-28): 2003–04 목록에 제목이 "공정공시" 뿐인 공시가 월 400~600건 있고, 표본 6건 중
        3건이 실적(추정·분기 실적) 공시였다. 제목 필터(KR-2 와 같음)는 이것을 놓친다 → 초기 연도 이벤트가 적게 잡힌다(시기 의존 누락).
        연도별 '공정공시' 뿐인 제목: 2003 6,017 · 2004 1,336 · 2005 이후 0 (같은 해 잠정실적 제목 1,127 · 2,175 · 이후 연 1,800~2,200).
        → 영향은 2003(경계용)과 2004 초에 한정. **이벤트 범위 = 제목 필터만**(KR-2 규칙 그대로 재현, 사용자 결정 2026-12-28) — 한계로 적는다.

── 신호 (고정, 1개) ────────────────────────────────────────────────────────
EAR = Σ_{day 0..+1} (r_i − r_시장EW),  r_시장EW = 그날 거래된 전 종목 동일가중 (kr.pead 와 같은 식).

── 포트폴리오 (KR-2 그대로) ────────────────────────────────────────────────
롱온리. 경계 = 직전 365일(같은 날 제외) 적격 이벤트 EAR 의 80분위 (직전 100개 미만이면 거래 안 함, kr.pead.prior_breaks).
EAR ≥ 경계 이벤트를 day +1 종가 매수, day +61 종가 매도. 보유 이름 매일 동일가중(kr.pead.calendar_port).
기준 = 직전 월말 적격 전체 EW(비용 안 뺌). 비용 = 진입·청산 각 10bp + 청산분 거래세 0.30%(2004–2014, anomalies.sell_tax).
민감도: 폐지 사유 자료가 없으므로 **자료 끝 전에 생애가 끝난 모든 종목**을 다음 날 −100% (합병도 포함 — KR-2 보다 보수적).
        기준 EW 는 민감도에서도 바꾸지 않는다(KR-2 와 같음 — 전략에 불리한 쪽).

── 판정 (사전 규칙, 한 번) ─────────────────────────────────────────────────
1차   월별 Σ(일간 순초과수익) 평균, Newey–West t. 월 범위 = 첫 거래 진입일 ~ 마지막 청산일.
통과  평균 > 0 ∧ NW t ≥ 1.65 (한쪽 5% — 방향은 KR-2 가 정했다, 사용자 결정)
      ∧ 두 하위 구간(달력 월 2004-01~2008-12 / 2009-01~끝) 평균 모두 양수 ∧ 상폐 −100% 에서도 평균 양수.
자료 부족  매수 이벤트 < 300 이거나 보유 0 인 달이 절반 넘으면 판정하지 않고 '자료 부족' 으로 적는다(사용자 결정).
자료 부족에는 판정 지표 중 NaN 이 있는 경우(예: 한 하위 구간에 달이 없음)도 넣는다.
서술  이벤트 시간 CAR(+2,+61) 분위별·Q5−Q1(진입월 평균의 NW t), 연도별 이벤트·적격·매수 수. 판정에 안 쓴다.

── 점검 ────────────────────────────────────────────────────────────────────
심은 신호  CAR(+2,+61) 자체 → 크게 이겨야 정상(KR-2 월 +9.4%, t 26.7).
          진입 전 신호 CAR(−61,−2) 로 같은 포트폴리오 → **총초과**가 0 근처여야 한다(순초과는 비용만큼 음수, 서술).
미래 차단  경계는 과거 이벤트만 — test_sealed 가 확인. 자료 점검(check)은 연도별 상장·폐지·이벤트 수와 PLANT 만 출력한다.

── 장부 ────────────────────────────────────────────────────────────────────
research.registry, study = "kr-sealed", 1줄(EAR). PLANT 는 장부에 안 적는다.

── 사전 기대 ────────────────────────────────────────────────────────────────
통과 25~30%. (1) KR-2 의 2015–20 구간이 +0.21% 로 0 에 가까웠고 효과가 2021 이후 개인 매매 증가기에 몰려 있다 — 2004–14 가 그 앞 시기를
닮았다면 작게 나온다. (2) 반대로 2000년대 한국 중소형은 커버리지가 더 얇아 drift 가 컸을 수 있다. (3) 거래세 0.30% 가 무겁다.
예상 월 순초과 +0.2~+0.4%. 통과하지 못해도 KR-4 판정 규칙은 바꾸지 않는다.

── 실행 (ml/ 에서) ─────────────────────────────────────────────────────────
  ../ml/headline-sentiment/.venv/bin/python -m kr.sealed fetch   # DART 목록 2003–2014 + 추가 월말 종목 목록 (캐시)
  ../ml/headline-sentiment/.venv/bin/python -m kr.sealed check   # 자료 점검 + 심은 신호만 (EAR 결과 안 냄)
  ../ml/headline-sentiment/.venv/bin/python -m kr.sealed run     # 판정 한 번 → kr/runs/sealed.txt (있으면 거부)
"""
from __future__ import annotations

import argparse
import json
import signal
import time

import numpy as np
import pandas as pd

from kr import anomalies as A
from kr import kr_ml as M
from kr import loader as L
from kr import pead as P

STUDY = "kr-sealed"
LIST_DIR = L.RUNS / "dart" / "list_I002_sealed"
LIST_START, LIST_END = "2003-01-01", "2014-12-31"
ENTRY = ("2004-01-01", "2014-12-31")
SPLIT = "2009-01-01"
HOLD = P.HOLD                      # (2, 61)
T_MIN = 1.65
MIN_PICKS = 300
MAX_EMPTY = 0.5
OUT_TXT = L.RUNS / "sealed.txt"
OUT_JSON = L.RUNS / "sealed.json"


# ── 자료 받기 ──────────────────────────────────────────────────────────

def fetch_list(start: str = LIST_START, end: str = LIST_END):
    """공정공시(I002) 목록을 달마다 LIST_DIR/YYYYMM.parquet 로 (kr.pead.fetch_list 와 같은 방식, 다른 폴더)."""
    from kr import dart
    LIST_DIR.mkdir(parents=True, exist_ok=True)

    def _alarm(*_):
        raise TimeoutError("dart list timeout")
    signal.signal(signal.SIGALRM, _alarm)
    r = dart.reader()
    for m in pd.date_range(pd.Timestamp(start), pd.Timestamp(end), freq="MS"):
        f = LIST_DIR / f"{m:%Y%m}.parquet"
        if f.exists():
            continue
        e = m + pd.offsets.MonthEnd(0)
        for _ in range(3):
            try:
                signal.alarm(180)
                d = r.list(start=f"{m:%Y-%m-%d}", end=f"{e:%Y-%m-%d}", kind="I", kind_detail="I002")
                signal.alarm(0)
                break
            except Exception as ex:
                signal.alarm(0)
                print(f"  목록 재시도 {m:%Y-%m} {type(ex).__name__}", flush=True)
                time.sleep(10)
        else:
            raise RuntimeError(f"목록 실패 {m:%Y-%m} — 다시 fetch")
        d = d.astype(str) if len(d) else pd.DataFrame(columns=["corp_code", "stock_code", "report_nm", "rcept_no", "rcept_dt"])
        d.to_parquet(f)
        print(f"  목록 {m:%Y-%m} · {len(d):,}행", flush=True)


def raw_events(list_dir=None) -> pd.DataFrame:
    """kr.pead.raw_events 와 같은 필터 — 다른 폴더."""
    files = sorted((list_dir or LIST_DIR).glob("*.parquet"))
    want = pd.date_range(LIST_START, LIST_END, freq="MS")
    if list_dir is None and {f.stem for f in files} != {f"{m:%Y%m}" for m in want}:
        raise RuntimeError(f"DART 목록 달이 모자라다: {len(files)}/{len(want)} — fetch")
    d = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    nm = d["report_nm"].str.replace(r"\s+", "", regex=True)
    keep = nm.str.contains(r"영업\(잠정\)실적", regex=True) & ~nm.str.contains("정정|자회사|월별")
    d = d[keep & d["stock_code"].str.fullmatch(r"\d{6}")].copy()
    d["rcept_dt"] = pd.to_datetime(d["rcept_dt"], format="%Y%m%d")
    return d.sort_values(["stock_code", "rcept_dt", "rcept_no"]).reset_index(drop=True)


MIN_ME = 200          # 종목 목록을 받는 첫 월말 세션(≈2002-10) — 그 전은 252세션 이력 조건으로 어차피 부적격


def month_end_idx(cal: pd.DatetimeIndex) -> np.ndarray:
    me = P.month_ends(cal)
    return me[me >= MIN_ME]


# ── 이벤트 → 신호 ──────────────────────────────────────────────────────

def attach(ev: pd.DataFrame, D: dict, member_fn) -> pd.DataFrame:
    """이벤트에 day0(t0)·열(j)·적격을 붙인다. member_fn(month_end_dates) → {날짜: bool 배열}."""
    cal = D["cal"]
    nd = len(cal)
    base = np.array([t.split("#")[0] for t in D["tick"]])
    cols = {}
    for j, c in enumerate(base):
        cols.setdefault(c, []).append(j)
    me = month_end_idx(cal)
    mem = member_fn(cal[me])
    t0 = np.searchsorted(cal.to_numpy(), ev["rcept_dt"].to_numpy(), side="left")
    J, OK, EL = np.full(len(ev), -1), np.zeros(len(ev), bool), np.zeros(len(ev), bool)
    for k, (code, t) in enumerate(zip(ev["stock_code"].to_numpy(), t0)):
        if t < 2 or t + 1 >= nd:
            continue
        cand = [j for j in cols.get(code, []) if D["fi"][j] <= t - 2 <= D["la"][j]]
        if not cand:
            continue
        j = cand[0]
        J[k], OK[k] = j, True
        prev = me[me <= t - 2]
        if len(prev) == 0 or t - 2 < 60:
            continue
        EL[k] = bool(M.eligible_at(D, t - 2, mem[cal[prev[-1]]])[j])
    out = ev.assign(t0=t0, j=J, matched=OK, eligible=EL)
    return out[out["matched"]].reset_index(drop=True)


def signals(ev: pd.DataFrame, D: dict) -> pd.DataFrame:
    """적격 이벤트에 EAR·CAR(+2,+61)·PRE(−61,−2)·t_in·t_out 을 붙인다."""
    R, Tr = D["R"], D["T"]
    nd = R.shape[0]
    mkt = P.market_ew(R, Tr)
    AR = R - mkt[:, None]
    ev = ev[ev["eligible"]].copy()
    j, t0 = ev["j"].to_numpy(), ev["t0"].to_numpy()
    ev["EAR"] = np.nan_to_num(AR[t0, j]) + np.nan_to_num(AR[t0 + 1, j])
    car, pre = np.full(len(ev), np.nan), np.full(len(ev), np.nan)
    for k in range(len(ev)):
        if t0[k] + HOLD[1] < nd:
            car[k] = np.nansum(AR[t0[k] + HOLD[0]:t0[k] + HOLD[1] + 1, j[k]])
        if t0[k] - 61 >= 0:
            pre[k] = np.nansum(AR[t0[k] - 61:t0[k] - 1, j[k]])
    ev["CAR"], ev["PRE"] = car, pre
    ev["t_in"], ev["t_out"] = t0 + 1, np.minimum(t0 + HOLD[1], nd - 1)
    return ev.reset_index(drop=True)


def eligible_ew(D: dict, member_fn) -> np.ndarray:
    """기준: 직전 월말 적격 종목 동일가중 일간 수익(비용 없음)."""
    cal = D["cal"]
    R = D["R"]
    nd = len(cal)
    bench = np.zeros(nd)
    me = month_end_idx(cal)
    use = me[me >= 300]
    mem = member_fn(cal[use])
    ends = list(use) + ([nd - 1] if use[-1] != nd - 1 else [])
    for a, b in zip(ends[:-1], ends[1:]):
        e = M.eligible_at(D, a, mem[cal[a]])
        with np.errstate(all="ignore"):
            bench[a + 1:b + 1] = np.nanmean(np.nan_to_num(R[a + 1:b + 1][:, e]), axis=1) if e.any() else 0.0
    return bench


def delist_returns(D: dict) -> np.ndarray:
    """민감도: 자료 끝 전에 생애가 끝난 모든 종목은 다음 날 −100% (사유 자료 없음 → 합병 포함, 보수적)."""
    R_dl = np.array(D["R"], copy=True)
    nd = R_dl.shape[0]
    for jj, la in enumerate(D["la"]):
        if la + 1 < nd:
            R_dl[la + 1, jj] = -1.0
    return R_dl


def evaluate_signal(ev: pd.DataFrame, sig: np.ndarray, D: dict, bench: np.ndarray, R_dl: np.ndarray) -> dict:
    """한 신호의 포트폴리오 결과. ev 는 2003 이벤트 포함(경계용), 매수는 진입 범위 안만."""
    cal = D["cal"]
    R = D["R"]
    nd = len(cal)
    br = P.prior_breaks(ev["t0"].to_numpy(), sig, cal)
    t_in_d = cal[ev["t_in"].to_numpy()]
    inwin = (t_in_d >= pd.Timestamp(ENTRY[0])) & (t_in_d <= pd.Timestamp(ENTRY[1]))
    traded = np.isfinite(br) & inwin
    pick = ev[traded & (sig >= br)]
    assert (pick["t0"] + HOLD[1] < nd).all(), "청산일이 자료 끝을 넘는다 — 청산 비용이 빠진다"
    port = P.calendar_port(R, pick, nd, cal, bench)
    port_dl = P.calendar_port(R_dl, pick, nd, cal, bench)
    if len(pick) == 0:
        return dict(n_pick=0, months=0, empty_share=1.0, ex=np.nan, t=np.nan, p=np.nan, h1=np.nan, h2=np.nan,
                    ex_dl=np.nan, gross_ex=np.nan, n_med=0.0)
    lo = cal[ev.loc[traded, "t_in"].min()]
    hi = cal[pick["t_out"].max()]
    live = (port.index >= lo) & (port.index <= hi)
    m = P.monthly(port["ex"][live])
    mdl = P.monthly(port_dl["ex"][live])
    held = P.monthly(pd.Series((port["n"] > 0).astype(float), index=cal)[live])
    idx = pd.to_datetime([f"{y}-{mo:02d}-01" for y, mo in m.index])
    t_, p_ = M.nw_t(m.to_numpy())
    return dict(n_pick=len(pick), pick_by_year={int(k): int(v) for k, v in pd.Series(cal[pick["t_in"].to_numpy()].year).value_counts().sort_index().items()},
                months=len(m), empty_share=float((held.to_numpy() == 0).mean()),
                ex=float(m.mean()), t=float(t_), p=float(p_), h1=float(m[idx < SPLIT].mean()),
                h2=float(m[idx >= SPLIT].mean()), ex_dl=float(mdl.mean()),
                gross_ex=float(P.monthly((port["gross"] - bench)[live]).mean()),
                n_med=float(np.median(port["n"][live])))


def verdict(r: dict) -> str:
    if r["n_pick"] < MIN_PICKS or r["empty_share"] > MAX_EMPTY or not all(np.isfinite([r["ex"], r["t"], r["h1"], r["h2"], r["ex_dl"]])):
        return "자료 부족"
    ok = r["ex"] > 0 and r["t"] >= T_MIN and r["h1"] > 0 and r["h2"] > 0 and r["ex_dl"] > 0
    return "통과" if ok else "탈락"


# ── 명령 ────────────────────────────────────────────────────────────────

def _members_cached(D: dict) -> None:
    """check·run 이 KRX 를 부르지 않게: 필요한 월말 종목 목록 캐시가 다 있어야 한다."""
    from kr.krx_daily import ROOT
    miss = [f"{d:%Y%m%d}" for d in D["cal"][month_end_idx(D["cal"])] if not (ROOT / "members" / f"{d:%Y%m%d}.json").exists()]
    if miss:
        raise RuntimeError(f"월말 종목 목록 {len(miss)}개 없음({miss[:3]}…) — fetch 먼저")


def _load():
    D = M.load_daily()
    _members_cached(D)
    raw = raw_events()
    ev0 = P.dedupe(raw)
    ev = attach(ev0, D, lambda d: M.members(d, D["tick"]))
    return D, raw, ev0, ev


def check() -> str:
    """자료 점검 + 심은 신호만. EAR 결과는 내지 않는다."""
    D, raw, ev0, ev = _load()
    cal = D["cal"]
    out = []
    say = (lambda s="": (print(s, flush=True), out.append(s)))
    say(f"KR-5 자료 점검 — 달력 {cal[0]:%Y-%m-%d} ~ {cal[-1]:%Y-%m-%d} · 종목열 {len(D['tick']):,} (코드 재사용 {D['n_reuse']})")
    say(f"공시(정정·자회사·월별 제외) {len(raw):,} → 30일 중복 제거 {len(ev0):,} → 가격 매칭 {len(ev):,} → 적격 {int(ev['eligible'].sum()):,}")
    yr = cal[ev["t0"].to_numpy()].year
    fi_y, la_y = cal[D["fi"]].year, cal[D["la"]].year
    tab = pd.DataFrame({"이벤트": ev.groupby(yr).size(), "적격": ev[ev["eligible"]].groupby(yr[ev["eligible"].to_numpy()]).size(),
                        "신규열": pd.Series(fi_y).value_counts(), "끝난열": pd.Series(la_y).value_counts()}).fillna(0).astype(int)
    say(tab.to_string())
    se = signals(ev, D)
    bench = eligible_ew(D, lambda d: M.members(d, D["tick"]))
    R_dl = delist_returns(D)
    for name, col in (("PLANT CAR(+2,+61)", "CAR"), ("PRE CAR(−61,−2)", "PRE")):
        s = se[col].to_numpy()
        r = evaluate_signal(se, np.where(np.isfinite(s), s, -np.inf), D, bench, R_dl)
        say(f"{name}: 월 순초과 {r['ex']:+.2%} (t {r['t']:+.1f}) · 총초과 {r['gross_ex']:+.2%} · 매수 {r['n_pick']:,} · 월 {r['months']}  — "
            + ("크게 양수여야 정상" if col == "CAR" else "총초과가 0 근처여야 정상(순초과는 비용만큼 음수)"))
    say("EAR 결과는 run 에서 한 번만 낸다.")
    return "\n".join(out)


def run() -> str:
    from research import registry
    if OUT_JSON.exists():
        raise SystemExit(f"{OUT_JSON} 가 이미 있다 — 판정 실행은 한 번이다")
    D, raw, ev0, ev = _load()
    OUT_JSON.write_text(json.dumps({"status": "running", "started": f"{pd.Timestamp.now()}"}))   # 결과 출력 전에 1회 표시
    cal = D["cal"]
    se = signals(ev, D)
    mf = (lambda d: M.members(d, D["tick"]))
    bench = eligible_ew(D, mf)
    R_dl = delist_returns(D)
    rows = {}
    for name in ("EAR", "PLANT"):
        s = se["EAR" if name == "EAR" else "CAR"].to_numpy()
        rows[name] = evaluate_signal(se, np.where(np.isfinite(s), s, -np.inf), D, bench, R_dl)
    r = rows["EAR"]
    v = verdict(r)
    # 서술: 이벤트 시간 CAR 분위(경계는 과거 이벤트)
    sig = se["EAR"].to_numpy()
    qs = np.column_stack([P.prior_breaks(se["t0"].to_numpy(), sig, cal, q) for q in (0.2, 0.4, 0.6, 0.8)])
    t_in_d = cal[se["t_in"].to_numpy()]
    okq = np.isfinite(qs).all(axis=1) & np.isfinite(se["CAR"].to_numpy()) & (t_in_d >= pd.Timestamp(ENTRY[0])) \
        & (t_in_d <= pd.Timestamp(ENTRY[1]))
    qn = np.where(okq, (sig[:, None] >= qs).sum(axis=1) + 1, 0)
    byq = pd.Series(se["CAR"].to_numpy()[okq]).groupby(qn[okq]).mean()
    out = []
    say = (lambda s="": (print(s, flush=True), out.append(s)))
    say(f"KR-5 봉인 구간 EAR — {pd.Timestamp.now():%Y-%m-%d %H:%M}")
    say(f"공시 {len(raw):,} → 중복 제거 {len(ev0):,} → 가격 매칭 {len(ev):,} → 적격 {len(se):,} · 매수 {r['n_pick']:,} · 월 {r['months']} · "
        f"보유 0 인 달 {r['empty_share']:.0%} · 보유 중앙 {r['n_med']:.0f}종목")
    say(f"PLANT(CAR 자체): 월 순초과 {rows['PLANT']['ex']:+.2%} (t {rows['PLANT']['t']:+.1f}) — 크게 양수여야 정상")
    say()
    say(f"{'신호':<5} {'월 순초과':>9} {'NW t':>6} {'2004–08':>8} {'2009–':>8} {'상폐-100%':>9} {'총초과':>7}  판정")
    say(f"{'EAR':<5} {r['ex']:+9.2%} {r['t']:+6.2f} {r['h1']:+8.2%} {r['h2']:+8.2%} {r['ex_dl']:+9.2%} {r['gross_ex']:+7.2%}  {v}")
    say("CAR(+2,+61) 분위별(이벤트 시간, 비용 전): " + " · ".join(f"Q{int(k)} {x:+.2%}" for k, x in byq.items()))
    ym = t_in_d[okq].to_period("M")
    carq = pd.DataFrame({"q": qn[okq], "car": se["CAR"].to_numpy()[okq], "ym": ym})
    spread = (carq[carq.q == 5].groupby("ym")["car"].mean() - carq[carq.q == 1].groupby("ym")["car"].mean()).dropna()
    sp_t = M.nw_t(spread.to_numpy())[0] if len(spread) > 2 else np.nan
    say(f"Q5−Q1 {spread.mean():+.2%} (진입월 평균, NW t {sp_t:+.1f}) — 서술용")
    yr_ev = pd.Series(cal[ev["t0"].to_numpy()].year).value_counts().sort_index()
    yr_el = pd.Series(cal[se["t0"].to_numpy()].year).value_counts().sort_index()
    yt = pd.DataFrame({"이벤트": yr_ev, "적격": yr_el, "매수": pd.Series(r["pick_by_year"])}).fillna(0).astype(int)
    say(yt.to_string())
    say(f"판정 = 평균>0 ∧ NW t ≥ {T_MIN} ∧ 두 구간 양수 ∧ 상폐 −100% 양수. 자료 부족 = 매수 < {MIN_PICKS} 또는 보유 0 달 > {MAX_EMPTY:.0%}.")
    params = dict(hold=HOLD, q=0.8, prior_days=365, min_prior=P.MIN_PRIOR, bps=A.BPS, tax="schedule", band=M.BAND,
                  entry=ENTRY, split=SPLIT, t_min=T_MIN, min_picks=MIN_PICKS, cap="krx_exact", parse_required=False)
    registry.log(STUDY, "EAR", params, {**{k: x for k, x in r.items() if k != "pick_by_year"}, "verdict": v})
    say(f"장부 study={STUDY} N = {registry.n_trials(STUDY)}")
    txt = "\n".join(out)
    OUT_TXT.write_text(txt + "\n")
    OUT_JSON.write_text(json.dumps(dict(rows=rows, verdict=v, car_by_q={int(k): float(x) for k, x in byq.items()},
                                        spread=float(spread.mean()), spread_t=float(sp_t)),
                                   ensure_ascii=False, indent=1, default=float))
    se.to_parquet(L.RUNS / "sealed_events.parquet")
    return txt


def fetch():
    fetch_list()
    D = M.load_daily()
    cal = D["cal"]
    me = month_end_idx(cal)
    M.members(cal[me], D["tick"])     # 월말 종목 목록 (캐시 없는 날만 KRX)
    print("fetch 끝", flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["fetch", "check", "run"])
    a = ap.parse_args(argv)
    {"fetch": fetch, "check": check, "run": run}[a.cmd]()


if __name__ == "__main__":
    main()
