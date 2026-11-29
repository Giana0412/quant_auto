#!/usr/bin/env python3
"""var_cluster.py 의 사후 관찰(X1 잔차 GARCH 가 위반 뭉침을 줄였다)을 **새 자료**로 확인한다.

── 왜 ──────────────────────────────────────────────────────────────────────
var_cluster.py 의 사전 규칙(주 지표 DQ)은 통과가 없었다 — DQ 가 긴 표본에서 거의 모든 방법을 기각해 변별력이 없었다.
그러나 원래 문제였던 Christoffersen 독립성 기각은 X1 이 HX 보다 크게 적었다(ETF 6→3, 8종목 북 8→2, 위반 수는 거의 같음).
결과를 보고 고른 관찰이므로 같은 자료로 채택하지 않는다. 아래 새 계열 32개는 이 연구에서 한 번도 쓰지 않았다.

── 새 자료 ─────────────────────────────────────────────────────────────────
  ④ 국가 ETF 12개(EWG EWU EWC EWA EWH EWZ EWT EWW EWS EWL EWQ EWP, 1996/2000 ~ 2026)
  ⑤ S&P 500 무작위 8종목 동일가중 북 20개 — seed 1 (var_cluster.py 는 seed 0)

── 🔴 확인 규칙 (2026-11-30, 새 자료 결과를 보기 전에 고정) ─────────────────────
  X1 채택 조건, 새 계열 32개에서:
    (a) 독립성 기각(p < .05) 계열 수가 HX 보다 적고, 한쪽만 기각한 계열에서 X1 우세의 부호검정 단측 p < .05,
    (b) Kupiec 기각 계열 수가 HX 보다 많지 않을 것(+1 까지 허용),
    (c) 위반 합이 HX 의 ±5% 안 — 군집을 줄인 대가로 VaR 를 크게 올리거나 내리지 않았는지.

── 결과 (2026-11-30, runs/var_cluster/confirm.txt) ─────────────────────────────
  국가 ETF 12개: 독립성 기각 HX 1 · X1 1 (위반 1,119 vs 1,126, 기대 845)
  8종목 북 seed1 20개: 독립성 기각 HX 9 · X1 5 (위반 828 vs 818, 기대 578)
  (a) X1 만 통과 4 · HX 만 통과 0 → 부호검정 p .0625 — **미충족**. (b)(c) 충족. → **X1 기각, risk-lab 그대로.**
  읽는 법: 방향은 두 자료 모두 같고(북에서만 차이가 난다) 크기도 비슷하지만, 미리 정한 기준을 못 넘었다.
  군집은 ETF 단일 계열보다 종목 북에서 주로 생긴다 — 북 수익률의 변동성 동학이 단일 지수와 다르다는 신호.

실행: ../headline-sentiment/.venv/bin/python var_cluster_confirm.py
"""
from __future__ import annotations

from multiprocessing import Pool

import numpy as np
import pandas as pd
from scipy.stats import binomtest

from var_cluster import GW, PEAD, RUNS, candidates, tests

COUNTRY = ["EWG", "EWU", "EWC", "EWA", "EWH", "EWZ", "EWT", "EWW", "EWS", "EWL", "EWQ", "EWP"]


def one(job):
    name, group, r = job
    r = r.dropna()
    C = candidates(r)
    real = r.to_numpy()[GW:]
    return [dict(series=name, group=group, method=m, **tests(real, C[m].to_numpy())) for m in ("HX", "X1")]


def jobs():
    out = []
    cp = pd.read_pickle(RUNS / "country.pkl")
    for t in COUNTRY:
        out.append((t, "④ 국가 ETF", cp[t].pct_change().dropna()))
    C, _ = pd.read_pickle(PEAD / "px.pkl")
    C = C.loc["2013-06-01":].drop(columns="SPY")
    full = [c for c in C.columns if C[c].notna().all()]
    rng = np.random.default_rng(1)
    for k in range(20):
        pick = list(rng.choice(full, 8, replace=False))
        out.append((f"북s1-{k:02d}", "⑤ 8종목 북 seed1", C[pick].pct_change().dropna().mean(axis=1)))
    return out


def main():
    J = jobs()
    with Pool(8) as p:
        D = pd.DataFrame([x for rec in p.map(one, J) for x in rec])
    D.to_csv(RUNS / "confirm.csv", index=False)
    lines = []

    def pr(s=""):
        print(s)
        lines.append(s + "\n")

    pr(f"[확인] 새 계열 {len(J)}개 · 99% 1일 VaR")
    for grp in ["④ 국가 ETF", "⑤ 8종목 북 seed1"]:
        G = D[D.group == grp]
        ns = G.series.nunique()
        pr(f"\n[{grp}] {ns}개 · 검정일 {G[G.method == 'HX'].n.sum():,} · 기대 위반 {G[G.method == 'HX'].n.sum() * .01:.0f}")
        for m in ("HX", "X1"):
            M = G[G.method == m]
            pr(f"  {m:<4} 위반 {M.k.sum():>5} · Kupiec 기각 {(M.kup < .05).sum()}/{ns} · 독립성 기각 {(M.ind < .05).sum()}/{ns}"
               f" · DQ 기각 {(M.dq < .05).sum()}/{ns}")
    P = {k: D.pivot(index="series", columns="method", values=k) for k in ("ind", "kup", "k")}
    a, b = P["ind"]["X1"] < .05, P["ind"]["HX"] < .05
    better, worse = int((~a & b).sum()), int((a & ~b).sum())
    ps = binomtest(better, better + worse, .5, alternative="greater").pvalue if better + worse else 1.0
    kx, kh = int((P["kup"]["X1"] < .05).sum()), int((P["kup"]["HX"] < .05).sum())
    rk = P["k"]["X1"].sum() / P["k"]["HX"].sum() - 1
    ok_a = int(a.sum()) < int(b.sum()) and ps < .05
    ok_b = kx <= kh + 1
    ok_c = abs(rk) <= .05
    pr(f"\n[확인 규칙]")
    pr(f"  (a) 독립성 기각 X1 {int(a.sum())} vs HX {int(b.sum())} · X1 만 통과 {better} · HX 만 통과 {worse} · 부호검정 p {ps:.4f} → {'충족' if ok_a else '미충족'}")
    pr(f"  (b) Kupiec 기각 X1 {kx} vs HX {kh} → {'충족' if ok_b else '미충족'}")
    pr(f"  (c) 위반 합 차 {rk * 100:+.1f}% → {'충족' if ok_c else '미충족'}")
    pr(f"  → {'X1 채택' if ok_a and ok_b and ok_c else 'X1 기각 — risk-lab 그대로'}")
    (RUNS / "confirm.txt").write_text("".join(lines))


if __name__ == "__main__":
    main()
