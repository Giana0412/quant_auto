#!/usr/bin/env python3
"""리스크랩 HAR-X VaR 위반이 뭉치는 문제 — 원인 후보 3개를 사전 규칙으로 가른다.

── 왜 ──────────────────────────────────────────────────────────────────────
risk-lab KAN-26: 99% 1일 VaR, 2011–2026(검정 3,750일, 기대 37.5). HAR-X 는 위반 횟수는 가장 명목에 가깝지만
(SPY 45 · 대형주 8개 북 45) 북에서는 위반이 뭉쳤다(Christoffersen 독립성 p .002). 위반이 뭉친다는 건
나쁜 날이 이어지는 동안 VaR 가 늦게 따라간다는 뜻이다 — 리스크 관리에서 가장 비싼 실패다.

── 후보 (risk.py 의 HAR-X 를 그대로 두고 한 가지씩만 바꾼다) ───────────────────
  HX    기준: risk.backtest_var 의 HAR-X (500일 창, 계수 20일마다 재적합, FHS 분위수). 실적 항은 끔(ETF·과거 구간에 없다).
  X1    잔차 GARCH: HAR-X 표준화 잔차에 GARCH(1,1)을 한 번 더 — 잔차에 남은 군집을 직접 잡는다.
  X2    빠른 적응: 창 250일, 계수 매일 재적합 — 국면 전환에 늦게 따라가는 게 원인인지.
  X3    EWMA 혼합: σ² = ½σ²_HAR-X + ½σ²_EWMA(λ .94) — EWMA 의 빠른 반응을 빌린다.
  비교용 기준선: EWMA · FHS-GARCH · GARCH-t (risk.backtest_var 그대로).

── 시험 자료 ────────────────────────────────────────────────────────────────
  개발(이미 봄)   SPY 2011–2026  — KAN-26 이 본 구간.
  시험(안 봄)     ① SPY 2000–2010  ② GROUPS ETF 18개 전 기간(1999/2003 ~ 2026)
                 ③ S&P 500 무작위 8종목 동일가중 북 20개(2013–2026 가격, seed 0 고정)
  검정: Kupiec(횟수) · Christoffersen 독립성 · Engle–Manganelli DQ(위반 4시차 + VaR, χ²₆) — 각 5%.

── 🔴 결정 규칙 (2026-11-30, 시험 자료 결과를 보기 전에 고정) ─────────────────
  X 를 risk-lab HAR-X 의 기본값으로 바꾸려면 시험 계열 39개에서
    (a) DQ 기각 계열 수가 HX 보다 적고, X 와 HX 의 DQ p 가 갈린 계열(한쪽만 기각)에서 X 우세의 부호검정 단측 p < .05,
    (b) Kupiec 기각 계열 수가 HX 보다 많지 않을 것(+1 까지 허용).
  둘 이상 통과하면 DQ 기각이 가장 적은 것. 통과가 없으면 risk-lab 은 그대로 두고 README 에 결과만 적는다.

── 결과 (2026-11-30, runs/var_cluster/summary.txt) ─────────────────────────────
  시험 39계열 합계      위반(기대 1,660)   Kupiec 기각   독립성 기각   DQ 기각
    FHS-GARCH          2,133            16           15          31
    GARCH-t            2,460            35           15          37
    HX (HAR-X)         2,332            27           14          36
    X1 잔차 GARCH       2,325            28            5          35
    X2 250일·매일        2,746            37           22          39
    X3 EWMA 혼합        2,171            18           18          37
  결정 규칙: **통과 없음.** 주 지표 DQ 가 긴 표본(계열당 ~3,000–6,000일)에서 거의 모든 방법을 기각해 변별력이 없었다
  — 지표 선택의 실수다. 사후 관찰: 원래 문제였던 독립성 기각은 X1 이 14 → 5 로 줄였다(위반 수는 그대로).
  → var_cluster_confirm.py 에서 새 자료로 확인한다.
  더 큰 문제: **모든 방법이 99% 에서 과소 커버한다** — 시험 위반이 기대의 1.28–1.65배(가장 나은 FHS-GARCH 1.28배, HX 1.40배).
  KAN-26 의 'HAR-X 가 명목에 가장 가깝다'(SPY 45 vs 37.5)는 개발 계열 하나에서 본 것이다.

실행: ../headline-sentiment/.venv/bin/python var_cluster.py      (risk-lab 저장소를 ~/orca/risk-lab 에서 import)
"""
from __future__ import annotations

import math
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest, chi2

RL = Path.home() / "orca" / "risk-lab"
sys.path.insert(0, str(RL))
import risk  # noqa: E402

HERE = Path(__file__).resolve().parent
RUNS = HERE / "runs" / "var_cluster"
PEAD = HERE.parent / "pead" / "runs"
ALPHA = 0.99
GW, REFIT = 500, 20
GROUPS = ["SPY", "EFA", "EEM", "EWY", "EWJ", "XLK", "XLF", "XLE", "XLV", "XLI", "XLY", "XLP", "XLC",
          "XLB", "XLU", "XLRE", "IWF", "IWD", "IWM"]
BASE = ["EWMA λ=0.94", "FHS-GARCH", "GARCH-t", "HAR-X"]
ALL = ["EWMA λ=0.94", "FHS-GARCH", "GARCH-t", "HX", "X1", "X2", "X3"]


# ── 검정 ──────────────────────────────────────────────────────────────────

def dq_test(r: np.ndarray, v: np.ndarray, alpha=ALPHA, lags=4) -> float:
    """Engle–Manganelli(2004) DQ: Hit_t = I_t − p 를 상수·Hit 4시차·VaR_t 에 회귀, χ²(lags+2). p값."""
    p = 1 - alpha
    hit = (r < -v).astype(float) - p
    n = len(hit)
    X = np.column_stack([np.ones(n - lags)] + [hit[lags - k:n - k] for k in range(1, lags + 1)] + [v[lags:]])
    y = hit[lags:]
    XtX = X.T @ X
    try:
        b = np.linalg.solve(XtX, X.T @ y)
    except np.linalg.LinAlgError:
        return float("nan")
    stat = float(b @ XtX @ b / (p * (1 - p)))
    return float(chi2.sf(stat, X.shape[1]))


def tests(r: np.ndarray, v: np.ndarray) -> dict:
    hits = r < -v
    k = int(hits.sum())
    _, pk = risk.kupiec_pof(k, len(r), ALPHA)
    _, pi = risk.christoffersen_ind(hits)
    return dict(n=len(r), k=k, kup=pk, ind=pi, dq=dq_test(r, v))


# ── 후보 VaR ─────────────────────────────────────────────────────────────

def candidates(r: pd.Series) -> pd.DataFrame:
    """HX(재현) · X1 · X2 · X3 의 1일 99% VaR (손실 양수). 인덱스 = backtest_var 와 같은 검정일."""
    r = r.dropna()
    x = r.to_numpy()
    start = GW
    n = len(r) - start
    F, y, f2, fs = risk._har_design(r, None, 1)
    A = np.column_stack([np.ones(len(r)), F[risk.HARX_COLS].to_numpy()])
    ew = risk.ewma_vol(r).to_numpy()
    out = {k: np.empty(n) for k in ("HX", "X1", "X2", "X3")}
    b = b2 = None
    g1 = None
    q = 1 - ALPHA
    for i in range(n):
        t = start + i
        rows = risk._har_rows(t, GW)
        # HX — risk.backtest_var 와 같은 계산
        b, c, sn, z = risk._har_step(A, y, f2, fs, rows, t - 1, 1, None if i % REFIT == 0 else b)
        qz = np.quantile(z, q)
        out["HX"][i] = -qz * sn
        # X1 — 잔차 z(적합 창, 시간순)에 GARCH(1,1): σ_z 다음 값 × 재표준화 잔차 분위수
        zs = pd.Series(z)
        if g1 is None or i % REFIT == 0:
            g1 = risk.garch_fit(zs)
        zc = z - g1.mu
        s2, nxt, _ = risk._filter(zc, g1.omega, g1.alpha, g1.beta, float(zc.var()))
        u = zc / np.sqrt(s2)
        out["X1"][i] = -(g1.mu + np.quantile(u, q) * math.sqrt(nxt)) * sn
        # X2 — 250일 창, 매일 재적합
        rows2 = risk._har_rows(t, 250)
        b2, _, sn2, z2 = risk._har_step(A, y, f2, fs, rows2, t - 1, 1, None)
        out["X2"][i] = -np.quantile(z2, q) * sn2
        # X3 — 분산 반반 혼합. 창의 각 행 s 의 HAR-X σ̂(s→s+1) 와 EWMA σ(s+1, s 까지 자료) 로 잔차를 다시 만든다
        sh2 = c * np.exp(A[rows] @ b)
        se2 = ew[rows + 1] ** 2
        sb = np.sqrt(0.5 * sh2 + 0.5 * se2)
        zb = fs[rows] / sb
        out["X3"][i] = -np.quantile(zb, q) * math.sqrt(0.5 * sn * sn + 0.5 * ew[t] ** 2)
    return pd.DataFrame(out, index=r.index[start:])


def one(job):
    name, group, r = job
    r = r.dropna()
    bt = risk.backtest_var(r, ALPHA, window=250, refit=REFIT, n_sim=0, garch_window=GW)
    C = candidates(r)
    real = bt.realized.to_numpy()
    rec = []
    V = {m: bt.forecasts[m].to_numpy() for m in BASE}
    V.update({k: C[k].to_numpy() for k in C})
    chk = float(np.nanmax(np.abs(V["HX"] - V["HAR-X"])))
    for m in ALL:
        rec.append(dict(series=name, group=group, method=m, **tests(real, V[m])))
    return rec, chk, name


def jobs():
    etf = pd.read_pickle(PEAD / "etf_long.pkl")
    out = []
    spy = etf["SPY"].pct_change().dropna()
    out.append(("SPY 2009–26", "개발", spy.loc["2009-01-01":]))          # 검정 ~2011–
    out.append(("SPY 1998–2010", "시험① SPY 과거", spy.loc[:"2010-12-31"]))
    for t in GROUPS:
        if t == "SPY":
            continue
        out.append((t, "시험② ETF", etf[t].pct_change().dropna()))
    C, _ = pd.read_pickle(PEAD / "px.pkl")
    C = C.loc["2013-06-01":].drop(columns="SPY")
    full = [c for c in C.columns if C[c].notna().all()]
    rng = np.random.default_rng(0)
    for k in range(20):
        pick = list(rng.choice(full, 8, replace=False))
        r = C[pick].pct_change().dropna().mean(axis=1)
        out.append((f"북{k:02d}", "시험③ 8종목 북", r))
    return out


def main():
    RUNS.mkdir(parents=True, exist_ok=True)
    J = jobs()
    with Pool(8) as p:
        res = p.map(one, J)
    rows = [x for rec, _, _ in res for x in rec]
    chk = max(c for _, c, _ in res)
    D = pd.DataFrame(rows)
    D.to_csv(RUNS / "results.csv", index=False)

    lines = []

    def pr(s=""):
        print(s)
        lines.append(s + "\n")

    pr(f"[데이터] 계열 {len(J)}개 · 99% 1일 VaR · 창 {GW}일 · 재적합 {REFIT}일 · 검정 5%")
    pr(f"[점검] HX 재현 = risk.backtest_var HAR-X 와 최대 차 {chk:.2e} (0 이어야 같은 계산)")
    for grp in ["개발", "시험① SPY 과거", "시험② ETF", "시험③ 8종목 북"]:
        G = D[D["group"] == grp]
        ns = G["series"].nunique()
        pr(f"\n[{grp}] 계열 {ns}개 · 검정일 합 {G[G.method == 'HX']['n'].sum():,} · 기대 위반 {G[G.method == 'HX']['n'].sum() * 0.01:.0f}")
        pr(f"  {'':<12}{'위반 합':>8}{'Kupiec 기각':>12}{'독립성 기각':>12}{'DQ 기각':>9}")
        for m in ALL:
            M = G[G.method == m]
            pr(f"  {m:<12}{M['k'].sum():>8}{(M['kup'] < .05).sum():>9}/{ns}{(M['ind'] < .05).sum():>9}/{ns}{(M['dq'] < .05).sum():>6}/{ns}")

    # ── 결정 ───────────────────────────────────────────────────────────
    H = D[D["group"] != "개발"]
    piv = {k: H.pivot(index="series", columns="method", values=k) for k in ("dq", "kup")}
    nH = piv["dq"].shape[0]
    pr(f"\n[결정 규칙]  시험 계열 {nH}개")
    hx_dq, hx_k = int((piv["dq"]["HX"] < .05).sum()), int((piv["kup"]["HX"] < .05).sum())
    pr(f"  HX  DQ 기각 {hx_dq} · Kupiec 기각 {hx_k}")
    win = []
    for m in ("X1", "X2", "X3"):
        a, b = piv["dq"][m] < .05, piv["dq"]["HX"] < .05
        better, worse = int((~a & b).sum()), int((a & ~b).sum())
        ps = binomtest(better, better + worse, 0.5, alternative="greater").pvalue if better + worse else 1.0
        dq_n, k_n = int(a.sum()), int((piv["kup"][m] < .05).sum())
        ok = dq_n < hx_dq and ps < .05 and k_n <= hx_k + 1
        win += [(dq_n, m)] if ok else []
        pr(f"  {m}  DQ 기각 {dq_n} (HX 대비 나음 {better} · 나쁨 {worse}, 부호검정 p {ps:.3f}) · Kupiec 기각 {k_n} → {'통과' if ok else '탈락'}")
    pr(f"  → {'채택: ' + min(win)[1] if win else '통과 없음 — risk-lab 은 그대로'}")
    (RUNS / "summary.txt").write_text("".join(lines))


if __name__ == "__main__":
    main()
