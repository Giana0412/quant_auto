"""네트워크 없이 도는 순수 함수 점검. ml/ 에서: ../ml/headline-sentiment/.venv/bin/python -m pytest kr/test_kr.py -q"""
import os

import numpy as np
import pandas as pd
import pytest

from kr import coverage, dart, loader as L


def _events():
    d = pd.Timestamp
    return pd.DataFrame({
        "code": ["000010", "000020", "000030", "000040", "000050"],
        "name": ["A", "B", "C", "D", "E스팩"],
        "market": ["KOSPI", "KOSDAQ", "KOSDAQ", "KOSPI", "KOSDAQ"],
        "list_date": [pd.NaT, d("2023-06-15"), d("2020-01-02"), pd.NaT, d("2020-01-02")],
        "delist_date": [pd.NaT, pd.NaT, d("2023-03-10"), d("2024-01-02"), pd.NaT],
        "is_spac": [False, False, False, False, True],
        "shares_ref": [1e6] * 5, "delist_reason": None})


def test_pit_no_lookahead():
    e = _events()
    u = lambda t: set(L.pit_universe(e, t)["code"])
    assert u("2023-06-14") == {"000010", "000040"}   # B 는 6/15 상장 전, C 는 3/10 폐지
    assert "000020" in u("2023-06-15")                                  # 상장 당일 포함
    assert "000030" in u("2023-03-09") and "000030" not in u("2023-03-10")  # 폐지일 당일 제외
    assert "000050" not in u("2023-01-31")                              # 스팩 제외
    assert "000050" in set(L.pit_universe(e, "2023-01-31", include_spac=True)["code"])


def test_pit_ignores_future_rows():
    """asof 이후의 사건(미래 상장·폐지)을 바꿔도 asof 의 유니버스는 같다."""
    e = _events()
    base = set(L.pit_universe(e, "2023-02-28")["code"])
    e2 = e.copy()
    e2.loc[e2.code == "000020", "list_date"] = pd.Timestamp("2025-01-01")   # 미래에 상장일이 바뀜
    e2.loc[e2.code == "000040", "delist_date"] = pd.Timestamp("2030-01-01")
    assert set(L.pit_universe(e2, "2023-02-28")["code"]) == base


def test_monthly_universe_keys_and_survivorship():
    m = L.monthly_universe(_events(), "2023-01-01", "2024-02-29")
    assert list(m)[0] == pd.Timestamp("2023-01-31") and list(m)[-1] == pd.Timestamp("2024-02-29")
    assert "000030" in m[pd.Timestamp("2023-02-28")] and "000030" not in m[pd.Timestamp("2023-03-31")]
    assert "000040" in m[pd.Timestamp("2023-12-31")] and "000040" not in m[pd.Timestamp("2024-01-31")]


def test_size_band():
    cap = pd.Series({"a": 100., "b": 90., "c": 80., "d": 70., "e": np.nan, "f": 70.})
    s = L.size_band(cap, lo=2, hi=4)
    assert s.to_dict() == {"a": False, "b": True, "c": True, "d": True, "e": False, "f": False}  # 동률은 코드 순
    assert L.size_band(cap, lo=1, hi=10, min_cap=85).sum() == 2


def test_small_mid_uses_only_past_rows():
    idx = pd.to_datetime(["2023-01-30", "2023-02-27", "2023-03-30"])
    cap = pd.DataFrame({"x": [3., 3., 1.], "y": [2., 2., 9.], "z": [1., 1., 5.]}, index=idx)
    uni = {pd.Timestamp("2023-02-28"): pd.Index(["x", "y", "z"])}
    r = L.small_mid_by_month(cap, uni, lo=2, hi=2)
    assert r["price_date"].iloc[0] == pd.Timestamp("2023-02-27")        # 3월 행은 안 쓴다
    assert r.loc[r.small_mid, "code"].tolist() == ["y"]
    cap2 = cap.copy(); cap2.iloc[2] = [100., 0., 0.]                    # 미래 행을 바꿔도 결과 동일
    assert L.small_mid_by_month(cap2, uni, lo=2, hi=2).equals(r)


def test_cache_key():
    a = L.cache_key("prices", code="005930", start="20230101")
    assert a == L.cache_key("prices", start="20230101", code="005930")  # 순서 무관
    assert a != L.cache_key("prices", code="005930", start="20230102")
    assert a != L.cache_key("index", code="005930", start="20230101")
    assert a.startswith("prices/") and a.endswith(".parquet") and "/" not in a[len("prices/"):]


def test_fill_list_dates():
    e = _events()
    out = L.fill_list_dates(e, {"000010": pd.Timestamp("2023-01-03"), "000040": pd.Timestamp("2023-09-01"),
                                "000030": pd.Timestamp("2023-09-01")}, "2023-01-01")
    g = out.set_index("code")["list_date"]
    assert pd.isna(g["000010"])                                         # 시작 직후 첫 가격 = 표본 전부터 상장
    assert g["000040"] == pd.Timestamp("2023-09-01")                    # 표본 중 상장
    assert g["000030"] == pd.Timestamp("2020-01-02")                    # 이미 있는 값은 그대로


def test_marcap_proxy():
    p = pd.DataFrame({"close": [10., 20.]}, index=pd.to_datetime(["2023-01-02", "2023-01-03"]))
    assert L.marcap_proxy(p, 5).tolist() == [50., 100.]


def test_coverage_counts():
    ev = _events().iloc[[0, 2]].reset_index(drop=True)
    sess = pd.bdate_range("2023-01-02", "2023-12-29")
    pr = {"000010": pd.DataFrame({"traded": True}, index=sess),
          "000030": pd.DataFrame({"traded": True}, index=sess[sess < "2023-03-10"])}
    c = coverage.coverage(ev, pr, sess, "2023-01-01", "2023-12-31").iloc[0]
    assert c["listed"] == 2 and c["with_price"] == 2 and c["delisted_in_year"] == 1 and c["delisted_with_price"] == 1
    assert c["missing_share"] == pytest.approx(0, abs=1e-9)             # 상장 기간 안은 전부 있음


def test_dart_no_key(monkeypatch, tmp_path):
    monkeypatch.delenv("QA_DART_KEY", raising=False)
    monkeypatch.setenv("QA_DART_KEY_FILE", str(tmp_path / "none"))
    with pytest.raises(dart.DartKeyMissing, match="opendart.fss.or.kr"):
        dart.reader()
    f = tmp_path / "k"; f.write_text("abc123\nignored\n")
    monkeypatch.setenv("QA_DART_KEY_FILE", str(f))
    assert dart.dart_key() == "abc123"
    monkeypatch.setenv("QA_DART_KEY", "envkey")
    assert dart.dart_key() == "envkey"


def test_krx_login_required(monkeypatch):
    monkeypatch.delenv("KRX_ID", raising=False); monkeypatch.delenv("KRX_PW", raising=False)
    for f in (lambda: L.marcap_krx("005930"), lambda: L.investor_net_buying("005930"),
              lambda: L.index_constituents("1001", "2024-01-02")):
        with pytest.raises(L.KrxLoginRequired, match="KRX_ID"):
            f()


# ── KR-1 anomalies (합성 데이터) ─────────────────────────────────────────────

def test_anomaly_signals_ignore_future():
    """결정일 t 뒤 행을 바꿔도 t 의 신호 5개가 같다."""
    from kr import anomalies as A
    rng = np.random.default_rng(0)
    n, m, t = 400, 6, 300
    R = rng.normal(0, 0.02, (n, m))
    C = 1000 * np.cumprod(1 + R, axis=0)
    VT = rng.uniform(1e8, 1e9, (n, m))
    Tr = np.ones((n, m), bool)
    a = A.signals_at(C, R, VT, Tr, t)
    C2, R2, VT2 = C.copy(), R.copy(), VT.copy()
    C2[t + 1:] *= 5
    R2[t + 1:] = 0.3
    VT2[t + 1:] = 1.0
    b = A.signals_at(C2, R2, VT2, Tr, t)
    for k in A.SIGNALS:
        np.testing.assert_array_equal(a[k], b[k])
    np.testing.assert_allclose(a["REV"], -(C[t] / C[t - 21] - 1))


def test_anomaly_costs_and_tax():
    """첫 진입은 매수만(10bp), 전량 교체는 매수 1 + 매도 1 에 매도세. 세율 표 경계."""
    from kr import anomalies as A
    assert A.sell_tax("2019-06-02") == 0.0030 and A.sell_tax("2019-06-03") == 0.0025
    assert A.sell_tax("2025-06-30") == 0.0015 and A.sell_tax("2026-03-02") == 0.0020
    dates = pd.bdate_range("2024-01-01", periods=10)
    R = np.zeros((10, 2))
    out = A.simulate(R, [0, 4], [np.array([1.0, 0.0]), np.array([0.0, 1.0])], 9, dates)
    assert out[0, 2] == 1.0 and out[0, 3] == 0.0
    assert out[0, 1] == pytest.approx(-10e-4)
    assert out[1, 2] == 1.0 and out[1, 3] == 1.0
    assert out[1, 1] == pytest.approx(-(10e-4 * 2 + 0.0018))


def test_anomaly_top_quintile():
    from kr import anomalies as A
    sig = np.arange(11, dtype=float)
    ok = np.ones(11, bool)
    ok[10] = False                                   # 신호 최대지만 부적격
    w = A.top_q(sig, ok)
    assert w.sum() == pytest.approx(1) and w[10] == 0 and set(np.flatnonzero(w)) == {8, 9}
    assert set(np.flatnonzero(A.top_q(sig, ok, top=False))) == {0, 1}


# ── KR-2 pead (합성 데이터) ─────────────────────────────────────────────────

_DOC = """<html><body><table>
<tr><td colspan=7>※ 동 정보는 잠정치로서 향후 확정치와는 다를 수 있음.</td></tr>
<tr><td colspan=4>1. 연결실적내용</td><td colspan=3>단위 : 백만원, %</td></tr>
<tr><td colspan=2>구분</td><td>당기실적</td><td>전기실적</td><td>전기대비증감율(%)</td><td>전년동기실적</td><td>전년동기대비증감율(%)</td></tr>
<tr><td colspan=2>구분</td><td>24년 1분기</td><td>23년 4분기</td><td>전기대비증감율(%)</td><td>23년 1분기</td><td>전년동기대비증감율(%)</td></tr>
<tr><td rowspan=2>매출액</td><td>당해실적</td><td>233,601</td><td>231237</td><td>1.02</td><td>203811</td><td>14.62</td></tr>
<tr><td>누계실적</td><td>233601</td><td>859626</td><td>-</td><td>203811</td><td>14.62</td></tr>
<tr><td rowspan=2>영업이익</td><td>당해실적</td><td>-1,483</td><td>14775</td><td>10.64</td><td>4445</td><td>적자전환</td></tr>
<tr><td>누계실적</td><td>16347</td><td>68267</td><td>-</td><td>15997</td><td>2.19</td></tr>
</table></body></html>"""


def test_pead_parse_doc():
    from kr import pead
    p = pead.parse_doc(_DOC)
    assert p["err"] is None and p["unit"] == 1e6
    assert p["op_cur"] == -1483 and p["op_yoy"] == 4445
    assert p["sales_cur"] == 233601 and p["sales_yoy"] == 203811
    assert "24년 1분기" in p["period"]
    assert pead.parse_doc(_DOC.replace("단위 : 백만원", "단위 : 억원"))["unit"] == 1e8
    assert pead.parse_doc("<html>단위 : 원<table><tr><td>x</td></tr></table></html>")["err"] == "header"


def test_pead_breaks_use_only_past():
    """경계는 직전 365일 이벤트만: 미래 이벤트 신호를 바꿔도 같고, 표본이 적으면 NaN."""
    from kr import pead
    dates = pd.bdate_range("2020-01-01", periods=800)
    rng = np.random.default_rng(0)
    day0 = np.sort(rng.integers(0, 800, 600))
    sig = rng.normal(size=600)
    b = pead.prior_breaks(day0, sig, dates)
    k = 400
    sig2 = sig.copy()
    sig2[day0 >= day0[k]] = 99.0                      # 같은 날 이후 신호를 망가뜨림
    b2 = pead.prior_breaks(day0, sig2, dates)
    np.testing.assert_array_equal(b[:k][day0[:k] < day0[k]], b2[:k][day0[:k] < day0[k]])
    assert np.isnan(b[0])
    i = 300
    w = sig[(dates[day0] >= dates[day0[i]] - pd.Timedelta(days=365)) & (dates[day0] < dates[day0[i]])]
    assert b[i] == pytest.approx(np.quantile(w, 0.8))


def test_pead_calendar_costs():
    """한 종목 하나를 t_in 종가에 사서 t_out 종가에 판다: 보유일 = t_in+1…t_out, 진입 10bp·청산 10bp+세금."""
    from kr import pead
    dates = pd.bdate_range("2024-03-01", periods=10)
    R = np.full((10, 2), 0.01)
    picks = pd.DataFrame({"j": [0], "t_in": [2], "t_out": [5]})
    P = pead.calendar_port(R, picks, 10, dates, np.zeros(10))
    assert list(P["n"]) == [0, 0, 0, 1, 1, 1, 0, 0, 0, 0]
    assert P["net"].iloc[3] == pytest.approx(0.01 - 10e-4)
    assert P["net"].iloc[6] == pytest.approx(-(10e-4 + 0.0018))
    assert P["ex"].iloc[6] == pytest.approx(-(10e-4 + 0.0018))   # 보유 0인 날에도 청산 비용은 초과에서 빠진다
    assert P["ex"].iloc[7] == 0.0


def test_ear_neutral_groups():
    """크기 분위는 적격 종목으로만 경계를 만든다. 업종은 적격 안 5종목 미만·미상을 '기타'로 묶는다."""
    from kr import ear_neutral as N
    cap = np.array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 1000, np.nan], float)
    elig = np.array([True] * 10 + [False, False])
    g = N.size_groups(cap, elig)
    assert list(g[:10]) == [0, 0, 1, 1, 2, 2, 3, 3, 4, 4]
    assert g[10] == 4 and g[11] == -1                # 비적격 큰 종목도 같은 경계로 맨 위, 시총 없음은 −1
    div = np.array(["26"] * 6 + ["21"] * 3 + [None, "26", "58"], dtype=object)
    ig = N.industry_groups(div, np.array([True] * 10 + [False, False]))
    assert list(ig) == ["26"] * 6 + ["기타"] * 4 + ["26", "기타"]
    assert N.division("264") == "26" and N.division(None) is None and N.division("7") is None


def test_ear_neutral_bench_uses_prior_month_end():
    """기준 그룹·적격은 직전 월말 정보만 쓴다: 월말 뒤 행을 바꿔도 그 월말에 정한 그룹은 같다."""
    from kr import ear_neutral as N
    nd, n = 340, 4
    rng = np.random.default_rng(0)
    R = rng.normal(0, 0.01, (nd, n))
    me = np.array([310, 330, nd - 1])
    seen = []

    def groups_at(a):
        seen.append(a)
        return np.array([0, 0, 1, 1])

    def elig_at(a):
        return np.ones(n, bool)
    hold = [[] for _ in range(nd)]
    for d in range(311, nd):
        hold[d] = [0]
    b = N.matched_bench(R, hold, me, groups_at, elig_at)
    assert seen == [310, 330]
    np.testing.assert_allclose(b[311:331], R[311:331, :2].mean(axis=1))
    assert (b[:311] == 0).all()


def test_ear_live_merge_prices_and_ledger():
    from kr import ear_live as E
    idx = pd.bdate_range("2026-12-01", periods=6)
    old = pd.DataFrame({"close": [100, 101, 102, 103, 104, 105.0]}, index=idx)
    new = pd.DataFrame({"close": [104, 105, 106.0]}, index=pd.bdate_range(idx[4], periods=3))
    m = E.merge_prices(old, new)
    assert list(m["close"]) == [100, 101, 102, 103, 104, 105, 106]
    split = new.assign(close=new["close"] / 2)        # 분할로 수정주가가 바뀌면 전체 다시 받기
    assert E.merge_prices(old, split) is None
    led = pd.DataFrame({c: ["x"] for c in E.LEDGER_COLS})
    new_p = pd.DataFrame({c: ["x", "y"] for c in E.LEDGER_COLS}).assign(rcept_no=["x", "y"], recorded_at=["z", "z"])
    out, k = E.append_ledger(led, new_p.assign(code=["CHANGED", "y"]), "2026-12-10 09:00")
    assert k == 1 and out.loc[0, "code"] == "x"       # 이미 적힌 줄은 고치지 않는다
    assert out.loc[1, "recorded_at"] == "2026-12-10 09:00"


def test_ear_live_too_many_price_failures():
    from kr.ear_live import too_many_failures
    assert not too_many_failures(0, 2667)
    assert not too_many_failures(100, 2667)      # 3.7%
    assert too_many_failures(200, 2667)          # 7.5%
    assert too_many_failures(2667, 2667)         # 네트워크 끊김
    assert not too_many_failures(0, 0)


def test_ear_live_time_limited():
    import time

    import pytest

    from kr.ear_live import time_limited
    assert time_limited(lambda: 7, sec=2) == 7
    t0 = time.time()
    with pytest.raises(TimeoutError):
        time_limited(lambda: time.sleep(30), sec=1)     # 끊긴 연결에서 무한 대기하던 것
    assert time.time() - t0 < 5
