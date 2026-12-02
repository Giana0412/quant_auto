#!/usr/bin/env python3
"""KR-1 — 한국 중소형주에서 고전 가격 신호가 비용 뒤에도 남는가 (설계 고정 2026-12-02, 결과 보기 전).

── 왜 ──────────────────────────────────────────────────────────────────────
미국 대형주(S&P 500)에서 수익 신호 9개 중 8개가 음성이었다(docs/2026-11-signal-validation.ko.md).
"이미 다 훑은 시장이라서"가 가설이라면, 커버리지가 얇은 한국 중소형주에서는 같은 신호가 남아 있어야 한다.
같은 검증 틀(사전 판정 규칙·다중검정 보정·심은 신호 점검)로 묻는다. 데이터는 로그인 없이 되는 것만 쓴다
(가격·상폐 목록; DART·KRX 수급·정확한 시총은 이 연구에 없다).

── 표본 ────────────────────────────────────────────────────────────────────
목록     ml/kr/runs/listing/20261130_d2e7c2f6ee.parquet (FDR 2026-11-30 스냅샷 고정 — 그 뒤 FDR 목록 엔드포인트 404).
         보통주·스팩 제외, 현재 상장 + 2014-09-01 이후 폐지.
가격     FDR(네이버) 수정주가 2014-01-01 ~ 2026-11-30. 🔴 네이버는 종목당 ~3,000 세션만 준다 → 사실상 2014-09 부터.
달력     KOSPI 지수(KS11) 거래일.
결정일   월 마지막 거래일, 2015-12 ~ 2026-10 (131회). 보유 = 다음 거래일 ~ 다음 결정일(마지막은 2026-11-30).

── 적격 (결정일 t 기준, 전부 t 까지 정보) ────────────────────────────────────
· t 에 가격이 있고 첫 가격일부터 252 세션 이상 지남 (상장일 = 첫 가격일; 오래된 종목은 2014-09 로 잘림 → 2015-09 부터 적격)
· t 에 거래됨(volume > 0), 직전 60 세션 중 거래일 비율 ≥ 80%, 종가 ≥ 1,000원
· 시총 근사(종가 × 기준 주식수) 순위 101~1000위 — 순위는 t 에 가격이 있는 전 종목 중에서 매긴다(데이터 층 기본값).
  🔴 기준 주식수는 한 시점 값(현재 상장 = 지금, 폐지 = 폐지 때)이라 약한 미래 정보다. 크기 자체는 신호로 쓰지 않는다.

── 신호 5개 (고정, 하이퍼파라미터 조정 없음) ──────────────────────────────────
REV     단기 반전      −(C_t / C_{t−21} − 1)                         (Jegadeesh 1990)
MOM     모멘텀 12-1    C_{t−21} / C_{t−252} − 1                       (Jegadeesh–Titman 1993)
LOWVOL  저변동성       −std(r_{t−59..t})                              (Ang et al. 2006)
HIGH52  52주 고가 근접  C_t / max(C_{t−251..t})                        (George–Hwang 2004)
ILLIQ   비유동성        mean(|r| / 거래대금) over 직전 60 세션의 거래일   (Amihud 2002) — 높을수록 매수

── 포트폴리오·비용 ──────────────────────────────────────────────────────────
· 롱온리 상위 5분위 동일가중 vs **적격 전체 동일가중(EW)**. 🔴 공매도는 2023-11 ~ 2025-03 전면 금지였고 개인·중소형은
  사실상 어렵다 → 1차 지표는 롱온리 초과수익이다. Q5−Q1 롱숏은 서술용(총수익).
· 월중 표류, 결정일 종가 체결. 비용(포트폴리오와 EW 모두): 매수·매도 각각 10bp(수수료+충격) + 매도분에 거래세
  (거래세+농특세 합계, 근사): ~2019-06-02 0.30% · ~2020 0.25% · 2021–22 0.23% · 2023 0.20% · 2024 0.18% · 2025 0.15% ·
  2026 0.20%(2025 세법 개정 반영 가정). 첫 진입은 현금에서(매수만). 보유 구간 첫날 수익에서 뺀다.
· 보유 중 가격이 끊긴 종목(상폐·장기정지)의 이후 수익은 0(그 가치로 현금 보유). 민감도: 합병·이전상장 외 사유로 폐지된
  종목은 마지막 가격 다음 날 −100%.

── 판정 (사전 규칙) ────────────────────────────────────────────────────────
1차      월간 순초과수익 (Q5_net − EW_net) 평균, Newey–West t (Bartlett, lag = floor(4(n/100)^(2/9))).
통과     Holm 보정 p < 0.05 (5개 신호 한 가족, 양측) **그리고** 두 하위 구간(결정 2015-12 ~ 2020-12 / 2021-01 ~ 2026-10)
         평균 순초과수익이 모두 양수 **그리고** 상폐 −100% 민감도에서도 평균이 양수.
점검     심은 신호: 다음 달 수익을 점수로 넣으면 크게 이겨야 정상. 미래 차단: t 뒤 가격을 바꿔도 t 신호 불변(테스트).
장부     research.registry, study = "kr-anomalies", 신호마다 한 줄(1차 설정). 결과를 본 뒤 신호·파라미터를 바꾸면 새 연구로 적는다.

── 사전 기대 ────────────────────────────────────────────────────────────────
한국 문헌은 단기 반전이 강하고 12-1 모멘텀은 약하거나 없다고 보고해 왔다. 비유동성·저변동성 프리미엄은 중소형에서 더 크다는 보고가 있다.
다만 한국 거래세(왕복 ~0.4~0.5%)가 미국보다 무겁다 → 교체율이 높은 REV 는 총수익이 커도 순수익에서 사라질 가능성이 크다.
내 예상: 통과 0~1개(ILLIQ 또는 LOWVOL 이 후보), REV 는 총 양수·순 음수.

실행 (ml/ 에서):  ../ml/headline-sentiment/.venv/bin/python -m kr.anomalies          # → kr/runs/anomalies.txt
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from kr import loader as L

STUDY = "kr-anomalies"
LISTING = "listing/20261130_d2e7c2f6ee.parquet"
START, END = "2014-01-01", "2026-11-30"
FIRST_DEC, LAST_DEC = "2015-12-01", "2026-10-31"
SPLIT = "2021-01-01"
BAND = (101, 1000)
MIN_PRICE, MIN_HIST, MIN_TRADED = 1000, 252, 0.8
N_Q, BPS = 5, 10.0
SIGNALS = ["REV", "MOM", "LOWVOL", "HIGH52", "ILLIQ"]
_MERGER = ("합병", "이전상장", "지주회사", "포괄적")
TAX = [("2019-06-03", 0.0030), ("2021-01-01", 0.0025), ("2023-01-01", 0.0023), ("2024-01-01", 0.0020),
       ("2025-01-01", 0.0018), ("2026-01-01", 0.0015)]      # (이 날짜 전까지, 세율), 이후 0.20%
TAX_AFTER = 0.0020


def sell_tax(d) -> float:
    d = pd.Timestamp(d)
    for until, r in TAX:
        if d < pd.Timestamp(until):
            return r
    return TAX_AFTER


# ── 데이터 ──────────────────────────────────────────────────────────────

def events() -> pd.DataFrame:
    ev = pd.read_parquet(L.RUNS / LISTING)
    return ev[~ev["is_spac"] & (ev["delist_date"].isna() | (ev["delist_date"] >= "2014-09-01"))].reset_index(drop=True)


def build(verbose: bool = True, start=START, end=END, cal=None, load=None) -> dict:
    """세션 × 종목 행렬. C = 종가(생애 안 ffill, 밖 NaN), V = 거래량, T = 거래 여부, R = 일간수익(생애 밖 NaN).
    start·end·cal·load 는 전진 추적(kr.ear_live)용 — 기본값이 KR-1·KR-2 표본이다."""
    t0 = time.time()
    ev = events()
    if cal is None:
        cal = L.load_index("KOSPI", start, end).index
    cal = cal[(cal >= start) & (cal <= end)]
    load = load or (lambda c: L.load_prices(c, start, end))
    C, V = {}, {}
    for c in ev["code"]:
        p = load(c)
        if p is None or len(p) == 0:
            continue
        p = p[~p.index.duplicated()]
        C[c] = p["close"].astype(float).where(p["close"] > 0)
        V[c] = p["volume"].astype(float)
    C = pd.DataFrame(C).reindex(cal)
    V = pd.DataFrame(V).reindex(cal).fillna(0.0)
    first = C.apply(pd.Series.first_valid_index)
    last = C.apply(pd.Series.last_valid_index)
    pos = np.arange(len(cal))[:, None]
    fi = cal.get_indexer(pd.DatetimeIndex(first.values))
    la = cal.get_indexer(pd.DatetimeIndex(last.values))
    life = (pos >= fi[None, :]) & (pos <= la[None, :])
    C = C.ffill().where(life)
    V = V.where(life)
    T = (V > 0) & life
    R = C.pct_change(fill_method=None)
    ev = ev.set_index("code").reindex(C.columns)
    out = dict(C=C, V=V, T=T, R=R, life=life, fi=fi, la=la, cal=cal, ev=ev,
               shares=ev["shares_ref"].astype(float).to_numpy())
    if verbose:
        print(f"  build: 세션 {len(cal):,} · 종목 {C.shape[1]:,} (폐지 {ev['delist_date'].notna().sum()}) · "
              f"|r|>35% 일 {int((R.abs() > 0.35).sum().sum())} · {time.time() - t0:.0f}초", flush=True)
    return out


def decision_idx(cal: pd.DatetimeIndex) -> np.ndarray:
    s = pd.Series(np.arange(len(cal)), index=cal)
    me = s.groupby([cal.year, cal.month]).max().to_numpy()
    d = cal[me]
    return me[(d >= FIRST_DEC) & (d <= LAST_DEC)]


def signals_at(C: np.ndarray, R: np.ndarray, VT: np.ndarray, Tr: np.ndarray, t: int) -> dict:
    """결정일 t 의 신호 5개 (전 종목 벡터). 🔴 행 t 까지만 읽는다."""
    with np.errstate(all="ignore"):
        c = C[t]
        out = {
            "REV": -(c / C[t - 21] - 1),
            "MOM": C[t - 21] / C[t - 252] - 1,
            "LOWVOL": -np.nanstd(R[t - 59:t + 1], axis=0, ddof=1),
            "HIGH52": c / np.nanmax(C[t - 251:t + 1], axis=0),
        }
        a = np.abs(R[t - 59:t + 1]) / VT[t - 59:t + 1]
        a = np.where(Tr[t - 59:t + 1] & np.isfinite(a), a, np.nan)
        out["ILLIQ"] = np.nanmean(a, axis=0) * 1e9
    return out


def eligible_at(D: dict, C: np.ndarray, Tr: np.ndarray, t: int) -> np.ndarray:
    c = C[t]
    ok = np.isfinite(c) & (t - D["fi"] >= MIN_HIST) & Tr[t] & (c >= MIN_PRICE)
    ok &= Tr[t - 59:t + 1].mean(axis=0) >= MIN_TRADED
    cap = c * D["shares"]
    has = np.isfinite(cap)
    rank = np.full(len(c), np.inf)
    order = np.argsort(-np.where(has, cap, -np.inf), kind="stable")
    rank[order[:has.sum()]] = np.arange(1, has.sum() + 1)
    return ok & (rank >= BAND[0]) & (rank <= BAND[1])


def top_q(sig: np.ndarray, ok: np.ndarray, q: int = N_Q, top: bool = True) -> np.ndarray:
    m = ok & np.isfinite(sig)
    w = np.zeros(len(sig))
    idx = np.flatnonzero(m)
    if len(idx) < q:
        return w
    r = pd.Series(sig[idx]).rank(method="first").to_numpy()
    k = len(idx) // q
    pick = idx[r > len(idx) - k] if top else idx[r <= k]
    w[pick] = 1.0 / len(pick)
    return w


def simulate(R: np.ndarray, t_idx, W, end_idx: int, dates, bps: float = BPS, tax=sell_tax):
    """월 재조정 + 표류. 반환: 구간별 (총수익, 순수익, 매수합, 매도합). NaN 수익 = 0(현금으로 보유)."""
    n = R.shape[1]
    w = np.zeros(n)
    rows = []
    bounds = list(t_idx[1:]) + [end_idx]
    for k, (t0, t1) in enumerate(zip(t_idx, bounds)):
        wt = np.asarray(W[k], float)
        dw = wt - w
        buy, sell = float(dw[dw > 0].sum()), float(-dw[dw < 0].sum())
        cost = bps / 1e4 * (buy + sell) + tax(dates[t0]) * sell
        w = wt.copy()
        g = 1.0
        for d in range(t0 + 1, t1 + 1):
            r = np.nan_to_num(R[d], nan=0.0)
            rp = float(w @ r)
            g *= 1 + rp
            w = w * (1 + r) / (1 + rp) if rp > -1 else np.zeros(n)
        rows.append((g - 1, (1 - cost) * g - 1, buy, sell))
    return np.array(rows)


def nw_t(x) -> tuple[float, float]:
    from research import evaluate
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    se = np.sqrt(evaluate.lrv(x) / len(x))
    t = x.mean() / se if se > 0 else np.nan
    return float(t), evaluate._p_norm(t)


# ── 실행 ────────────────────────────────────────────────────────────────

def run(verbose: bool = True) -> str:
    from research import registry
    lines = []

    def say(s=""):
        print(s, flush=True)
        lines.append(s)

    D = build(verbose)
    C, R, Tr = D["C"].to_numpy(), D["R"].to_numpy(), D["T"].to_numpy()
    VT = (D["C"] * D["V"]).to_numpy()
    cal = D["cal"]
    tix = decision_idx(cal)
    end_idx = len(cal) - 1
    dec = cal[tix]
    # 상폐 −100% 민감도용 수익 행렬
    R_dl = R.copy()
    ev = D["ev"]
    bad = ev["delist_date"].notna() & ~ev["delist_reason"].fillna("").str.contains("|".join(_MERGER))
    for j in np.flatnonzero(bad.to_numpy()):
        if D["la"][j] + 1 <= end_idx:
            R_dl[D["la"][j] + 1, j] = -1.0
    W = {s: [] for s in SIGNALS}
    W_low = {s: [] for s in SIGNALS}
    W["EW"], W["PLANT"] = [], []
    n_ok, n_dl = [], 0
    nxt = list(tix[1:]) + [end_idx]
    for k, t in enumerate(tix):
        ok = eligible_at(D, C, Tr, t)
        n_ok.append(int(ok.sum()))
        S = signals_at(C, R, VT, Tr, t)
        for s in SIGNALS:
            W[s].append(top_q(S[s], ok))
            W_low[s].append(top_q(S[s], ok, top=False))
        W["EW"].append(ok / ok.sum())
        with np.errstate(all="ignore"):
            fut = np.nan_to_num(np.prod(1 + np.nan_to_num(R[t + 1:nxt[k] + 1]), axis=0) - 1, nan=-np.inf)
        W["PLANT"].append(top_q(np.where(np.isfinite(C[t]), fut, np.nan), ok))     # 🔴 일부러 미래 정보
        n_dl += int((ok & bad.to_numpy() & (D["la"] < nxt[k])).sum())
    res = {k: simulate(R, tix, v, end_idx, cal) for k, v in W.items()}
    res_dl = {k: simulate(R_dl, tix, v, end_idx, cal) for k in ["EW"] + SIGNALS for v in [W[k]]}
    low = {s: simulate(R, tix, W_low[s], end_idx, cal) for s in SIGNALS}
    first_half = dec < pd.Timestamp(SPLIT)

    say(f"KR-1 한국 중소형주 고전 신호 — {pd.Timestamp.now():%Y-%m-%d %H:%M}")
    say(f"결정 {len(tix)}회 {dec[0]:%Y-%m} ~ {dec[-1]:%Y-%m} · 적격 평균 {np.mean(n_ok):.0f} (최소 {min(n_ok)}, 최대 {max(n_ok)}) · "
        f"종목 {C.shape[1]:,} · 보유 중 폐지(비합병) 종목-월 {n_dl}")
    ew = res["EW"]
    say(f"EW(적격 전체) 월 순수익 평균 {ew[:, 1].mean():+.2%} · 총 {ew[:, 0].mean():+.2%} · 월 교체(편도) {ew[:, 3].mean():.1%}")
    pl = res["PLANT"][:, 1] - ew[:, 1]
    say(f"심은 신호(다음 달 수익 상위 5분위): 월 순초과 {pl.mean():+.1%} (t {nw_t(pl)[0]:+.1f}) — 크게 양수여야 정상")
    say()
    say(f"{'신호':<8} {'순초과/월':>9} {'NW t':>6} {'p':>7} {'Holm':>7} {'전반':>7} {'후반':>7} {'상폐-100%':>9} "
        f"{'총초과':>7} {'교체':>6} {'Q5−Q1 총':>9} {'t':>5}  판정")
    rows = []
    for s in SIGNALS:
        x = res[s][:, 1] - ew[:, 1]
        t_, p_ = nw_t(x)
        xd = res_dl[s][:, 1] - res_dl["EW"][:, 1]
        ls = res[s][:, 0] - low[s][:, 0]
        rows.append(dict(signal=s, ex=x.mean(), t=t_, p=p_, h1=x[first_half].mean(), h2=x[~first_half].mean(),
                         ex_dl=xd.mean(), gross_ex=(res[s][:, 0] - ew[:, 0]).mean(), turn=res[s][:, 3].mean(),
                         ls=ls.mean(), ls_t=nw_t(ls)[0], sr_ex=x.mean() / x.std(ddof=1) * np.sqrt(12)))
    T = pd.DataFrame(rows)
    T["holm"] = registry.holm(T["p"].to_numpy())
    T["pass"] = (T["holm"] < 0.05) & (T["h1"] > 0) & (T["h2"] > 0) & (T["ex_dl"] > 0)
    for _, r in T.iterrows():
        say(f"{r.signal:<8} {r.ex:+9.2%} {r.t:+6.2f} {r.p:7.3f} {r.holm:7.3f} {r.h1:+7.2%} {r.h2:+7.2%} {r.ex_dl:+9.2%} "
            f"{r.gross_ex:+7.2%} {r.turn:6.1%} {r.ls:+9.2%} {r.ls_t:+5.1f}  {'통과' if r['pass'] else '탈락'}")
        registry.log(STUDY, r.signal, dict(band=BAND, q=N_Q, bps=BPS, tax="schedule", min_price=MIN_PRICE,
                                           first=FIRST_DEC, last=LAST_DEC, listing=LISTING),
                     dict(ex_net_m=r.ex, t=r.t, p=r.p, holm=r.holm, h1=r.h1, h2=r.h2, ex_dl=r.ex_dl,
                          gross_ex=r.gross_ex, turn=r.turn, ls_gross=r.ls, n=len(tix), passed=bool(r["pass"])))
    say()
    say("순초과/월 = (Q5 순 − EW 순) 월평균. 전반 = 결정 2015-12~2020-12, 후반 = 2021-01~2026-10. 교체 = 월 매도(편도) 비율.")
    say("Q5−Q1 총 = 롱숏 총수익(비용 전, 서술용 — 공매도 제약). 판정 = Holm p<0.05 ∧ 두 구간 양수 ∧ 상폐 −100% 에서도 양수.")
    say(f"장부 시도 수 N = {registry.n_trials(STUDY)} (study={STUDY})")
    txt = "\n".join(lines)
    (L.RUNS / "anomalies.txt").write_text(txt + "\n")
    T.to_csv(L.RUNS / "anomalies.csv", index=False)
    return txt


def main(argv=None):
    argparse.ArgumentParser().parse_args(argv)
    run()


if __name__ == "__main__":
    main()
