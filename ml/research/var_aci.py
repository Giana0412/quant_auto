#!/usr/bin/env python3
"""HAR-X ACI 가 조용한 기간 뒤 과하게 보수적인 문제 — 커버리지는 지키고 VaR 를 덜 부풀리는 변형을 고른다.

── 왜 ──────────────────────────────────────────────────────────────────────
var_tail.py 로 risk-lab 에 넣은 HAR-X ACI(PR #6)는 위반율을 기대에 맞췄지만, 내부 수준 a_t 를 자르지 않아 위반이 오래
없으면 a_t 가 0 아래까지 쌓인다. 그 뒤엔 분위수가 하한(0.1%)에 붙어 VaR 가 크게 나온다 — 샘플 북 벤치 대비 99% 가
HAR-X 3.3% 대비 5.1%. 커버리지는 맞아도 한도가 과하면 쓰는 사람이 무시한다.

── 후보 (전부 γ = 0.005, 목표 p = 1%) ─────────────────────────────────────────
  A0   지금(risk-lab): HAR-X 잔차, a_t 자르지 않음, 분위수만 [p/10, 5p]
  A1   HAR-X 잔차, a_t 자체를 [p/10, 5p] 로 자름 — 쌓이는 것만 막는다
  A2   HAR-X 잔차, a_t 자체를 [p/4, 3p] 로 자름 — 더 좁게
  A3   FHS-GARCH 잔차·σ 위에 A1 과 같은 ACI — 원래 커버리지가 가장 나았던 바탕
  비교: HX(HAR-X 고정 분위수), FHS(FHS-GARCH 고정 분위수)
  "보수성" = 검정일 평균 VaR ÷ HX 평균 VaR (계열마다 낸 뒤 중앙값).

── 🔴 판정 (2026-11-30, 새 자료 결과를 보기 전에 고정) ────────────────────────
  새 자료: S&P 500 무작위 8종목 북 20개 seed 3 + VaR 연구에 안 쓴 ETF 10개
          (QQQ DIA MDY VNQ SMH KRE XBI XME ITB XRT).
  통과: (a) 위반 합 / 기대 ∈ [0.9, 1.1], (b) Kupiec 기각 계열 수 ≤ A0 + 1, (c) 보수성 중앙값 < A0.
  통과 중 보수성이 가장 낮은 것을 risk-lab 기본으로. 통과가 없으면 A0 그대로.
  개발(이미 본 자료): var_tail.py 의 시험 30계열 — 보여주기만 한다.

── 결과 (2026-11-30, runs/var_cluster/aci_dev.txt · aci_hold.txt) ──────────────────
  새 30계열(기대 1,124)   위반비   Kupiec 기각   독립성 기각   보수성(HX=1)
    HX                   1.39       20           11          1.000
    FHS                  1.28        6            8          0.986
    A0 (지금)             1.01        0            7          1.197
    A1 a_t [p/10, 5p]    1.12        0            6          1.116
    A2 a_t [p/4, 3p]     1.20        0            6          1.080
    A3 FHS + A1          1.08        0            6          1.079
  판정: **A3 채택** — 커버리지 범위 안에서 가장 덜 보수적. 개발 30계열도 같은 순서(A3 1.09배 · 1.098).
  → risk-lab 의 HAR-X ACI 를 FHS-GARCH ACI(수준 매일 [p/10, 5p] 로 묶음)로 바꿨다.

실행: ../headline-sentiment/.venv/bin/python var_aci.py dev | hold
"""
from __future__ import annotations

import math
import sys
from multiprocessing import Pool

import numpy as np
import pandas as pd

from var_cluster import GW, PEAD, REFIT, RUNS, risk, tests
from var_tail import hold_jobs as dev_jobs

P = 0.01
G = 0.005
METHODS = ["HX", "FHS", "A0", "A1", "A2", "A3"]
NEW_ETF = ["QQQ", "DIA", "MDY", "VNQ", "SMH", "KRE", "XBI", "XME", "ITB", "XRT"]


def _q(z, a, lo=P / 10, hi=5 * P):
    return float(np.quantile(z, min(max(a, lo), hi)))


def run(r: pd.Series) -> dict:
    r = r.dropna()
    x = r.to_numpy()
    n = len(r) - GW
    F, y, f2, fs = risk._har_design(r, None, 1)
    A = np.column_stack([np.ones(len(r)), F[risk.HARX_COLS].to_numpy()])
    V = {m: np.empty(n) for m in METHODS}
    a = {"A0": P, "A1": P, "A2": P, "A3": P}
    clip = {"A0": None, "A1": (P / 10, 5 * P), "A2": (P / 4, 3 * P), "A3": (P / 10, 5 * P)}
    b = g = None
    for i in range(n):
        t = GW + i
        b, _, sn, z = risk._har_step(A, y, f2, fs, risk._har_rows(t, GW), t - 1, 1, None if i % REFIT == 0 else b)
        gpast = r.iloc[t - GW:t]
        if g is None or i % REFIT == 0:
            g = risk.garch_fit(gpast, risk._grid(gpast))
        xp = gpast.to_numpy() - g.mu
        s2, nxt, _ = risk._filter(xp, g.omega, g.alpha, g.beta, float(xp.var()))
        zg, sg = xp / np.sqrt(s2), math.sqrt(nxt)
        V["HX"][i] = -np.quantile(z, P) * sn
        V["FHS"][i] = -(g.mu + np.quantile(zg, P) * sg)
        for m in ("A0", "A1", "A2"):
            V[m][i] = -_q(z, a[m]) * sn
        V["A3"][i] = -(g.mu + _q(zg, a["A3"]) * sg)
        for m in a:                                    # 🔴 그날 수익을 본 뒤에만 갱신
            a[m] += G * (P - float(x[t] < -V[m][i]))
            if clip[m]:
                a[m] = min(max(a[m], clip[m][0]), clip[m][1])
    return dict(V=V, real=x[GW:])


def one(job):
    name, group, r = job
    o = run(r)
    hx = o["V"]["HX"].mean()
    return [dict(series=name, group=group, method=m, cons=float(o["V"][m].mean() / hx), **tests(o["real"], o["V"][m]))
            for m in METHODS]


def new_jobs():
    import yfinance as yf
    path = RUNS / "aci_etf.pkl"
    if not path.exists():
        yf.download(NEW_ETF, start="1998-01-01", progress=False, auto_adjust=True)["Close"].to_pickle(path)
    px = pd.read_pickle(path)
    out = [(t, "새 ETF", px[t].pct_change().dropna()) for t in NEW_ETF]
    C, _ = pd.read_pickle(PEAD / "px.pkl")
    C = C.loc["2013-06-01":].drop(columns="SPY")
    full = [c for c in C.columns if C[c].notna().all()]
    rng = np.random.default_rng(3)
    for k in range(20):
        pick = list(rng.choice(full, 8, replace=False))
        out.append((f"북s3-{k:02d}", "새 8종목 북 seed3", C[pick].pct_change().dropna().mean(axis=1)))
    return out


def main():
    mode = sys.argv[1]
    J = dev_jobs() if mode == "dev" else new_jobs()
    with Pool(8) as p:
        D = pd.DataFrame([x for rec in p.map(one, J) for x in rec])
    D.to_csv(RUNS / f"aci_{mode}.csv", index=False)
    lines = []

    def pr(s=""):
        print(s)
        lines.append(s + "\n")

    e = D[D.method == "HX"].n.sum() * P
    ns = D.series.nunique()
    pr(f"[{mode}] {ns}계열 · 기대 위반 {e:.0f} · 보수성 = 평균 VaR ÷ HX 평균 VaR (계열별 중앙값 [25%, 75%])")
    stat = {}
    for m in METHODS:
        M = D[D.method == m]
        ratio = M.k.sum() / e
        kup = int((M.kup < .05).sum())
        cons = M.cons.median()
        stat[m] = (ratio, kup, cons)
        pr(f"  {m:<4} 위반비 {ratio:.2f} · Kupiec 기각 {kup:>2}/{ns} · 독립성 기각 {(M.ind < .05).sum():>2}/{ns}"
           f" · 보수성 {cons:.3f} [{M.cons.quantile(.25):.3f}, {M.cons.quantile(.75):.3f}]")
    if mode == "hold":
        pr("\n[판정]  (a) 위반비 ∈ [0.9, 1.1] · (b) Kupiec 기각 ≤ A0 + 1 · (c) 보수성 < A0")
        win = []
        for m in ("A1", "A2", "A3"):
            ra, ku, co = stat[m]
            ok = 0.9 <= ra <= 1.1 and ku <= stat["A0"][1] + 1 and co < stat["A0"][2]
            win += [(co, m)] if ok else []
            pr(f"  {m} → {'통과' if ok else '탈락'} (위반비 {ra:.2f}, Kupiec {ku} vs A0 {stat['A0'][1]}, 보수성 {co:.3f} vs A0 {stat['A0'][2]:.3f})")
        pr(f"  → {'채택: ' + min(win)[1] if win else '통과 없음 — A0 그대로'}")
    (RUNS / f"aci_{mode}.txt").write_text("".join(lines))


if __name__ == "__main__":
    main()
