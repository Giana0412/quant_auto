"""한국 시장(KOSPI·KOSDAQ) 데이터 층 — 수익률 연구 전용 입력만 만든다. 수익률은 계산하지 않는다.

출처와 지금(2026-11) 이 기기에서 되는 것 (자세한 근거는 README.md):
  FinanceDataReader  목록(상장·상장폐지)·종목별 일봉(수정주가, 상폐 종목 포함)·지수  → 로그인 없이 됨
  pykrx              KRX 데이터사이트 쪽(시총·투자자별·지수·구성종목·종목목록) → KRX_ID/KRX_PW 로그인 필요, 키 없으면 막힘
                     (종목별 일봉만 네이버 경유라 로그인 없이 됨)
  OpenDartReader     DART 공시·재무 → API 키 필요 (dart.py)

경로: QA_KR_RUNS (기본 <저장소 본체>/ml/kr/runs, gitignore). 워크트리 안에서 돌아도 본체 캐시를 가리킨다.
요청 간격: QA_KR_SLEEP 초 (기본 0.3). 🔴 KRX_ID·KRX_PW 는 읽기만 하고 출력·저장하지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent


def _main_root() -> Path:
    p = str(HERE.parents[1])
    mark = "/.claude/worktrees/"
    return Path(p.split(mark)[0]) if mark in p else Path(p)


RUNS = Path(os.environ.get("QA_KR_RUNS", _main_root() / "ml" / "kr" / "runs"))
SLEEP = float(os.environ.get("QA_KR_SLEEP", "0.3"))
MARKETS = ("KOSPI", "KOSDAQ")
INDEX_CODES = {"KOSPI": "KS11", "KOSDAQ": "KQ11"}
# 사전 선언한 표본(2년). 더 길게 돌리려면 start/end 를 넘긴다.
SAMPLE_START, SAMPLE_END = "2023-01-01", "2024-12-31"

_SPAC = re.compile(r"스팩|SPAC|기업인수목적", re.I)
_COMMON_CODE = re.compile(r"^\d{5}0$")      # 우선주는 끝자리가 0 이 아니다(5, 7, 9, K …)


class KrxLoginRequired(RuntimeError):
    pass


# ── 캐시 ────────────────────────────────────────────────────────────────
def cache_key(kind: str, **params) -> str:
    """같은 (kind, params) → 같은 파일 이름. 인자 순서와 무관. 값이 다르면 이름이 다르다."""
    body = json.dumps({k: str(v) for k, v in sorted(params.items())}, ensure_ascii=False, sort_keys=True)
    h = hashlib.sha1(body.encode()).hexdigest()[:10]
    readable = "_".join(str(v) for _, v in sorted(params.items()))
    readable = re.sub(r"[^0-9A-Za-z_.-]", "", readable)[:60]
    return f"{kind}/{readable}_{h}.parquet" if readable else f"{kind}/{h}.parquet"


def _cached(key: str, build, refresh: bool = False) -> pd.DataFrame:
    path = RUNS / key
    if path.exists() and not refresh:
        return pd.read_parquet(path)
    df = build()
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path)
    return df


_last = [0.0]


def _throttle():
    wait = SLEEP - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.time()


def _retry(fn, tries: int = 3):
    for i in range(tries):
        try:
            _throttle()
            return fn()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(2 ** (i + 1))


def krx_creds() -> bool:
    return bool(os.environ.get("KRX_ID") and os.environ.get("KRX_PW"))


def _need_krx(what: str):
    if not krx_creds():
        raise KrxLoginRequired(
            f"{what}: pykrx 의 KRX 데이터사이트 호출은 로그인이 필요하다. 환경변수 KRX_ID, KRX_PW 를 두면 된다 "
            "(data.krx.co.kr 무료 회원). 계정은 소유자가 직접 만든다 — 이 코드는 만들지 않는다.")


# ── 목록: 상장·상장폐지 ──────────────────────────────────────────────────
def _ymd(d) -> str:
    return pd.Timestamp(d).strftime("%Y%m%d")


def listing_events(refresh: bool = False) -> pd.DataFrame:
    """종목 하나 = 한 행. 열: code, name, market, list_date, delist_date, is_spac, shares_ref, delist_reason.

    현재 상장: FDR 'KRX' 스냅샷(보통주만, 끝자리 0). list_date 는 목록에 없으므로 NaT — 가격을 받은 뒤
    `fill_list_dates` 가 첫 거래일로 채운다. 상장폐지: FDR 'KRX-DELISTING'(주권·보통주, 상장·폐지일 있음).
    shares_ref 는 현재 상장주식수(현재 상장) / 폐지 때 상장주식수(폐지) — 한 시점 값이라 시총은 근사다.
    """
    def build():
        import FinanceDataReader as fdr
        cur = _retry(lambda: fdr.StockListing("KRX"))
        cur = cur[cur["Market"].isin(["KOSPI", "KOSDAQ", "KOSDAQ GLOBAL"]) & cur["Code"].str.match(_COMMON_CODE)]
        a = pd.DataFrame({
            "code": cur["Code"].values, "name": cur["Name"].values,
            "market": np.where(cur["Market"].values == "KOSPI", "KOSPI", "KOSDAQ"),
            "list_date": pd.NaT, "delist_date": pd.NaT,
            "shares_ref": pd.to_numeric(cur["Stocks"], errors="coerce").values, "delist_reason": None,
        })
        de = _retry(lambda: fdr.StockListing("KRX-DELISTING"))
        de = de[de["Market"].isin(MARKETS) & (de["SecuGroup"] == "주권") & (de["Kind"] == "보통주")
                & de["Symbol"].str.match(_COMMON_CODE) & ~de["Symbol"].isin(a["code"])]
        b = pd.DataFrame({
            "code": de["Symbol"].values, "name": de["Name"].values, "market": de["Market"].values,
            "list_date": pd.to_datetime(de["ListingDate"]).values,
            "delist_date": pd.to_datetime(de["DelistingDate"]).values,
            "shares_ref": pd.to_numeric(de["ListingShares"], errors="coerce").values,
            "delist_reason": de["Reason"].values,
        })
        out = pd.concat([a, b], ignore_index=True)
        out["list_date"] = pd.to_datetime(out["list_date"])
        out["delist_date"] = pd.to_datetime(out["delist_date"])
        out["is_spac"] = out["name"].str.contains(_SPAC)
        return out.drop_duplicates("code").reset_index(drop=True)

    return _cached(cache_key("listing", day=time.strftime("%Y%m%d")), build, refresh)


def pit_universe(events: pd.DataFrame, asof, *, include_spac: bool = False, markets=MARKETS) -> pd.DataFrame:
    """asof 날짜에 상장돼 있던 종목. 미래 정보 없음: list_date <= asof < delist_date 만 본다.

    list_date 가 NaT 면 '표본 시작 전부터 상장'(fill_list_dates 규칙)으로 보고 포함한다.
    delist_date 당일은 이미 거래가 없는 날이므로 제외(asof < delist_date).
    """
    t = pd.Timestamp(asof)
    e = events
    m = (e["list_date"].isna() | (e["list_date"] <= t)) & (e["delist_date"].isna() | (e["delist_date"] > t))
    m &= e["market"].isin(markets)
    if not include_spac:
        m &= ~e["is_spac"]
    return e[m]


def monthly_universe(events: pd.DataFrame, start, end, **kw) -> dict[pd.Timestamp, pd.Index]:
    """월말(달력 기준 마지막 날)별 상장 종목 코드. asof 마다 pit_universe 만 쓴다."""
    ends = pd.date_range(start, end, freq="ME")
    return {d: pit_universe(events, d, **kw)["code"].pipe(pd.Index) for d in ends}


# ── 소형·중형 규칙 ───────────────────────────────────────────────────────
def size_band(mcap: pd.Series, lo: int = 101, hi: int = 1000, min_cap: float | None = None) -> pd.Series:
    """한 날짜의 시총(Series, index=code) → 소형·중형 여부(bool).

    시총 순위(1=최대, 동률은 코드 순) lo..hi 위치를 소형·중형으로 정의한다. 기본 101~1000위:
    상위 100(대형)과 1000위 밖(초소형·유동성 없음)을 뺀다. NaN 시총은 순위에서 빠지고 False.
    min_cap 이 있으면 그 미만도 뺀다. 입력은 그 날짜까지의 정보만이어야 한다(호출자 책임, 함수는 한 날짜만 본다).
    """
    s = pd.to_numeric(mcap, errors="coerce")
    if min_cap is not None:
        s = s.where(s >= min_cap)
    order = s.sort_index().rank(method="first", ascending=False)
    return ((order >= lo) & (order <= hi)).reindex(mcap.index).fillna(False)


def small_mid_by_month(marcap: pd.DataFrame, universe: dict, lo: int = 101, hi: int = 1000,
                       min_cap: float | None = None) -> pd.DataFrame:
    """월말별 소형·중형. marcap = 날짜×코드 시총 행렬, universe = monthly_universe 결과.

    각 월말 d 에는 d 이하의 마지막 거래일 행만 쓴다(미래 행 사용 금지)."""
    rows = []
    for d, codes in universe.items():
        prior = marcap.loc[:d]
        if prior.empty:
            continue
        last = prior.iloc[-1]
        cap = last.reindex(codes)
        sel = size_band(cap, lo, hi, min_cap)
        rows.append(pd.DataFrame({"month_end": d, "code": cap.index, "marcap": cap.values,
                                  "rank": cap.sort_index().rank(method="first", ascending=False).reindex(cap.index).values,
                                  "small_mid": sel.values, "price_date": prior.index[-1]}))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


# ── 가격·시총 ────────────────────────────────────────────────────────────
def load_prices(code: str, start=SAMPLE_START, end=SAMPLE_END, refresh: bool = False) -> pd.DataFrame:
    """종목 일봉(FDR→네이버, 수정주가). 열: open high low close volume. 거래정지일은 OHLC 0·volume 0 으로 온다
    → `traded`(volume>0) 열로 구분하고 close 는 그대로 둔다(직전가가 이월된 값)."""
    def build():
        import FinanceDataReader as fdr
        d = _retry(lambda: fdr.DataReader(code, start, end))
        if d is None or len(d) == 0:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume", "traded"])
        d = d.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
        d.index = pd.to_datetime(d.index)
        d.index.name = "date"
        d["traded"] = d["volume"] > 0
        return d
    return _cached(cache_key("prices", code=code, start=_ymd(start), end=_ymd(end)), build, refresh)


def fill_list_dates(events: pd.DataFrame, first_dates: dict, start) -> pd.DataFrame:
    """현재 상장 종목의 list_date 를 첫 가격일로 채운다. 첫 가격일이 start 근처(7일 안)면 '표본 시작 전부터
    상장'이므로 NaT 로 둔다. 이미 값이 있으면 건드리지 않는다."""
    e = events.copy()
    s = pd.Timestamp(start)
    for code, fd in first_dates.items():
        i = e.index[(e["code"] == code) & e["list_date"].isna()]
        if len(i) and pd.notna(fd) and pd.Timestamp(fd) > s + pd.Timedelta(days=7):
            e.loc[i, "list_date"] = pd.Timestamp(fd)
    return e


def marcap_proxy(prices: pd.DataFrame, shares_ref: float) -> pd.Series:
    """시총 근사 = 수정종가 × 기준 주식수(한 시점 값). 🔴 증자·소각·감자 시점의 변화를 못 잡는다 —
    순위 구간 용도의 근사이고, 정확한 일별 시총은 `marcap_krx`(KRX 로그인)."""
    return prices["close"] * shares_ref


def load_universe_prices(codes, start=SAMPLE_START, end=SAMPLE_END, progress: bool = True) -> dict[str, pd.DataFrame]:
    out = {}
    codes = list(codes)
    for i, c in enumerate(codes, 1):
        try:
            out[c] = load_prices(c, start, end)
        except Exception as e:  # 한 종목 실패가 전체를 막지 않게. 실패 목록은 호출자가 본다.
            out[c] = None
            print(f"[price-fail] {c}: {type(e).__name__}: {str(e)[:80]}")
        if progress and i % 200 == 0:
            print(f"  prices {i}/{len(codes)}", flush=True)
    return out


def marcap_matrix(prices: dict, events: pd.DataFrame) -> pd.DataFrame:
    sh = events.set_index("code")["shares_ref"]
    cols = {c: marcap_proxy(p, sh.get(c, np.nan)) for c, p in prices.items() if p is not None and len(p)}
    return pd.DataFrame(cols).sort_index()


# ── 지수 ─────────────────────────────────────────────────────────────────
def load_index(market: str = "KOSPI", start=SAMPLE_START, end=SAMPLE_END, refresh: bool = False) -> pd.DataFrame:
    """KOSPI(KS11)·KOSDAQ(KQ11) 일봉 지수 — FDR. 열: close open high low volume amount marcap ..."""
    def build():
        import FinanceDataReader as fdr
        d = _retry(lambda: fdr.DataReader(INDEX_CODES[market], start, end))
        d = d.rename(columns=str.lower)
        d.index = pd.to_datetime(d.index)
        d.index.name = "date"
        return d
    return _cached(cache_key("index", market=market, start=_ymd(start), end=_ymd(end)), build, refresh)


# ── KRX 로그인이 있어야 되는 것 (pykrx) — 키 없이는 KrxLoginRequired ──────────
def marcap_krx(code: str, start=SAMPLE_START, end=SAMPLE_END, refresh: bool = False) -> pd.DataFrame:
    """일별 시가총액·상장주식수 (pykrx get_market_cap). KRX_ID/KRX_PW 필요. 🔴 로그인 없이는 검증 못 했다."""
    _need_krx("marcap_krx")

    def build():
        from pykrx import stock
        return _retry(lambda: stock.get_market_cap(_ymd(start), _ymd(end), code))
    return _cached(cache_key("marcap_krx", code=code, start=_ymd(start), end=_ymd(end)), build, refresh)


def investor_net_buying(code: str, start=SAMPLE_START, end=SAMPLE_END, refresh: bool = False) -> pd.DataFrame:
    """투자자별 순매수 거래대금 일별 (pykrx get_market_trading_value_by_date, on='순매수'). KRX 로그인 필요."""
    _need_krx("investor_net_buying")

    def build():
        from pykrx import stock
        return _retry(lambda: stock.get_market_trading_value_by_date(_ymd(start), _ymd(end), code, on="순매수"))
    return _cached(cache_key("investor", code=code, start=_ymd(start), end=_ymd(end)), build, refresh)


def index_constituents(index_ticker: str, date) -> list:
    """지수 구성종목(pykrx get_index_portfolio_deposit_file). KRX 로그인 필요. 예: '1001'(KOSPI), '2001'(KOSDAQ)."""
    _need_krx("index_constituents")
    from pykrx import stock
    return _retry(lambda: stock.get_index_portfolio_deposit_file(index_ticker, _ymd(date)))
