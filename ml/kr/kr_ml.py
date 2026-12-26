#!/usr/bin/env python3
"""KR-ML — 봉인 구간(2004–2014) 한국 중소형주에서 ML 이 다음 달 수익 순위를 비용 뒤에도 맞히나
(설계 고정 2026-12-27, 결과 보기 전).

── 왜 ──────────────────────────────────────────────────────────────────────
미국 대형주 ML(KAN-23, Gu–Kelly–Xiu 소규모 재현)은 음성이었다 — 신호 자체가 거의 없어 비선형 이득을 나눌 게 없었다.
한국 중소형 고전 신호(KR-1, 2015–2026)도 통과 0개, HIGH52 만 경계(Holm p 0.0504)였다. 남은 질문 둘:
(1) 커버리지가 얇고 개인 비중이 큰 2000년대 한국 시장에서는 가격·거래 피처로 만든 ML 순위가 통할까,
(2) KR-1 의 HIGH52 경계 결과가 결과를 본 적 없는 새 자료에서도 나올까(KR-1 이 적어 둔 후속 (b)).
2004–2014 는 이 저장소의 어떤 연구도 수익을 본 적 없는 구간이다(KR-1·2 가격은 2014-09 부터). KRX 가 2026-12-25 부터
통계 화면을 로그인 없이 열어 그 시기 전 종목(폐지 포함) 일별 자료를 받을 수 있게 됐다(kr/krx_daily.py).
🔴 KR-5(같은 구간 EAR 재시험, draft PR #53)와 구간을 공유한다. KR-ML 은 실적 공시를 쓰지 않으므로 같은 가설의 재시험은 아니지만,
이 실행 뒤 이 구간의 월 수익을 본 셈이 된다 — KR-5 는 EAR 한 가지만, 설계를 따로 고정해 시험한다.

── 자료 ────────────────────────────────────────────────────────────────────
일별    KRX 날짜별 전 종목 cap·ohlcv (kr/krx_daily.py, 2002-01-02 ~ 2015-03-31, market=ALL — 그날 상장된 종목 전부라
        폐지 종목이 자연히 들어간다). 수익 = 등락률/100 (KRX 기준가 대비 — 분할·증자 권리락을 반영한 수정 수익).
        수정가격 지수 P = 종목 생애 안에서 (1+r) 누적곱. 원종가 = 종가(최소가격 판정), 시총 = KRX 시가총액(정확, 그날 값).
        생애 = 종목이 처음·마지막으로 표에 나온 거래일 사이. 거래량 0 인 날은 '거래 안 됨'.
시장    결정일마다 pykrx get_market_ticker_list(KOSPI·KOSDAQ) — 그 목록에 있는 종목만(KONEX·ETF·ETN 제외).
보통주  종목코드 끝자리 0 (우선주 제외). 스팩: 이름(pykrx get_market_ticker_name)에 스팩·SPAC·기업인수목적 → 제외(이름을 못 찾으면 포함).
결정일  월 마지막 거래일, 2004-01 ~ 2014-12 (132회). 보유 = 다음 거래일 ~ 다음 결정일(마지막은 2015-01-30).

── 적격 (결정일 t 기준, 전부 t 까지 정보) — KR-1 규칙, 시총만 정확 값 ────────────────────────
· KOSPI·KOSDAQ 보통주·스팩 아님 · 생애 첫날부터 252 세션 이상 · t 에 거래됨 · 직전 60 세션 거래일 ≥ 80% · 원종가 ≥ 1,000원
· KRX 시가총액 순위 101~1000위 (순위는 t 에 시총이 있는 KOSPI·KOSDAQ 보통주 전체 중에서)

── 피처 14개 (고정, t 까지의 일별 자료만) ─────────────────────────────────────
REV1 1개월 수익 P_t/P_{t−21}−1 · MOM3 P_t/P_{t−63}−1 · MOM6_1 P_{t−21}/P_{t−126}−1 · MOM12_1 P_{t−21}/P_{t−252}−1 ·
HIGH52 P_t/max(P_{t−251..t}) · VOL1 std(r, 21) · VOL3 std(r, 63) · MAXRET max(r, 21) · ILLIQ mean(|r|/거래대금, 60 중 거래일)×1e9 ·
TURN1 mean(거래대금/시총, 21) · TURN_CHG TURN1 / mean(거래대금/시총, 252) · SIZE log 시총 · BETA 252일 시장(전 종목 동일가중 일수익)
β (관측 ≥ 120) · LOGPRICE log 원종가.
전처리: 결정일마다 적격 종목 안에서 순위 → [−0.5, 0.5], 결측은 0(가운데).

── 모델·학습 (고정) ─────────────────────────────────────────────────────────
라벨    다음 달 총수익(ret_next)의 결정일 안 순위 → [−0.5, 0.5].
확장창  시험 연도 Y = 2008 … 2014 (결정 84회). Y 의 모델은 결정일이 (Y−1)년 11월 이하인 행으로만 학습한다(라벨이 Y−1 년 말까지
        실현) — 첫 해는 2004-01 ~ 2007-11 (47회). 학습창의 마지막 12 결정월이 검증, 그 앞이 적합.
LGBM    LightGBM regression(l2), num_leaves 15, learning_rate 0.05, min_data_in_leaf 200, feature_fraction 0.8,
        bagging_fraction 0.8 (freq 1), lambda_l2 10, seed 0, num_threads 1, deterministic. 그루 수만 검증 조기 종료
        (최대 2000, 인내 50) 로 고르고 학습창 전체로 그 그루 수(최소 10)로 다시 적합.
Ridge   같은 피처·라벨, 절편 없음(순위가 가운데 맞춤), α ∈ {0.1, 1, 10, 100, 1000} 를 검증 MSE 로 고르고 학습창 전체로 다시 적합.
HIGH52  피처 HIGH52 원값 그대로(학습 없음) — KR-1 후속 (b).

── 포트폴리오·비용 (KR-1 과 같음) ──────────────────────────────────────────────
· 롱온리 상위 5분위 동일가중 vs **적격 전체 동일가중(EW)**. Q5−Q1 롱숏은 서술용(총수익).
· 월중 표류, 결정일 종가 체결. 비용(포트폴리오와 EW 모두): 매수·매도 각 10bp + 매도분 거래세 0.30%(2019-06 전 세율).
  첫 진입은 현금에서(매수만). 월 수익 = 다음 달 일수익 누적곱이라 월 단위 표류 계산이 일 단위와 같다.
· 보유 중 생애가 끝난 종목(폐지·합병)의 이후 수익은 0(그 가치로 현금). 민감도: 보유 월 안에 생애가 끝난 종목은 −100%
  (폐지 사유가 없어 합병까지 포함 — 보수적).

── 판정 (사전 규칙) ────────────────────────────────────────────────────────
1차      월간 순초과수익 (Q5_net − EW_net) 평균, Newey–West t (Bartlett, lag = floor(4(n/100)^(2/9))), 양측 p.
통과     Holm 보정 p < 0.05 (LGBM·Ridge·HIGH52 3개 한 가족) **그리고** 두 하위 구간(결정 2008-01 ~ 2011-12 / 2012-01 ~ 2014-12)
         평균 순초과가 모두 양수 **그리고** 상폐 −100% 민감도에서도 평균이 양수.
서술     예측과 다음 달 수익의 월 순위 IC(평균·NW t), Q5−Q1 총, 월 교체, LGBM−Ridge 순초과 차(NW t) — 판정에 안 쓴다.
점검     심은 신호(다음 달 수익 자체를 점수로) — 크게 이겨야 정상. 미래 차단: t 뒤 자료를 바꿔도 t 피처·적격 불변(테스트).
         확장창: 학습 행의 라벨 기간이 시험 연도 시작 전에 끝나는지(테스트).
장부     research.registry, study = "kr-ml", 3줄(LGBM·Ridge·HIGH52). 판정 실행은 코랩에서 한 번 — 결과 JSON 을 받아 맥에서
         `log` 명령으로 장부에 적는다. 결과를 본 뒤 피처·모델·구간을 바꾸면 새 연구다.

── 사전 기대 ────────────────────────────────────────────────────────────────
KAN-23(미국)·KR-1(한국 2015–26) 모두 음성이었다. 2000년대 한국 중소형은 반전·저변동·비유동성 효과가 더 컸다는 보고가 있고,
84개월이면 월 +0.5% 초과를 기대 t ≈ 1.7 로 본다 — 검정력이 높지 않다. 거래세 0.30% 가 무겁다(교체가 높은 ML 에 불리).
내 예상: 통과 0~1개. LGBM 은 총초과 양수·순초과는 비용에 깎여 경계, Ridge 는 LGBM 과 차이 없음, HIGH52 통과 확률 ~30%.

── 실행 (ml/ 에서) ──────────────────────────────────────────────────────────
  ../ml/headline-sentiment/.venv/bin/python -m kr.kr_ml panel      # 일별 캐시 → kr/runs/kr_ml_panel.parquet (수익 계산 없음, 행 수만)
  (코랩) ml/kr/kr_ml_colab.ipynb 가 드라이브의 패널로 `evaluate` 를 한 번 돌리고 결과 JSON 을 드라이브에 쓴다
  ../ml/headline-sentiment/.venv/bin/python -m kr.kr_ml log <결과.json>   # 장부에 3줄
  (맥에서 직접) ../ml/headline-sentiment/.venv/bin/python -m kr.kr_ml run
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

STUDY = "kr-ml"
FIRST_DEC, LAST_DEC = "2004-01-01", "2014-12-31"
TEST_YEARS = list(range(2008, 2015))
SPLIT = "2012-01-01"
BAND = (101, 1000)
MIN_PRICE, MIN_HIST, MIN_TRADED = 1000, 252, 0.8
N_Q, BPS, TAX = 5, 10.0, 0.0030
VAL_MONTHS = 12
FEATURES = ["REV1", "MOM3", "MOM6_1", "MOM12_1", "HIGH52", "VOL1", "VOL3", "MAXRET", "ILLIQ",
            "TURN1", "TURN_CHG", "SIZE", "BETA", "LOGPRICE"]
MODELS = ["LGBM", "Ridge", "HIGH52"]
LGB_PARAMS = dict(objective="regression", num_leaves=15, learning_rate=0.05, min_data_in_leaf=200,
                  feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, lambda_l2=10.0,
                  seed=0, num_threads=1, deterministic=True, verbose=-1)
RIDGE_ALPHAS = [0.1, 1.0, 10.0, 100.0, 1000.0]
_SPAC = re.compile(r"스팩|SPAC|기업인수목적", re.I)


# ── 통계 (research.evaluate·registry 와 같은 식 — 코랩에서 가볍게 쓰려고 옮김, 테스트가 같음을 확인) ──────

def nw_lag(n: int) -> int:
    return int(math.floor(4 * (n / 100) ** (2 / 9)))


def lrv(x, lag: int | None = None) -> float:
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    n = len(x)
    lag = nw_lag(n) if lag is None else lag
    e = x - x.mean()
    s = e @ e / n
    for k in range(1, lag + 1):
        s += 2 * (1 - k / (lag + 1)) * (e[k:] @ e[:-k]) / n
    return s


def nw_t(x) -> tuple[float, float]:
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    se = math.sqrt(lrv(x) / len(x)) if len(x) > 1 else 0.0
    t = x.mean() / se if se > 0 else float("nan")
    p = math.erfc(abs(t) / math.sqrt(2)) if np.isfinite(t) else float("nan")
    return float(t), float(p)


def holm(p) -> np.ndarray:
    p = np.asarray(p, float)
    out = np.full_like(p, np.nan)
    ok = np.flatnonzero(np.isfinite(p))
    m = len(ok)
    if not m:
        return out
    order = ok[np.argsort(p[ok], kind="stable")]
    adj = np.maximum.accumulate((m - np.arange(m)) * p[order])
    out[order] = np.minimum(adj, 1.0)
    return out


# ── 패널 만들기 (맥, 일별 캐시 필요) ───────────────────────────────────────────

def load_daily(root: Path | None = None) -> dict:
    """krx_daily 캐시 → 세션 × 종목 행렬. 휴장일(파일 없음)은 달력에 없다."""
    from kr.krx_daily import ROOT
    root = Path(root or ROOT)
    files = sorted((root / "ohlcv").glob("*.parquet"))
    cal = pd.DatetimeIndex([pd.Timestamp(p.stem) for p in files])
    o = {pd.Timestamp(p.stem): pd.read_parquet(p) for p in files}
    c = {d: pd.read_parquet(root / "cap" / f"{d:%Y%m%d}.parquet") for d in cal}
    tick = sorted(set().union(*[set(x.index) for x in o.values()]))

    def mat(src, col):
        return pd.DataFrame({d: src[d][col] for d in cal}).T.reindex(columns=tick).reindex(cal)
    close = mat(o, "종가").astype(float)
    ret = mat(o, "등락률").astype(float) / 100.0
    vol = mat(o, "거래량").astype(float)
    val = mat(o, "거래대금").astype(float)
    cap = mat(c, "시가총액").astype(float)
    life_df = close.notna()
    pos = np.arange(len(cal))[:, None]
    fi = np.where(life_df.any(), life_df.to_numpy().argmax(axis=0), len(cal))
    la = np.where(life_df.any(), len(cal) - 1 - life_df.to_numpy()[::-1].argmax(axis=0), -1)
    life = (pos >= fi[None, :]) & (pos <= la[None, :])
    traded = (vol.fillna(0).to_numpy() > 0) & life
    r = np.where(life & (close.fillna(0).to_numpy() > 0), ret.to_numpy(), np.nan)
    r[fi[fi < len(cal)], np.flatnonzero(fi < len(cal))] = np.nan        # 생애 첫날 수익은 모른다
    P = np.exp(np.nancumsum(np.log1p(np.nan_to_num(r, nan=0.0)), axis=0))
    P = np.where(life, P, np.nan)
    return dict(cal=cal, tick=np.array(tick), C=np.where(life, close.to_numpy(), np.nan), R=r, P=P,
                V=np.where(life, val.to_numpy(), np.nan), CAP=np.where(life, cap.to_numpy(), np.nan),
                T=traded, life=life, fi=fi, la=la)


def decision_idx(cal: pd.DatetimeIndex, first=FIRST_DEC, last=LAST_DEC) -> np.ndarray:
    s = pd.Series(np.arange(len(cal)), index=cal)
    me = s.groupby([cal.year, cal.month]).max().to_numpy()
    d = cal[me]
    return me[(d >= pd.Timestamp(first)) & (d <= pd.Timestamp(last))]


def features_at(D: dict, t: int) -> dict:
    """결정일 t 의 피처 14개 (전 종목 벡터). 🔴 행 t 까지만 읽는다."""
    P, R, V, CAP, Tr, C = D["P"], D["R"], D["V"], D["CAP"], D["T"], D["C"]
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)            # 생애 밖 종목의 빈 창 — NaN 이 맞다
        p = P[t]
        turn = V / CAP
        f = {
            "REV1": p / P[t - 21] - 1,
            "MOM3": p / P[t - 63] - 1,
            "MOM6_1": P[t - 21] / P[t - 126] - 1,
            "MOM12_1": P[t - 21] / P[t - 252] - 1,
            "HIGH52": p / np.nanmax(P[t - 251:t + 1], axis=0),
            "VOL1": np.nanstd(R[t - 20:t + 1], axis=0, ddof=1),
            "VOL3": np.nanstd(R[t - 62:t + 1], axis=0, ddof=1),
            "MAXRET": np.nanmax(R[t - 20:t + 1], axis=0),
            "TURN1": np.nanmean(turn[t - 20:t + 1], axis=0),
            "SIZE": np.log(CAP[t]),
            "LOGPRICE": np.log(C[t]),
        }
        f["TURN_CHG"] = f["TURN1"] / np.nanmean(turn[t - 251:t + 1], axis=0)
        a = np.abs(R[t - 59:t + 1]) / V[t - 59:t + 1]
        a = np.where(Tr[t - 59:t + 1] & np.isfinite(a), a, np.nan)
        f["ILLIQ"] = np.nanmean(a, axis=0) * 1e9
        w = R[t - 251:t + 1]
        m = np.nanmean(w, axis=1)                                       # 시장 = 전 종목 동일가중 일수익
        ok = np.isfinite(w) & np.isfinite(m)[:, None]
        n = ok.sum(axis=0)
        mm = np.where(ok, m[:, None], np.nan)
        w = np.where(ok, w, np.nan)
        cov = np.nanmean(w * mm, axis=0) - np.nanmean(w, axis=0) * np.nanmean(mm, axis=0)
        var = np.nanmean(mm ** 2, axis=0) - np.nanmean(mm, axis=0) ** 2
        f["BETA"] = np.where(n >= 120, cov / var, np.nan)
    return {k: np.where(np.isfinite(v), v, np.nan) for k, v in f.items()}


def eligible_at(D: dict, t: int, member: np.ndarray) -> np.ndarray:
    """member = KOSPI·KOSDAQ 보통주·스팩 아님 (t 의 목록 기준)."""
    c, cap = D["C"][t], D["CAP"][t]
    with np.errstate(invalid="ignore"):
        ok = member & np.isfinite(c) & (t - D["fi"] >= MIN_HIST) & D["T"][t] & (c >= MIN_PRICE)
        ok &= D["T"][t - 59:t + 1].mean(axis=0) >= MIN_TRADED
    has = member & np.isfinite(cap) & (cap > 0)
    rank = np.full(len(c), np.inf)
    order = np.argsort(-np.where(has, cap, -np.inf), kind="stable")
    rank[order[:has.sum()]] = np.arange(1, has.sum() + 1)
    return ok & (rank >= BAND[0]) & (rank <= BAND[1])


def next_returns(D: dict, t: int, t_next: int) -> tuple[np.ndarray, np.ndarray]:
    """보유 월 (t, t_next] 총수익. 생애 밖 수익 0(현금). 민감도: 그 월 안에 생애가 끝나면 −100%."""
    r = np.nan_to_num(D["R"][t + 1:t_next + 1], nan=0.0)
    g = np.prod(1 + r, axis=0) - 1
    ended = (D["la"] >= t) & (D["la"] < t_next)
    return g, np.where(ended, -1.0, g)


def members(dates: pd.DatetimeIndex, tick: np.ndarray) -> dict:
    """결정일마다 KOSPI·KOSDAQ 보통주·스팩 아님 여부 (캐시: runs/krx_daily/members/)."""
    from pykrx import stock
    from kr.krx_daily import ROOT
    from kr.loader import _retry
    out_dir = ROOT / "members"
    out_dir.mkdir(parents=True, exist_ok=True)
    name_path = ROOT / "names.json"
    names = json.loads(name_path.read_text()) if name_path.exists() else {}
    res = {}
    for d in dates:
        p = out_dir / f"{d:%Y%m%d}.json"
        if p.exists():
            lst = json.loads(p.read_text())
        else:
            ymd = f"{d:%Y%m%d}"
            lst = sorted(set(_retry(lambda: stock.get_market_ticker_list(ymd, market="KOSPI")))
                         | set(_retry(lambda: stock.get_market_ticker_list(ymd, market="KOSDAQ"))))
            p.write_text(json.dumps(lst))
        for c in lst:
            if c not in names:
                try:
                    names[c] = _retry(lambda: stock.get_market_ticker_name(c)) or ""
                except Exception:
                    names[c] = ""
        s = set(lst)
        res[d] = np.array([(c in s) and c.endswith("0") and not _SPAC.search(str(names.get(c, ""))) for c in tick])
    name_path.write_text(json.dumps(names, ensure_ascii=False))
    return res


def build_panel(D: dict | None = None, member_fn=members) -> pd.DataFrame:
    """결정일 × 적격 종목 행: date, ticker, 피처 14, ret_next, ret_next_dl. 수익 통계는 내지 않는다."""
    D = D or load_daily()
    cal = D["cal"]
    tix = decision_idx(cal)
    nxt = list(tix[1:]) + [decision_idx(cal, LAST_DEC, "2015-01-31")[-1]]
    mem = member_fn(cal[tix], D["tick"])
    rows = []
    for t, tn in zip(tix, nxt):
        ok = eligible_at(D, t, mem[cal[t]])
        f = features_at(D, t)
        g, gdl = next_returns(D, t, tn)
        idx = np.flatnonzero(ok)
        df = pd.DataFrame({k: f[k][idx] for k in FEATURES})
        df.insert(0, "ticker", D["tick"][idx])
        df.insert(0, "date", cal[t])
        df["ret_next"] = g[idx]
        df["ret_next_dl"] = gdl[idx]
        rows.append(df)
    return pd.concat(rows, ignore_index=True)


# ── 평가 (패널만 있으면 된다 — 코랩) ───────────────────────────────────────────

def _rank_center(s: pd.Series) -> pd.Series:
    return s.rank(pct=True) - 0.5


def prepare(panel: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    g = panel.groupby("date")
    X = pd.concat({k: g[k].transform(_rank_center) for k in FEATURES}, axis=1).fillna(0.0)
    y = g["ret_next"].transform(_rank_center)
    return X, y


def train_mask(dates: pd.Series, year: int) -> pd.Series:
    """시험 연도 year 의 학습 행: 결정일 ≤ (year−1)년 11월 말 → 라벨이 year 시작 전에 실현."""
    return dates <= pd.Timestamp(year - 1, 11, 30)


def fit_predict(X: pd.DataFrame, y: pd.Series, dates: pd.Series, year: int, model: str):
    tr = train_mask(dates, year)
    te = dates.dt.year == year
    d_tr = np.sort(dates[tr].unique())
    val_start = d_tr[-VAL_MONTHS]
    fit, val = tr & (dates < val_start), tr & (dates >= val_start)
    if model == "LGBM":
        import lightgbm as lgb
        b = lgb.train(LGB_PARAMS, lgb.Dataset(X[fit], y[fit]), num_boost_round=2000,
                      valid_sets=[lgb.Dataset(X[val], y[val])],
                      callbacks=[lgb.early_stopping(50, verbose=False)])
        n = max(int(b.best_iteration or 0), 10)
        b = lgb.train(LGB_PARAMS, lgb.Dataset(X[tr], y[tr]), num_boost_round=n)
        return b.predict(X[te]), dict(trees=n)
    if model == "Ridge":
        def solve(m, a):
            A = X[m].to_numpy()
            return np.linalg.solve(A.T @ A + a * np.eye(A.shape[1]), A.T @ y[m].to_numpy())
        mse = {a: float(np.mean((X[val].to_numpy() @ solve(fit, a) - y[val].to_numpy()) ** 2)) for a in RIDGE_ALPHAS}
        a = min(mse, key=mse.get)
        return X[te].to_numpy() @ solve(tr, a), dict(alpha=a)
    raise ValueError(model)


def scores(panel: pd.DataFrame, verbose: bool = True) -> tuple[pd.DataFrame, dict]:
    """시험 행(2008–2014)에 모델별 점수 열을 붙인다."""
    X, y = prepare(panel)
    dates = panel["date"]
    te_all = dates.dt.year.isin(TEST_YEARS)
    out = panel[te_all].copy()
    info = {}
    for m in ["LGBM", "Ridge"]:
        col = pd.Series(np.nan, index=panel.index)
        for yr in TEST_YEARS:
            t0 = time.time()
            pred, meta = fit_predict(X, y, dates, yr, m)
            col[dates.dt.year == yr] = pred
            info[f"{m}_{yr}"] = meta
            if verbose:
                print(f"  {m} {yr}: {meta} · {time.time() - t0:.0f}초", flush=True)
        out[m] = col[te_all]
    out["PLANT"] = out["ret_next"]                                       # 🔴 일부러 미래 정보 — 배관 점검
    return out, info


def top_q(score: np.ndarray, q: int = N_Q, top: bool = True) -> np.ndarray:
    w = np.zeros(len(score))
    idx = np.flatnonzero(np.isfinite(score))
    if len(idx) < q:
        return w
    r = pd.Series(score[idx]).rank(method="first").to_numpy()
    k = len(idx) // q
    pick = idx[r > len(idx) - k] if top else idx[r <= k]
    w[pick] = 1.0 / len(pick)
    return w


def simulate(S: pd.DataFrame, weights: dict, ret_col: str = "ret_next") -> np.ndarray:
    """월 재조정. weights[date] = 종목→비중 Series. 반환 (총, 순, 매수, 매도) × 결정월.
    지난달 보유는 그 달 ret_next 로 표류한 뒤 오늘 비중으로 바꾼다."""
    prev = pd.Series(dtype=float)
    rows = []
    for d in sorted(weights):
        w = weights[d]
        allk = prev.index.union(w.index)
        dw = w.reindex(allk, fill_value=0.0) - prev.reindex(allk, fill_value=0.0)
        buy, sell = float(dw[dw > 0].sum()), float(-dw[dw < 0].sum())
        cost = BPS / 1e4 * (buy + sell) + TAX * sell
        r = S.loc[S["date"] == d].set_index("ticker")[ret_col].reindex(w.index).fillna(0.0)
        gp = float((w * r).sum())
        rows.append((gp, (1 - cost) * (1 + gp) - 1, buy, sell))
        prev = (w * (1 + r) / (1 + gp)) if gp > -1 else pd.Series(dtype=float)
    return np.array(rows)


def evaluate(panel: pd.DataFrame, verbose: bool = True) -> dict:
    """판정 실행 한 번. 반환 dict 는 JSON 으로 저장해 맥에서 `log` 한다."""
    S, info = scores(panel, verbose)
    dates = sorted(S["date"].unique())
    W = {k: {} for k in MODELS + ["PLANT", "EW"]}
    W_low = {k: {} for k in MODELS}
    ic = {k: [] for k in MODELS}
    for d in dates:
        g = S[S["date"] == d]
        tk = g["ticker"].to_numpy()
        W["EW"][d] = pd.Series(1.0 / len(g), index=tk)
        for k in MODELS + ["PLANT"]:
            s = g[k].to_numpy(float)
            W[k][d] = pd.Series(top_q(s), index=tk).loc[lambda x: x > 0]
            if k in MODELS:
                W_low[k][d] = pd.Series(top_q(s, top=False), index=tk).loc[lambda x: x > 0]
                ic[k].append(pd.Series(s).corr(pd.Series(g["ret_next"].to_numpy()), method="spearman"))
    res = {k: simulate(S, W[k]) for k in W}
    res_dl = {k: simulate(S, W[k], "ret_next_dl") for k in MODELS + ["EW"]}
    low = {k: simulate(S, W_low[k]) for k in MODELS}
    dd = pd.DatetimeIndex(dates)
    h1 = dd < pd.Timestamp(SPLIT)
    ew = res["EW"]
    rows = []
    for k in MODELS:
        x = res[k][:, 1] - ew[:, 1]
        t_, p_ = nw_t(x)
        xd = res_dl[k][:, 1] - res_dl["EW"][:, 1]
        ls = res[k][:, 0] - low[k][:, 0]
        rows.append(dict(model=k, ex=float(x.mean()), t=t_, p=p_, h1=float(x[h1].mean()), h2=float(x[~h1].mean()),
                         ex_dl=float(xd.mean()), gross_ex=float((res[k][:, 0] - ew[:, 0]).mean()),
                         turn=float(res[k][:, 3].mean()), ls=float(ls.mean()), ls_t=nw_t(ls)[0],
                         ic=float(np.nanmean(ic[k])), ic_t=nw_t(ic[k])[0]))
    hp = holm([r["p"] for r in rows])
    for r, h in zip(rows, hp):
        r["holm"] = float(h)
        r["passed"] = bool(h < 0.05 and r["h1"] > 0 and r["h2"] > 0 and r["ex_dl"] > 0)
    pl = res["PLANT"][:, 1] - ew[:, 1]
    diff = (res["LGBM"][:, 1] - res["Ridge"][:, 1])
    out = dict(study=STUDY, n_months=len(dates), first=str(dd[0].date()), last=str(dd[-1].date()),
               n_rows=int(len(S)), n_eligible_mean=float(S.groupby("date").size().mean()),
               ew_net=float(ew[:, 1].mean()), ew_gross=float(ew[:, 0].mean()),
               plant_ex=float(pl.mean()), plant_t=nw_t(pl)[0],
               lgbm_minus_ridge=float(diff.mean()), lgbm_minus_ridge_t=nw_t(diff)[0],
               rows=rows, fit_info={k: v for k, v in info.items()},
               params=dict(band=BAND, q=N_Q, bps=BPS, tax=TAX, features=FEATURES, lgb=LGB_PARAMS,
                           ridge_alphas=RIDGE_ALPHAS, test_years=TEST_YEARS, split=SPLIT))
    if verbose:
        print(report(out))
    return out


def report(o: dict) -> str:
    L = [f"KR-ML 봉인 구간 한국 중소형 ML — 결정 {o['n_months']}회 {o['first'][:7]} ~ {o['last'][:7]} · "
         f"적격 평균 {o['n_eligible_mean']:.0f} · 행 {o['n_rows']:,}",
         f"EW 월 순수익 {o['ew_net']:+.2%} (총 {o['ew_gross']:+.2%})",
         f"심은 신호(다음 달 수익 상위 5분위): 월 순초과 {o['plant_ex']:+.1%} (t {o['plant_t']:+.1f}) — 크게 양수여야 정상", "",
         f"{'모델':<7} {'순초과/월':>9} {'NW t':>6} {'p':>6} {'Holm':>6} {'전반':>7} {'후반':>7} {'상폐-100%':>9} "
         f"{'총초과':>7} {'교체':>6} {'Q5−Q1총':>8} {'IC':>6} {'IC t':>5}  판정"]
    for r in o["rows"]:
        L.append(f"{r['model']:<7} {r['ex']:+9.2%} {r['t']:+6.2f} {r['p']:6.3f} {r['holm']:6.3f} {r['h1']:+7.2%} "
                 f"{r['h2']:+7.2%} {r['ex_dl']:+9.2%} {r['gross_ex']:+7.2%} {r['turn']:6.1%} {r['ls']:+8.2%} "
                 f"{r['ic']:+6.3f} {r['ic_t']:+5.1f}  {'통과' if r['passed'] else '탈락'}")
    L += ["", f"LGBM − Ridge 순초과 차 {o['lgbm_minus_ridge']:+.2%}/월 (t {o['lgbm_minus_ridge_t']:+.2f}) — 서술용",
          "판정 = Holm p<0.05 (3개) ∧ 전반(2008–11)·후반(2012–14) 모두 양수 ∧ 상폐 −100% 에서도 양수."]
    return "\n".join(L)


def log_result(path: str) -> None:
    from research import registry
    o = json.loads(Path(path).read_text())
    for r in o["rows"]:
        registry.log(STUDY, r["model"], o["params"], {**{k: v for k, v in r.items() if k != "model"},
                                                       "n": o["n_months"]})
    print(f"장부 study={STUDY} N = {registry.n_trials(STUDY)}")


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    from kr.loader import RUNS
    out = RUNS / "kr_ml_panel.parquet"
    if a[:1] == ["panel"]:
        t0 = time.time()
        p = build_panel()
        p.to_parquet(out)
        print(f"패널 {out} · 행 {len(p):,} · 결정 {p['date'].nunique()} · 결정당 적격 {p.groupby('date').size().min()}~"
              f"{p.groupby('date').size().max()} · {time.time() - t0:.0f}초 (수익 통계는 내지 않는다)")
    elif a[:1] == ["run"]:
        o = evaluate(pd.read_parquet(out))
        (RUNS / "kr_ml_result.json").write_text(json.dumps(o, ensure_ascii=False, indent=1, default=str))
        (RUNS / "kr_ml.txt").write_text(report(o) + "\n")
    elif a[:1] == ["log"] and len(a) == 2:
        log_result(a[1])
    else:
        print(__doc__)
        return 64
    return 0


if __name__ == "__main__":
    sys.exit(main())
