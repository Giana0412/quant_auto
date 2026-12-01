#!/usr/bin/env python3
"""위험 기반 비중 — 위험 예측으로 가중하면 동일가중(EW)을 비용 뒤 위험조정 기준으로 넘는가.

── 왜 ──────────────────────────────────────────────────────────────────────
2026-11 검증에서 수익 신호는 거의 다 음성이었고 모델 북은 EW 가 됐다. 양성은 변동성 예측(KAN-24)뿐.
수익을 맞히지 않고 위험만 맞혀 **비중**을 정하면 EW 보다 샤프가 높은가. 설계는 `STUDIES.md` 의
"위험 기반 비중" 절에 실행 전에 고정했다 — 이 파일은 그 설계의 구현이다(후보·파라미터를 바꾸지 않는다).

── 정의 ────────────────────────────────────────────────────────────────────
결정일      월말 세션 t, 2017-01-31 … 2026-09-30 (117회). 보유 = t+1 … 다음 월말. 비중은 t 종가까지의 정보만 쓴다.
적격 종목   t 에 편입 ∧ 직전 252 일간수익이 전부 유한 ∧ KAN-24 HAR h=22 표본외 예측이 유한. 모든 후보가 같은 집합.
후보        EW · IV-RV(1/σ252) · IV-HAR(1/√HAR 분산예측) · MV-LW(롱온리 최소분산, LW, 상한 5%) · HRP(LW) · ERC(LW)
수익        일간 단순수익, 월중 비중 표류, 가격이 끊긴 종목 수익 0(README 한계).
비용        편도 c bp × Σ|Δw| (Δw = 새 목표 − 표류한 직전 비중). 갈아탄 다음 첫 보유일 수익에서 뺀다.
1차 지표    일간 순수익(10bp) 연율 샤프(rf=0)의 EW 대비 차. 짝지은 원형 블록 부트스트랩(블록 21, B=10,000, 시드 17), Holm.

── 한계 ──────────────────────────────────────────────────────────────────
· rf=0 은 저변동 후보에 유리한 쪽. 상장폐지 손실 없음. 시장충격·차입비 없음. 생존편향은 README 그대로.
· HAR 예측은 KAN-24 캐시(`runs/vol/pred_HAR_h22.npz`)를 그대로 읽는다(새로 학습하지 않는다).

실행 (ml/ 에서):
  ../headline-sentiment/.venv/bin/python -m research.riskport          # 전체 구간, 장부 `riskport` 에 기록
  ../headline-sentiment/.venv/bin/python -m research.riskport --dev    # 2017 만(디버깅), 장부 `riskport-dev`
"""
from __future__ import annotations

import os

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_k, "4")

import sys
import time
import warnings

import numpy as np
import pandas as pd

from . import panel, registry

STUDY = "riskport"
LOOKBACK = 252
COST_BPS = (0, 10, 25)
PRIMARY_BPS = 10
MAX_W = 0.05
BLOCK, B_BOOT, SEED = 21, 10_000, 17
FIRST_DECISION, LAST_DECISION = "2017-01-01", "2026-09-30"
CANDS = ["EW", "IV-RV", "IV-HAR", "MV-LW", "HRP", "ERC"]
OUT = panel.RUNS / "riskport"


# ── 순수 함수 (테스트 대상) ─────────────────────────────────────────────────

def lookback(R: np.ndarray, t: int, L: int = LOOKBACK) -> np.ndarray:
    """t 종가까지 L 세션 수익 R[t-L+1 … t] (t 이후 행은 절대 안 본다)."""
    if t - L + 1 < 0:
        raise ValueError("lookback 이 데이터 시작 앞이다")
    return R[t - L + 1: t + 1]


def inv_vol(scale: np.ndarray) -> np.ndarray:
    """w ∝ 1/scale (scale = σ 또는 √분산 예측), 합 1."""
    s = np.asarray(scale, float)
    if not (np.isfinite(s).all() and (s > 0).all()):
        raise ValueError("scale 은 유한한 양수여야 한다")
    w = 1.0 / s
    return w / w.sum()


def optimize(name: str, X: np.ndarray) -> np.ndarray:
    """skfolio 로 비중. X = (252, n) 일간수익. MV-LW · HRP · ERC 모두 같은 Ledoit–Wolf 공분산."""
    from skfolio import RiskMeasure
    from skfolio.moments import LedoitWolf
    from skfolio.optimization import HierarchicalRiskParity, MeanRisk, ObjectiveFunction, RiskBudgeting
    from skfolio.prior import EmpiricalPrior

    prior = EmpiricalPrior(covariance_estimator=LedoitWolf())
    if name == "MV-LW":
        m = MeanRisk(objective_function=ObjectiveFunction.MINIMIZE_RISK, risk_measure=RiskMeasure.VARIANCE,
                     min_weights=0.0, max_weights=MAX_W, prior_estimator=prior)
    elif name == "HRP":
        m = HierarchicalRiskParity(risk_measure=RiskMeasure.VARIANCE, prior_estimator=prior)
    elif name == "ERC":
        m = RiskBudgeting(risk_measure=RiskMeasure.VARIANCE, risk_budget=None, prior_estimator=prior)
    else:
        raise ValueError(name)
    m.fit(X)
    w = np.asarray(m.weights_, float)
    if not (np.isfinite(w).all() and abs(w.sum() - 1) < 1e-6 and w.min() > -1e-9):
        raise RuntimeError(f"{name}: 비정상 비중")
    w = np.clip(w, 0, None)
    return w / w.sum()


def simulate(R: np.ndarray, t_idx: list[int], W: list[np.ndarray], end_idx: int):
    """월 재조정 + 월중 표류. R = (세션, 종목) 일간수익(NaN → 0), W[k] = 전체 종목 길이 비중(t_idx[k] 종가에 체결).
    보유 구간 k = t_idx[k]+1 … (t_idx[k+1] 또는 end_idx).
    반환: gross(일간 총수익, 첫 보유일부터), first(구간 첫날의 gross 위치), turn(Σ|Δw|, 구간별), w_hold(구간 첫날 직전 비중 목록 아님: 새 비중)."""
    n = R.shape[1]
    w = np.zeros(n)
    gross, first, turn = [], [], []
    bounds = list(t_idx[1:]) + [end_idx]
    for k, (t0, t1) in enumerate(zip(t_idx, bounds)):
        wt = np.asarray(W[k], float)
        turn.append(float(np.abs(wt - w).sum()))
        w = wt.copy()
        first.append(len(gross))
        for d in range(t0 + 1, t1 + 1):
            r = np.nan_to_num(R[d], nan=0.0)
            rp = float(w @ r)
            gross.append(rp)
            w = w * (1 + r) / (1 + rp)
    return np.array(gross), np.array(first), np.array(turn)


def net_returns(gross: np.ndarray, first: np.ndarray, turn: np.ndarray, bps: float) -> np.ndarray:
    """총수익 − 편도 bps × Σ|Δw| (구간 첫 보유일에서 뺀다)."""
    net = gross.copy()
    net[first] -= bps / 1e4 * turn
    return net


def sharpe(x: np.ndarray, ppy: int = 252) -> float:
    s = np.std(x, ddof=1)
    return float(np.mean(x) / s * np.sqrt(ppy)) if s > 0 else np.nan


def boot_sr_diff(a: np.ndarray, b: np.ndarray, block: int = BLOCK, B: int = B_BOOT, seed: int = SEED,
                 ppy: int = 252) -> dict:
    """짝지은 원형 블록 부트스트랩: ΔSR = SR(a) − SR(b). p = P(|ΔSR* − ΔSR| ≥ |ΔSR|) (양측), 95% 백분위 구간."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    T = len(a)
    assert len(b) == T
    rng = np.random.default_rng(seed)
    nb = int(np.ceil(T / block))
    obs = sharpe(a, ppy) - sharpe(b, ppy)
    d = np.empty(B)
    step = 500
    for s in range(0, B, step):
        m = min(step, B - s)
        st = rng.integers(0, T, size=(m, nb))
        ix = ((st[:, :, None] + np.arange(block)[None, None, :]) % T).reshape(m, -1)[:, :T]
        A, Bb = a[ix], b[ix]
        d[s:s + m] = (A.mean(1) / A.std(1, ddof=1) - Bb.mean(1) / Bb.std(1, ddof=1)) * np.sqrt(ppy)
    p = float(np.mean(np.abs(d - obs) >= abs(obs)))
    lo, hi = np.percentile(d, [2.5, 97.5])
    return dict(dsr=obs, p=max(p, 1.0 / B), lo=float(lo), hi=float(hi), se=float(d.std()))


def max_drawdown(x: np.ndarray) -> float:
    c = np.cumprod(1 + x)
    return float((c / np.maximum.accumulate(c) - 1).min())


# ── 자료 ────────────────────────────────────────────────────────────────────

def har_wide(decisions: pd.DatetimeIndex) -> pd.DataFrame:
    """KAN-24 HAR h=22 분산 예측 (결정일 × 티커). vol.build() 와 같은 행 필터·순서로 맞춘다."""
    from . import vol  # noqa: F401  (모델 정의가 같은 저장소 것임을 보장 — 상수만 쓴다)
    P = panel.daily_panel(horizons=(1, 5, 22))
    P = P[np.isfinite(P[["abs_r", "rv_5", "rv_22", "rv_66"]]).all(axis=1)].reset_index(drop=True)
    z = np.load(vol.OUT / "pred_HAR_h22.npz")
    pv = z["pv"]
    assert len(pv) == len(P), f"HAR 캐시({len(pv)})와 일간 패널({len(P)}) 행 수가 다르다"
    m = P["date"].isin(decisions).to_numpy() & np.isfinite(pv)
    df = pd.DataFrame({"date": P["date"].to_numpy()[m], "ticker": P["ticker"].to_numpy()[m], "pv": pv[m]})
    return df.pivot(index="date", columns="ticker", values="pv")


def metrics(net: dict, gross_first: np.ndarray, turn: np.ndarray, ew: np.ndarray, dates: pd.DatetimeIndex,
            wstats: dict) -> dict:
    x = net[PRIMARY_BPS]
    out = {}
    for c in COST_BPS:
        out[f"net_c{c}_sr"] = sharpe(net[c])
    n = len(x)
    out["net_c10_n"] = n
    out["net_c10_srpp"] = float(x.mean() / x.std(ddof=1))
    out["net_c10_skew"] = float(pd.Series(x).skew())
    out["net_c10_kurt"] = float(pd.Series(x).kurt() + 3)
    out["cagr"] = float(np.prod(1 + x) ** (252 / n) - 1)
    out["vol"] = float(x.std(ddof=1) * np.sqrt(252))
    out["mdd"] = max_drawdown(x)
    out["turnover"] = float(0.5 * turn[1:].mean())              # 월평균 편도 교체율 (첫 진입 제외)
    e = ew
    out["beta_ew"] = float(np.cov(x, e, ddof=1)[0, 1] / e.var(ddof=1))
    out["vol_ratio"] = float(x.std(ddof=1) / e.std(ddof=1))
    act = x - e
    out["act_c10_n"] = n
    out["act_c10_srpp"] = float(act.mean() / act.std(ddof=1))
    out["act_c10_skew"] = float(pd.Series(act).skew())
    out["act_c10_kurt"] = float(pd.Series(act).kurt() + 3)
    out["act_ann"] = float(act.mean() * 252)
    for nm, sl in (("h1", dates < "2022-01-01"), ("h2", dates >= "2022-01-01")):
        out[f"sr_{nm}"] = sharpe(x[sl])
    out.update(wstats)
    return out


# ── 실행 ────────────────────────────────────────────────────────────────────

def run(dev: bool = False) -> dict:
    t0 = time.time()
    study = STUDY + ("-dev" if dev else "")
    last = "2017-12-31" if dev else LAST_DECISION
    raw = panel.load_raw()
    C = raw.C
    sessions = raw.sessions
    R = C.pct_change(fill_method=None)
    Ra = R.to_numpy("float64")
    tick = np.array(C.columns)
    M = panel.member_mask(raw).to_numpy()
    fin = np.isfinite(Ra)
    cs = np.cumsum(fin, axis=0)
    cnt = cs.copy()
    cnt[LOOKBACK:] = cs[LOOKBACK:] - cs[:-LOOKBACK]
    full = cnt >= LOOKBACK
    full[:LOOKBACK] = False

    me = panel.month_ends(sessions)
    me = me[me >= FIRST_DECISION]
    dec = me[me <= last]
    end_date = me[me > last][0]          # 마지막 결정일의 보유 끝 = 그 다음 월말
    t_idx = [int(sessions.get_loc(d)) for d in dec]
    end_idx = int(sessions.get_loc(end_date))
    print(f"결정일 {len(dec)}회 {dec[0].date()}…{dec[-1].date()} · 보유 끝 {end_date.date()}", flush=True)

    H = har_wide(dec)
    print(f"  HAR 예측 {H.shape} ({time.time() - t0:.0f}초)", flush=True)

    W = {k: [] for k in CANDS + ["EW-all"]}
    n_elig, n_mem, fails = [], [], {k: 0 for k in ("MV-LW", "HRP", "ERC")}
    for k, (d, t) in enumerate(zip(dec, t_idx)):
        hv = H.loc[d].reindex(tick).to_numpy() if d in H.index else np.full(len(tick), np.nan)
        elig = M[t] & full[t] & np.isfinite(hv) & (hv > 0)
        mem = M[t] & np.isfinite(C.to_numpy()[t])
        ix = np.flatnonzero(elig)
        n_elig.append(len(ix)); n_mem.append(int(mem.sum()))
        X = lookback(Ra, t)[:, ix]
        sig = X.std(axis=0, ddof=1)
        full_w = lambda v: np.bincount(ix, weights=v, minlength=len(tick))
        W["EW"].append(full_w(np.full(len(ix), 1 / len(ix))))
        w_rv = inv_vol(sig)
        W["IV-RV"].append(full_w(w_rv))
        W["IV-HAR"].append(full_w(inv_vol(np.sqrt(hv[ix]))))
        for nm in ("MV-LW", "HRP", "ERC"):
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    w = optimize(nm, X)
            except Exception as e:  # noqa: BLE001 — 설계: 실패하면 IV-RV 로 대체하고 센다
                print(f"  {d.date()} {nm} 실패 → IV-RV: {e}", flush=True)
                fails[nm] += 1
                w = w_rv
            W[nm].append(full_w(w))
        mi = np.flatnonzero(mem)
        W["EW-all"].append(np.bincount(mi, minlength=len(tick)) / len(mi))
        if k % 12 == 0:
            print(f"  {d.date()} 적격 {len(ix)}/{int(mem.sum())} ({time.time() - t0:.0f}초)", flush=True)

    sim = {}
    for nm, ws in W.items():
        g, first, turn = simulate(Ra, t_idx, ws, end_idx)
        sim[nm] = dict(g=g, first=first, turn=turn, net={c: net_returns(g, first, turn, c) for c in COST_BPS})
    days = sessions[t_idx[0] + 1: end_idx + 1]
    assert len(days) == len(sim["EW"]["g"])
    ew = sim["EW"]["net"][PRIMARY_BPS]

    res, rows = {}, []
    for nm in W:
        ws = np.array(W[nm])
        wstats = dict(max_w=float(ws.max(1).mean()), eff_n=float((1 / (ws ** 2).sum(1)).mean()),
                      n_elig=float(np.mean(n_elig)), n_mem=float(np.mean(n_mem)),
                      fails=int(fails.get(nm, 0)))
        m = metrics(sim[nm]["net"], sim[nm]["first"], sim[nm]["turn"], ew, days, wstats)
        if nm not in ("EW", "EW-all"):
            b = boot_sr_diff(sim[nm]["net"][PRIMARY_BPS], ew)
            m.update(dsr_diff=b["dsr"], p_boot=b["p"], ci_lo=b["lo"], ci_hi=b["hi"], se_diff=b["se"])
        res[nm] = m
    fam = [nm for nm in CANDS if nm != "EW"]
    ph = registry.holm([res[nm]["p_boot"] for nm in fam])
    for nm, p in zip(fam, ph):
        res[nm]["p_holm"] = float(p)
    for nm in W:
        registry.log(study, nm, dict(lookback=LOOKBACK, cost_bps=PRIMARY_BPS, max_w=MAX_W, block=BLOCK, B=B_BOOT,
                                     seed=SEED, first=str(dec[0].date()), last=str(dec[-1].date()),
                                     cov="LedoitWolf" if nm in ("MV-LW", "HRP", "ERC") else None),
                     res[nm], notes="참고용 기준(편입 전체 EW)" if nm == "EW-all" else None)
    pd.DataFrame({nm: sim[nm]["net"][PRIMARY_BPS] for nm in W}, index=days).to_parquet(
        (OUT.mkdir(parents=True, exist_ok=True) or OUT) / f"returns_{study}.parquet")
    txt = report(res, study, len(dec), len(days))
    (panel.RUNS / f"{study}.txt").write_text(txt + "\n")
    print(txt)
    print(f"\n→ {panel.RUNS / (study + '.txt')} ({time.time() - t0:.0f}초)")
    return res


def report(res: dict, study: str, n_dec: int, n_days: int) -> str:
    L = []
    L.append(f"# {study} — 결정 {n_dec}회 · 보유일 {n_days:,}일 · 비용 {PRIMARY_BPS}bp (편도 × Σ|Δw|)")
    L.append("")
    L.append("| 후보 | 샤프 10bp | ΔSR vs EW [95% CI] | p(boot) | Holm | CAGR | 변동성 | 변동성비 | MDD | 교체(월) | β(EW) | 최대비중 | 유효N | 샤프 0bp / 25bp | 샤프 17–21 / 22–26 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for nm, m in res.items():
        d = (f"{m['dsr_diff']:+.2f} [{m['ci_lo']:+.2f}, {m['ci_hi']:+.2f}]" if "dsr_diff" in m else "—")
        p = f"{m['p_boot']:.3f}" if "p_boot" in m else "—"
        h = f"{m['p_holm']:.3f}" if "p_holm" in m else "—"
        L.append(f"| {nm} | {m['net_c10_sr']:.2f} | {d} | {p} | {h} | {m['cagr']:+.1%} | {m['vol']:.1%} | "
                 f"{m['vol_ratio']:.2f} | {m['mdd']:.1%} | {m['turnover']:.1%} | {m['beta_ew']:.2f} | "
                 f"{m['max_w']:.1%} | {m['eff_n']:.0f} | {m['net_c0_sr']:.2f} / {m['net_c25_sr']:.2f} | "
                 f"{m['sr_h1']:.2f} / {m['sr_h2']:.2f} |")
    e = res["EW"]
    L.append("")
    L.append(f"적격 종목 평균 {e['n_elig']:.0f} / 편입 평균 {e['n_mem']:.0f}. 최적화 실패(IV-RV 대체): "
             + ", ".join(f"{k} {res[k]['fails']}" for k in ("MV-LW", "HRP", "ERC")))
    # DSR
    Lg = registry.load(study)
    this = Lg.tail(len(res)).reset_index(drop=True)
    N_s, N_all = registry.n_trials(study), registry.n_trials(None)
    L.append("")
    L.append(f"## Deflated Sharpe (일 단위 SR) — N(장부 `{study}`) = {N_s}, N(장부 전체) = {N_all}")
    L.append("")
    L.append("| 후보 | 순수익 SR(일) | DSR N=연구 | DSR N=전체 | 초과(vs EW) SR(일) | DSR N=연구 | DSR N=전체 |")
    L.append("|---|---|---|---|---|---|---|")
    a1 = registry.deflate(this, "net_c10", n_trials=N_s)
    a2 = registry.deflate(this, "net_c10", n_trials=N_all)
    act = this[this["name"] != "EW"].reset_index(drop=True)
    act = act[act["name"] != "EW-all"].reset_index(drop=True)
    b1 = registry.deflate(act, "act_c10", n_trials=N_s)
    b2 = registry.deflate(act, "act_c10", n_trials=N_all)
    for i, r in a1.iterrows():
        nm = r["name"]
        if nm in set(b1["name"]):
            j = list(b1["name"]).index(nm)
            ex = f"{b1.loc[j, 'act_c10_srpp']:+.4f} | {b1.loc[j, 'act_c10_dsr']:.2f} | {b2.loc[j, 'act_c10_dsr']:.2f}"
        else:
            ex = "— | — | —"
        L.append(f"| {nm} | {r['net_c10_srpp']:+.4f} | {r['net_c10_dsr']:.2f} | {a2.loc[i, 'net_c10_dsr']:.2f} | {ex} |")
    return "\n".join(L)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    run(dev="--dev" in argv)


if __name__ == "__main__":
    main()
