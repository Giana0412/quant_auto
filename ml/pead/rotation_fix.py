#!/usr/bin/env python3
"""rotation.py 후속 — 북 규칙의 현금을 없애면 괜찮은가, 12-1 모멘텀·추세 추종은 진짜인가.

── 왜 ──────────────────────────────────────────────────────────────────────
rotation.py(2009–2026): 운영 북 규칙은 EW 대비 연 −7%p 인데 무작위 순위로도 −6.7%p — 손실은 build_book 이
20% 상한 잉여를 현금으로 남기는 것(평균 ~19%)과 역변동성 기울기에서 왔다. 순위 쪽에선 12-1 모멘텀 상위 5개만
+1.1%p(n.s.)로 양수였다. 이걸 보고 나서 고르면 과적합이므로, **아직 안 본 2000-01 ~ 2009-03** 을 시험 구간으로 쓴다
(ACWI 상장 전이라 rotation.py 에 없던 구간이다).

── 후보 (사전 고정 4개, 전부 월간 21거래일 · 비용 편도 10bp · 100% 투자) ─────────────
  F    info_score 순위 + 상관 0.75 필터 + **5개 균등 20%** (= 운영 북에서 역변동성·현금만 뺀 것)
  M    12-1 모멘텀 상위 5개 균등
  MF   12-1 모멘텀 + 상관 0.75 필터 + 5개 균등
  T    추세: 200일 이동평균 위인 ETF 만 균등 (없으면 현금) — 위험 관리용이라 샤프·최대낙폭도 같이 본다
  EW   그날 있는 ETF 전부 균등 (기준선)
유니버스 = GROUPS 19개 중 그날 1년 이력이 있는 것(2000년 ~11개 → 2003년 이후 16개).
info_score 벤치 = ACWI, 상장(2008-03) 전에는 SPY 일간수익으로 이어 붙인다.

── 🔴 결정 규칙 (2026-11-30, 시험 구간 결과를 보기 전에 고정) ─────────────────
  X 가 운영 순위를 대신하려면: 시험 구간(2000-01~2009-03)에서 X − EW > 0, NW t 단측 Holm(4) p < .05,
  그리고 개발 구간(2009-04~2026)에서도 X − EW > 0. 아무도 통과 못 하면 rotation.py 결론(정보용) 그대로.

── 결과 (2026-11-30, 2000-01 ~ 2026-10, 322회, runs/rotation_fix.txt) ────────────
  EW 대비 연 차 (10bp)            시험 2000–09        개발 2009–26        21가지 정렬(전체)
    F   info_score·상관필터·균등   −4.0%p (t −1.87)    −2.4%p (t −2.00)    −2.6 [−4.3, −1.3]
    M   12-1 상위 5 균등           +0.7   (t +0.32)    +1.5   (t +1.19)    +0.8 [−0.1, +1.4]
    MF  12-1·상관필터·균등         −0.2   (t −0.12)    −1.1   (t −0.76)    −0.7 [−1.8, +0.2]
    T   200일선 위 균등(나머지 현금) −1.7   (t −0.68)    −2.3   (t −2.16)    −1.9 [−3.6, −0.6]
  결정 규칙: **통과 없음** — rotation.py 결론(순위는 정보용) 그대로.
  · 현금·역변동성을 빼도(F) info_score 순위는 두 구간 모두 EW 보다 연 2~4%p 못하다. rotation.py 의 −7%p 는
    대략 '북 규칙 ~4.5%p + 순위 ~2.5%p'. 21일 상대모멘텀은 종목(swap.py)에서도 ETF 에서도 음수다.
  · 12-1 모멘텀(M)만 두 구간 모두 양수(+0.7/+1.5%p)지만 시험 t 0.3 — 신호라 부를 근거가 없다.
    상관 필터를 얹으면(MF) 그마저 사라진다.
  · 추세(T)는 2000–09 최대낙폭을 −51 → −40% 로 줄였지만 수익을 깎았고, 2009– 에선 낙폭도 못 줄였다(현금 금리 0% 가정).
  점검: 미래 21일 수익을 심으면 +41%p · 신호 하루 늦춤에도 부호·크기 유지.

실행: ../../.automation/.venv/bin/python rotation_fix.py     (runs/etf_long.pkl 캐시)
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from rotation import AUTO, H, RUNS, nw_t, p1  # noqa: F401

sys.path.insert(0, str(AUTO))
from market_metrics import GROUPS, build_book  # noqa: E402

N, WIN, COST = 5, 126, 10
HOLD = ("2000-01-01", "2009-04-01")
DEV = ("2009-04-01", "2100-01-01")
CANDS = ["F", "M", "MF", "T"]


def load():
    px = pd.read_pickle(RUNS / "etf_long.pkl")
    names = [t for g in GROUPS.values() for t in g]
    r_b = px["ACWI"].pct_change().where(px["ACWI"].notna(), px["SPY"].pct_change())
    bench = (1 + r_b.fillna(0)).cumprod()
    return px[names], bench


def signals(U: pd.DataFrame, b: pd.Series):
    e1 = (U / U.shift(21) - 1).sub(b / b.shift(21) - 1, axis=0) * 100
    rel = U.pct_change(fill_method=None).sub(b.pct_change(), axis=0)
    rv = rel.rolling(60, min_periods=60).std() * np.sqrt(252) * 100
    ok = U.notna() & U.shift(252).notna() & rv.notna()
    info = (e1 / rv ** 0.5).where(ok)
    m12 = (U.shift(21) / U.shift(252) - 1).where(ok)
    trend = (U > U.rolling(200, min_periods=200).mean()).where(ok)
    return info, m12, trend, ok


def run(U, b, info, m12, trend, ok, offset=0) -> pd.DataFrame:
    cols = list(U.columns)
    Uv = U.to_numpy()
    t0 = U.index.searchsorted(pd.Timestamp(HOLD[0])) + offset
    prev = {k: pd.Series(0.0, index=cols) for k in CANDS + ["EW"]}
    rows = []
    for t in range(t0, len(U) - H, H):
        avail = [c for c in cols if ok.at[U.index[t], c]]
        if len(avail) < 8:
            continue
        gross = Uv[t + H] / Uv[t] - 1
        hist = U.iloc[t - WIN + 1:t + 1][avail]          # 🔴 t 종가까지만
        books = {"EW": {c: 1 / len(avail) for c in avail}}

        def ranked(sc):
            v = sc.iloc[t][avail].dropna().sort_values(ascending=False)
            return [(float(x), 0.0, np.nan, c, "") for c, x in v.items()]

        def corr_ew(rk):
            w, _, _ = build_book(hist, None, rk, cap=0.20, corr_cap=0.75, n=N, vol_scale=False)
            return {c: 1 / len(w) for c in w} if w else books["EW"]   # 균등 · 100% 투자

        rk_m = ranked(m12)
        books["F"] = corr_ew(ranked(info))
        books["M"] = {r[3]: 1 / N for r in rk_m[:N]}
        books["MF"] = corr_ew(rk_m)
        up = [c for c in avail if trend.at[U.index[t], c] == 1.0]
        books["T"] = {c: 1 / len(up) for c in up}
        r = dict(date=U.index[t], n=len(avail), up=len(up))
        for k, w in books.items():
            ws = pd.Series(w, dtype=float).reindex(cols).fillna(0.0)
            r[f"{k}|g"] = float(np.nansum(ws.to_numpy() * gross))
            r[f"{k}|to"] = float((ws - prev[k]).abs().sum())
            prev[k] = ws
        rows.append(r)
    return pd.DataFrame(rows).set_index("date")


def net(res, k):
    return res[f"{k}|g"] - COST / 1e4 * res[f"{k}|to"]


def mdd(x):
    c = (1 + x).cumprod()
    return float((c / c.cummax() - 1).min())


def main():
    lines = []

    class Tee:
        def write(self, s):
            sys.__stdout__.write(s)
            lines.append(s)

        def flush(self):
            sys.__stdout__.flush()

    sys.stdout = Tee()
    U, b = load()
    info, m12, trend, ok = signals(U, b)
    res = run(U, b, info, m12, trend, ok)
    ppy = 252 / H
    print(f"[데이터] GROUPS {U.shape[1]}개 · {res.index[0].date()}~{res.index[-1].date()} · 리밸런스 {len(res)}회"
          f" · 시험 {HOLD[0][:7]}~{HOLD[1][:7]} · 개발 {DEV[0][:7]}~ · 비용 {COST}bp")
    out = {}
    for lab, (a, z) in (("시험 2000–09", HOLD), ("개발 2009–26", DEV)):
        q = res[(res.index >= a) & (res.index < z)]
        print(f"\n[{lab}] {len(q)}회 · 평균 ETF {q['n'].mean():.0f}개 · 200일선 위 평균 {q['up'].mean():.1f}개")
        print(f"  {'':<4}{'연수익':>9}{'샤프':>7}{'최대낙폭':>9}{'회전':>6}{'EW 대비 연':>12}{'NW t':>7}{'월 승률':>8}")
        for k in ["EW"] + CANDS:
            x = net(q, k)
            cell = ""
            if k != "EW":
                d = x - net(q, "EW")
                cell = f"{d.mean() * ppy * 100:>+11.2f}%{nw_t(d):>+7.2f}{(d > 0).mean():>8.0%}"
                out[(k, lab)] = (d.mean() * ppy, nw_t(d))
            print(f"  {k:<4}{x.mean() * ppy * 100:>+8.2f}%{x.mean() / x.std() * np.sqrt(ppy):>7.2f}{mdd(x) * 100:>+8.1f}%"
                  f"{q[f'{k}|to'].mean() / 2:>6.0%}" + cell)

    print("\n[결정 규칙]  시험 구간 X − EW: 단측 Holm(4) p < .05, 그리고 개발 구간도 양수")
    ps = {k: p1(out[(k, '시험 2000–09')][1]) for k in CANDS}
    hp, acc = {}, 0.0
    for i, k in enumerate(sorted(ps, key=ps.get)):
        acc = max(acc, min(1.0, (len(CANDS) - i) * ps[k]))
        hp[k] = acc
    win = []
    for k in CANDS:
        okk = hp[k] < .05 and out[(k, '개발 2009–26')][0] > 0
        win += [k] if okk else []
        print(f"  {k:<4} 시험 {out[(k, '시험 2000–09')][0] * 100:+.2f}% (t {out[(k, '시험 2000–09')][1]:+.2f}, Holm p {hp[k]:.3f})"
              f" · 개발 {out[(k, '개발 2009–26')][0] * 100:+.2f}% (t {out[(k, '개발 2009–26')][1]:+.2f}) → {'통과' if okk else '탈락'}")
    print(f"  → {'통과: ' + ', '.join(win) if win else '통과 없음 — rotation.py 결론(순위는 정보용) 그대로'}")

    print("\n[창 정렬 21가지]  전체 기간 X − EW 연 차 평균 [최소, 최대]")
    agg = {k: [] for k in CANDS}
    for o in range(21):
        r = run(U, b, info, m12, trend, ok, o)
        for k in CANDS:
            agg[k].append((net(r, k) - net(r, "EW")).mean() * ppy)
    for k, v in agg.items():
        print(f"  {k:<4}{np.mean(v) * 100:+.2f}% [{min(v) * 100:+.2f}, {max(v) * 100:+.2f}]")

    print("\n[점검]")
    fut = (U.shift(-H) / U - 1).where(ok)
    r = run(U, b, info, fut, trend, ok)
    print(f"  (a) 다음 21일 수익을 12-1 자리에 심음 → M − EW 연 {(net(r, 'M') - net(r, 'EW')).mean() * ppy * 100:+.1f}% (커야 정상)")
    r = run(U, b, info.shift(1), m12.shift(1), trend.shift(1), ok)
    for k in CANDS:
        print(f"  (b) 신호 하루 늦춤 · {k:<3} {(net(res, k) - net(res, 'EW')).mean() * ppy * 100:+.2f}%"
              f" → {(net(r, k) - net(r, 'EW')).mean() * ppy * 100:+.2f}%")
    print("\n  한계: 2000–08 info_score 벤치는 SPY · ETF 보수·세금 없음 · 종가 체결 · T 의 현금은 0% (금리 미반영 — T 에 불리).")
    res.to_csv(RUNS / "rotation_fix.csv")
    sys.stdout = sys.__stdout__
    (RUNS / "rotation_fix.txt").write_text("".join(lines))


if __name__ == "__main__":
    main()
