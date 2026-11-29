#!/usr/bin/env python3
"""99% VaR 과소 커버의 원인과 고치는 방법 — var_cluster.py 후속.

── 왜 ──────────────────────────────────────────────────────────────────────
var_cluster.py: 표본 밖 39계열에서 모든 방법이 99% 위반을 기대보다 1.28–1.65배 냈다(HAR-X 1.40배).
VaR = σ̂_t × (적합 창 표준화 잔차 z 의 1% 분위수)이므로 원인 후보는 셋이다.
  ① 분위수 추정: 500개 잔차의 1% 분위수는 꼬리 점 ~5개로 잡는다 — 추정 오차 자체가 과소 커버 쪽으로 기운다.
  ② 표본 안 vs 밖: 창의 z 는 그 창에 맞춘 σ̂ 로 나눈 값이라, 실제 예측 때의 u = r/σ̂(예측) 보다 꼬리가 얇다.
  ③ 국면: 꼬리가 시기마다 달라 과거 창이 다음 날 꼬리를 대표하지 못한다.
진단(개발 39계열): 표본 밖 u 의 1% 분위수 vs 그날 쓴 창 z 의 1% 분위수 — 비가 1 보다 크면 ②·③.

── 고치는 후보 (전부 HAR-X σ̂ 는 그대로, 분위수만 바꾼다) ────────────────────────
  HX   기준 — 창 z 의 경험 분위수 (risk.py 그대로)
  T    창 z 에 표준화 t 를 맞춰(ν 격자 최우) t 분위수 — ① 의 모수적 해법
  EVT  창 z 의 손실 쪽 상위 10% 에 GPD(McNeil–Frey 2000) — ① 의 꼬리 전용 해법
  OOS  분위수를 **지난 표본 밖 u**(직전 500 검정일, 그날 이전만)에서 잡는다 — ② 의 해법. 처음 250 검정일은 HX 와 같다.
  ACI  적응형 보정(Gibbs–Candès 2021): 목표 위반율 a=1% 에 대해 a_{t+1} = a_t + γ(a − 위반_t), γ=0.005,
       a_t ∈ [0.1%, 5%] 로 자르고 창 z 의 a_t 분위수 — ③ 의 해법(커버리지를 되먹임으로 맞춘다)

── 🔴 판정 (2026-11-30, 시험 자료 결과를 보기 전에 고정) ───────────────────────
  개발: var_cluster.py 의 39계열(이미 봤다) — 진단과 후보 성적을 보여주기만 한다.
  시험(새 자료): S&P 500 무작위 8종목 북 20개 seed 2 + 이 연구에서 안 쓴 ETF 10개
                 (TLT IEF LQD HYG GLD EWI EWN EWD EWM EZA).
  X 를 risk-lab HAR-X 의 분위수로 채택하려면 시험 30계열에서
    (a) 위반 합 / 기대 ∈ [0.9, 1.1],
    (b) Kupiec 기각 계열이 HX 보다 적고, 한쪽만 기각한 계열에서 X 우세의 부호검정 단측 p < .05,
    (c) 독립성 기각 계열이 HX + 2 이하.
  둘 이상 통과하면 (a) 비가 1 에 가장 가까운 것. 통과가 없으면 README 에 결과만 적는다.

── 결과 (2026-11-30, runs/var_cluster/tail_dev.txt · tail_hold.txt) ───────────────
  진단: 표본 밖 u 의 1% 분위수가 창 z 보다 6–11% 더 깊다(모든 묶음 같은 방향), u 표준편차 1.02–1.05 — σ̂ 수준은 맞고
        꼬리가 표본 밖에서 두껍다(② + ③). 과거 표본 밖 u 로 분위수를 잡아도(OOS) 1.2배대 → 시기마다 꼬리가 달라진다(③).
  시험 30계열(기대 위반 1,186)       위반비   Kupiec 기각   독립성 기각
    HX   (지금)                     1.40       20           16
    T    t 분위수                    1.40       23           13
    EVT  GPD 꼬리                    1.23        7           16
    OOS  표본 밖 u 분위수             1.22        1           15
    ACI  적응형 보정                  1.01        0           13
  판정: **ACI 통과** (나음 20/나쁨 0, 부호검정 p < .0001). 개발 39계열에서도 1.01–1.02배·Kupiec 기각 0.
  주의: ACI 는 장기 위반율을 되먹임으로 맞추는 방법이라 (a) 는 설계상 통과하기 쉽다. 군집(독립성)은 고치지 못한다.

실행: ../headline-sentiment/.venv/bin/python var_tail.py dev | hold
"""
from __future__ import annotations

import math
import sys
from multiprocessing import Pool

import numpy as np
import pandas as pd
from scipy.stats import binomtest, genpareto

from var_cluster import GW, PEAD, REFIT, RUNS, jobs as dev_jobs, risk, tests

Q = 0.01
GAMMA = 0.005
OOS_N, OOS_MIN = 500, 250
METHODS = ["HX", "T", "EVT", "OOS", "ACI"]
HOLD_ETF = ["TLT", "IEF", "LQD", "HYG", "GLD", "EWI", "EWN", "EWD", "EWM", "EZA"]


def evt_q(z: np.ndarray, q=Q, tail=0.10) -> float:
    """손실 쪽 꼬리: L = −z, 임계 u = L 의 (1−tail) 분위수, 초과분에 GPD → L 의 (1−q) 분위수. z 단위 음수로 돌려준다."""
    L = -z
    u = np.quantile(L, 1 - tail)
    ex = L[L > u] - u
    xi, _, beta = genpareto.fit(ex, floc=0)
    n, k = len(L), len(ex)
    if abs(xi) < 1e-6:
        lq = u + beta * math.log(k / (n * q))
    else:
        lq = u + beta / xi * ((n * q / k) ** (-xi) - 1)
    return -lq


def run(r: pd.Series) -> dict:
    r = r.dropna()
    x = r.to_numpy()
    n = len(r) - GW
    F, y, f2, fs = risk._har_design(r, None, 1)
    A = np.column_stack([np.ones(len(r)), F[risk.HARX_COLS].to_numpy()])
    V = {m: np.empty(n) for m in METHODS}
    zq_in, u_out = np.empty(n), np.empty(n)
    b = None
    tq = eq = None
    a_t = Q
    for i in range(n):
        t = GW + i
        rows = risk._har_rows(t, GW)
        b, c, sn, z = risk._har_step(A, y, f2, fs, rows, t - 1, 1, None if i % REFIT == 0 else b)
        qz = np.quantile(z, Q)
        zq_in[i] = qz
        V["HX"][i] = -qz * sn
        if tq is None or i % REFIT == 0:
            tq = -risk.t_std_var_es(1 - Q, risk._t_nu(z))[0]
            eq = evt_q(z)
        V["T"][i] = -tq * sn
        V["EVT"][i] = -eq * sn
        past_u = u_out[max(0, i - OOS_N):i]
        V["OOS"][i] = -(np.quantile(past_u, Q) if i >= OOS_MIN else qz) * sn
        V["ACI"][i] = -np.quantile(z, min(max(a_t, 0.001), 0.05)) * sn
        u_out[i] = x[t] / sn                          # 🔴 그날이 지난 뒤에만 쓴다 (past_u 는 i 미만)
        a_t += GAMMA * (Q - float(x[t] < -V["ACI"][i]))
    return dict(V=V, real=x[GW:], zq_in=zq_in, u_out=u_out)


def one(job):
    name, group, r = job
    o = run(r)
    rec = [dict(series=name, group=group, method=m, **tests(o["real"], o["V"][m])) for m in METHODS]
    diag = dict(series=name, group=group, zq_in=float(np.mean(o["zq_in"])),
                uq_out=float(np.quantile(o["u_out"], Q)), u_sd=float(np.std(o["u_out"])))
    return rec, diag


def hold_jobs():
    import yfinance as yf
    path = RUNS / "hold_etf.pkl"
    if not path.exists():
        yf.download(HOLD_ETF, start="1996-01-01", progress=False, auto_adjust=True)["Close"].to_pickle(path)
    px = pd.read_pickle(path)
    out = [(t, "시험 ETF", px[t].pct_change().dropna()) for t in HOLD_ETF]
    C, _ = pd.read_pickle(PEAD / "px.pkl")
    C = C.loc["2013-06-01":].drop(columns="SPY")
    full = [c for c in C.columns if C[c].notna().all()]
    rng = np.random.default_rng(2)
    for k in range(20):
        pick = list(rng.choice(full, 8, replace=False))
        out.append((f"북s2-{k:02d}", "시험 8종목 북 seed2", C[pick].pct_change().dropna().mean(axis=1)))
    return out


def report(D: pd.DataFrame, diag: pd.DataFrame | None, mode: str):
    lines = []

    def pr(s=""):
        print(s)
        lines.append(s + "\n")

    if diag is not None:
        pr("[진단]  창 z 의 1% 분위수(평균) vs 표본 밖 u = r/σ̂ 의 1% 분위수 — 비 > 1 이면 표본 밖 꼬리가 더 두껍다")
        for g, G in diag.groupby("group", sort=False):
            pr(f"  {g:<16} 창 {G.zq_in.mean():+.2f} · 표본 밖 {G.uq_out.mean():+.2f} · 비 {(G.uq_out / G.zq_in).mean():.2f}"
               f" · 표본 밖 u 표준편차 {G.u_sd.mean():.2f} (1 이면 σ̂ 수준이 맞다)")
    for g, G in D.groupby("group", sort=False):
        ns = G.series.nunique()
        e = G[G.method == "HX"].n.sum() * Q
        pr(f"\n[{g}] {ns}개 · 기대 위반 {e:.0f}")
        for m in METHODS:
            M = G[G.method == m]
            pr(f"  {m:<4} 위반 {M.k.sum():>5} ({M.k.sum() / e:.2f}배) · Kupiec 기각 {(M.kup < .05).sum():>2}/{ns}"
               f" · 독립성 기각 {(M.ind < .05).sum():>2}/{ns}")
    if mode == "hold":
        e = D[D.method == "HX"].n.sum() * Q
        P = {k: D.pivot(index="series", columns="method", values=k) for k in ("kup", "ind", "k")}
        hk, hi = int((P["kup"]["HX"] < .05).sum()), int((P["ind"]["HX"] < .05).sum())
        pr(f"\n[판정]  시험 {P['k'].shape[0]}계열 · 기대 위반 {e:.0f} · HX Kupiec 기각 {hk} · 독립성 기각 {hi}")
        win = []
        for m in METHODS[1:]:
            ratio = P["k"][m].sum() / e
            a, bb = P["kup"][m] < .05, P["kup"]["HX"] < .05
            better, worse = int((~a & bb).sum()), int((a & ~bb).sum())
            ps = binomtest(better, better + worse, .5, alternative="greater").pvalue if better + worse else 1.0
            im = int((P["ind"][m] < .05).sum())
            ok = 0.9 <= ratio <= 1.1 and int(a.sum()) < hk and ps < .05 and im <= hi + 2
            win += [(abs(ratio - 1), m)] if ok else []
            pr(f"  {m:<4} 위반비 {ratio:.2f} · Kupiec 기각 {int(a.sum())} (나음 {better}/나쁨 {worse}, p {ps:.4f})"
               f" · 독립성 기각 {im} → {'통과' if ok else '탈락'}")
        pr(f"  → {'채택: ' + min(win)[1] if win else '통과 없음'}")
    (RUNS / f"tail_{mode}.txt").write_text("".join(lines))


def main():
    mode = sys.argv[1]
    J = dev_jobs() if mode == "dev" else hold_jobs()
    with Pool(8) as p:
        res = p.map(one, J)
    D = pd.DataFrame([x for rec, _ in res for x in rec])
    diag = pd.DataFrame([d for _, d in res])
    D.to_csv(RUNS / f"tail_{mode}.csv", index=False)
    report(D, diag, mode)


if __name__ == "__main__":
    main()
