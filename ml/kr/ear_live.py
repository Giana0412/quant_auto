#!/usr/bin/env python3
"""KR-4 — KR-2 EAR 신호 전진 추적(페이퍼, 실제 돈 없음) (설계 고정 2026-12-03, 전진 표본은 아직 없음).

── 왜 ──────────────────────────────────────────────────────────────────────
KR-2 의 EAR 통과는 2015–2026 표본 한 번이다(후반 편중, 이벤트 시간 스프레드 약함). 결과를 본 뒤라 같은 표본에서 다시 시험할 수 없다.
독립 증거는 **설계 뒤에 생기는 공시**뿐이다.

── 규칙 (KR-2 와 같다, 코드도 같은 함수) ──────────────────────────────────
이벤트·적격·EAR·경계(직전 365일 이벤트 80분위)·매수(day +1 종가)·매도(day +61 종가)·비용(10bp + 거래세)·기준(적격 EW) 전부
kr.pead 함수 그대로. 바뀌는 것은 자료 기간뿐: 가격 패널 LIVE_START(2024-01-02)~오늘, 공시 목록 2026-12 이후 달을 덧붙인다.
전진 표본 = 접수일 FWD_START(2026-12-04, 설계 커밋 다음 날) ~ FWD_END(2028-12-31) 의 매수 이벤트.

── 기록 (사후 수정 방지) ───────────────────────────────────────────────────
update 가 새 매수 이벤트를 kr/ear_live_picks.csv (커밋 대상) 에 recorded_at 과 함께 **덧붙이기만** 한다. 이미 적힌 줄은 고치지 않는다.
성과는 이 장부의 매수 목록으로 계산한다. 나중 재계산(가격 수정 등)이 장부와 다르면 report 가 차이를 적는다.
update 는 적어도 주 1회 돌린다(recorded_at − 매수일 지연이 report 에 나온다). 지연이 있어도 규칙 밖 판단은 들어가지 않는다.

── 판정 (사전 규칙, 한 번) ─────────────────────────────────────────────────
최종 평가 = 2029-04-01 이후(마지막 매수의 60세션 보유가 끝난 뒤) report --final 한 번:
통과 = 전진 월(첫 전진 매수 달 ~ 마지막 보유 달) 월 순초과 평균 > 0 ∧ Newey–West t ≥ 1.65 (한쪽 5%, KR-2 가 방향을 정했으므로)
       ∧ 전진 월 ≥ 20. 장부 = research.registry, study "kr-ear-live" (N = 1).
그 전 report 는 서술용이다 — 중간 숫자를 보고 규칙·기간을 바꾸거나 일찍 멈추지 않는다(자료가 깨졌을 때만 멈추고 이유를 적는다).
서술 = 모든 이벤트 보유 포트폴리오(KR-3 EVENT) 대비 초과, 보유 종목 수, 진행 중 포지션.

── 사전 기대 ────────────────────────────────────────────────────────────────
KR-2 의 +0.72% 는 선택된 결과라 실제는 더 작을 것이다(승자의 저주). 2년 전진(~24개월)으로 월 +0.5%·월 표준편차 ~2.6% 라면
t ≈ 0.94 → **검정력이 낮다**. 통과 못 함이 "효과 없음" 의 증거는 아니다 — 그 경우 평균과 신뢰구간을 적고 기간 연장을 새로 등록한다.

실행 (ml/ 에서):
  ../ml/headline-sentiment/.venv/bin/python -m kr.ear_live update    # 목록·가격(증분)·본문 받기 → 장부 덧붙이기 (15~25분)
  ../ml/headline-sentiment/.venv/bin/python -m kr.ear_live report    # → kr/runs/ear_live.txt
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd

from kr import anomalies as A
from kr import loader as L
from kr import pead

STUDY = "kr-ear-live"
LIVE_START = "2024-01-01"
FWD_START, FWD_END = "2026-12-04", "2028-12-31"
FINAL_AFTER = "2029-04-01"
T_MIN, MIN_MONTHS = 1.65, 20
LIVE = L.RUNS / "live"
PRICES = LIVE / "prices"
LEDGER = Path(__file__).resolve().parent / "ear_live_picks.csv"
LEDGER_COLS = ["rcept_no", "code", "name", "rcept_dt", "entry", "exit", "ear", "brk", "recorded_at"]
OVERLAP, TOL = 10, 0.005


# ── 가격 (증분) ─────────────────────────────────────────────────────────

def merge_prices(old: pd.DataFrame | None, new: pd.DataFrame, tol: float = TOL) -> pd.DataFrame | None:
    """증분 가격 합치기. 겹치는 날 종가가 tol 넘게 다르면(분할·병합으로 수정주가가 바뀜) None → 전체 다시 받기."""
    if old is None or len(old) == 0:
        return new
    if len(new) == 0:
        return old
    common = old.index.intersection(new.index)
    if len(common):
        a, b = old.loc[common, "close"].astype(float), new.loc[common, "close"].astype(float)
        ok = (a > 0) & (b > 0)
        if ok.any() and (np.abs(a[ok] / b[ok] - 1) > tol).any():
            return None
    return pd.concat([old[old.index < new.index[0]], new]).sort_index()


FDR_TIMEOUT = 60   # 초. 종목 하나 받기는 평소 1초 안팎


def time_limited(fn, sec: int = FDR_TIMEOUT):
    """fn() 을 sec 초 안에 끝내지 못하면 TimeoutError. 🔴 FinanceDataReader 요청에는 시간 제한이 없다 —
    2026-12-21 주간 update 가 끊긴 연결 하나에서 38시간 넘게 멈춰 그 주 장부가 갱신되지 않았다(fetch_list·fetch 와 같은 알람)."""
    import signal

    def _alarm(*_):
        raise TimeoutError(f"{sec}s 시간 초과")
    prev = signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(sec)
    try:
        return fn()
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, prev)


def _fdr(code: str, start, end) -> pd.DataFrame:
    import FinanceDataReader as fdr
    d = L._retry(lambda: time_limited(lambda: fdr.DataReader(code, start, end)))
    if d is None or len(d) == 0:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    d = d.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
    d.index = pd.to_datetime(d.index)
    d.index.name = "date"
    return d


MAX_PRICE_FAIL = 0.05   # 가격 받기 실패가 이 비율을 넘으면 update 를 실패로 끝낸다


def too_many_failures(n_fail: int, n: int, limit: float = MAX_PRICE_FAIL) -> bool:
    """가격 실패가 많으면 True. 실패를 종목마다 넘기다 보니 네트워크가 끊겨 거의 다 실패해도
    낡은 캐시로 끝까지 가서 '성공'으로 끝날 수 있었다(2026-12-11 리뷰). 평소 실패는 0건이다."""
    return n > 0 and n_fail / n > limit


def update_prices(codes, today: str):
    PRICES.mkdir(parents=True, exist_ok=True)
    t0, n_full, n_fail = time.time(), 0, 0
    for k, c in enumerate(codes, 1):
        f = PRICES / f"{c}.parquet"
        old = pd.read_parquet(f) if f.exists() else None
        try:
            if old is not None and len(old) > OVERLAP:
                L._throttle()
                m = merge_prices(old, _fdr(c, old.index[-OVERLAP], today))
                if m is None:
                    n_full += 1
                    L._throttle()
                    m = _fdr(c, LIVE_START, today)
            else:
                L._throttle()
                m = _fdr(c, LIVE_START, today)
        except Exception as e:
            n_fail += 1
            print(f"  가격 실패 {c} {type(e).__name__}", flush=True)
            continue
        m.to_parquet(f)
        if k % 500 == 0:
            print(f"  가격 {k}/{len(codes)} · {time.time() - t0:.0f}초", flush=True)
    print(f"  가격 끝 · 전체 다시 받음(수정주가 변경) {n_full} · 실패 {n_fail}", flush=True)
    if too_many_failures(n_fail, len(codes)):
        raise SystemExit(f"가격 실패 {n_fail}/{len(codes)} — {MAX_PRICE_FAIL:.0%} 초과, 장부를 쓰지 않고 끝낸다(다음 날 다시)")


def _load_live(code: str):
    f = PRICES / f"{code}.parquet"
    return pd.read_parquet(f) if f.exists() else None


def live_codes() -> list[str]:
    ev = A.events()
    return ev.loc[ev["delist_date"].isna() | (ev["delist_date"] >= LIVE_START), "code"].tolist()


def build_live(today: str) -> dict:
    cal = L.load_index("KOSPI", LIVE_START, today, refresh=True).index
    return A.build(start=LIVE_START, end=today, cal=cal, load=_load_live)


# ── 장부 ────────────────────────────────────────────────────────────────

def forward_picks(ev: pd.DataFrame, cal: pd.DatetimeIndex) -> pd.DataFrame:
    """KR-2 EAR 규칙의 매수 이벤트 중 전진 표본(접수일 FWD_START~FWD_END). ev = pead.signal_events 출력(전 기간)."""
    sig = ev["EAR"].to_numpy()
    br = pead.prior_breaks(ev["t0"].to_numpy(), sig, cal)
    m = np.isfinite(br) & (sig >= br) & (ev["rcept_dt"] >= FWD_START).to_numpy() & (ev["rcept_dt"] <= FWD_END).to_numpy()
    p = ev[m].copy()
    p["brk"] = br[m]
    return p


def append_ledger(ledger: pd.DataFrame, new: pd.DataFrame, now: str) -> tuple[pd.DataFrame, int]:
    """새 rcept_no 만 덧붙인다. 이미 있는 줄은 그대로 둔다."""
    add = new[~new["rcept_no"].isin(ledger["rcept_no"])].copy()
    add["recorded_at"] = now
    out = pd.concat([ledger, add[LEDGER_COLS]], ignore_index=True) if len(add) else ledger
    return out, len(add)


def read_ledger() -> pd.DataFrame:
    if LEDGER.exists():
        return pd.read_csv(LEDGER, dtype={"rcept_no": str, "code": str})
    return pd.DataFrame(columns=LEDGER_COLS)


# ── 명령 ────────────────────────────────────────────────────────────────

def update():
    today = pd.Timestamp.now().strftime("%Y-%m-%d")
    prev = (pd.Timestamp(today) - pd.offsets.MonthBegin(1)).strftime("%Y%m")
    print(f"KR-4 update {today}", flush=True)
    pead.fetch_list("2026-12-01", today, refresh_from=prev)          # 이번 달·지난달은 다시 받는다
    update_prices(live_codes(), today)
    D = build_live(today)
    pead.fetch(D=D)                                                   # 새 적격 이벤트 본문
    _, ev, _, _ = pead.signal_events(D)
    cal = D["cal"]
    p = forward_picks(ev, cal)
    nd = len(cal)
    p = p.assign(code=D["C"].columns[p["j"]], name=D["ev"]["name"].to_numpy()[p["j"]],
                 entry=cal[p["t_in"]].strftime("%Y-%m-%d"),
                 exit=[cal[t].strftime("%Y-%m-%d") if t0 + pead.HOLD[1] < nd else "" for t, t0 in zip(p["t_out"], p["t0"])],
                 ear=p["EAR"].round(6), brk=p["brk"].round(6), rcept_dt=p["rcept_dt"].dt.strftime("%Y-%m-%d"))
    led, n_new = append_ledger(read_ledger(), p, pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"))
    led.to_csv(LEDGER, index=False)
    print(f"  전진 매수 이벤트 {len(p)} · 새로 기록 {n_new} · 장부 {len(led)}줄 → {LEDGER.name} (커밋하세요)", flush=True)


def report(final: bool = False) -> str:
    from research import registry
    today = pd.Timestamp.now()
    if final and today < pd.Timestamp(FINAL_AFTER):
        raise SystemExit(f"최종 평가는 {FINAL_AFTER} 이후에만 (사전 규칙)")
    D = build_live(today.strftime("%Y-%m-%d"))
    cal, nd = D["cal"], len(D["cal"])
    R = D["R"].to_numpy()
    led = read_ledger()
    lines = []

    def say(s=""):
        print(s, flush=True)
        lines.append(s)

    say(f"KR-4 EAR 전진 추적 — {today:%Y-%m-%d %H:%M} · {'최종 평가' if final else '중간(서술용, 판정 아님)'}")
    say(f"전진 표본 접수일 {FWD_START} ~ {FWD_END} · 장부 {len(led)}건")
    if not len(led):
        say("아직 전진 매수 없음.")
        txt = "\n".join(lines)
        (L.RUNS / "ear_live.txt").write_text(txt + "\n")
        return txt
    col = {c: j for j, c in enumerate(D["C"].columns)}
    pk = pd.DataFrame({"j": led["code"].map(col), "t_in": cal.get_indexer(pd.to_datetime(led["entry"]))})
    pk["t_out"] = [min(a + pead.HOLD[1] - 1, nd - 1) for a in pk["t_in"]]      # t_in = day+1 → t_out = day+61
    miss = pk["j"].isna() | (pk["t_in"] < 0)
    pk = pk[~miss].astype(int)
    bench = pead.eligible_ew(D)
    port = pead.calendar_port(R, pk, nd, cal, bench)
    live = port.index >= cal[pk["t_in"].min()]
    m = pead.monthly(port["ex"][live])
    t_, _ = A.nw_t(m.to_numpy()) if len(m) > 2 else (np.nan, np.nan)
    # 서술: 모든 이벤트 보유 대비, 재계산과 장부 차이
    _, ev, _, _ = pead.signal_events(D)
    allev = ev[(ev["rcept_dt"] >= FWD_START) & (ev["rcept_dt"] <= FWD_END)]
    evb = pead.calendar_port(R, allev, nd, cal, np.zeros(nd))["gross"].to_numpy()
    m_ev = pead.monthly(pead.calendar_port(R, pk, nd, cal, evb)["ex"][live])
    now_p = forward_picks(ev, cal)
    diff = set(now_p["rcept_no"]) ^ set(led["rcept_no"])
    say(f"매수 {len(pk)}건 (가격 못 찾음 {int(miss.sum())}) · 지금 보유 {int(port['n'].iloc[-1])}종목 · 전진 월 {len(m)}")
    say(f"월 순초과(적격 EW 대비) 평균 {m.mean():+.2%} · NW t {t_:+.2f} · 누적 {m.sum():+.2%}")
    say(f"월 순초과(모든 이벤트 보유 대비, 서술) 평균 {m_ev.mean():+.2%}")
    say(f"재계산 매수 목록과 장부 차이 {len(diff)}건" + (f": {sorted(diff)[:10]}" if diff else ""))
    say()
    say("월별 순초과:")
    for (y, mo), v in m.items():
        say(f"  {y}-{mo:02d} {v:+.2%}")
    if final:
        passed = bool(m.mean() > 0 and t_ >= T_MIN and len(m) >= MIN_MONTHS)
        say()
        say(f"판정: {'통과' if passed else '통과 못 함'} (평균 > 0 ∧ NW t ≥ {T_MIN} ∧ 전진 월 ≥ {MIN_MONTHS})")
        registry.log(STUDY, "EAR-forward", dict(fwd=(FWD_START, FWD_END), t_min=T_MIN, min_months=MIN_MONTHS),
                     dict(ex_net_m=m.mean(), t=t_, months=len(m), n_pick=len(pk), passed=passed))
    txt = "\n".join(lines)
    (L.RUNS / "ear_live.txt").write_text(txt + "\n")
    return txt


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["update", "report"])
    ap.add_argument("--final", action="store_true")
    a = ap.parse_args(argv)
    update() if a.cmd == "update" else report(a.final)


if __name__ == "__main__":
    main()
