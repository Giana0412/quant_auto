"""KR-5 sealed 배관 시험 — 합성 자료만 (실제 EAR 결과를 보지 않는다).

cd ml && headline-sentiment/.venv/bin/python -m pytest -q kr/test_sealed.py
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from kr import pead as P
from kr import sealed as S
from kr.test_kr_ml import synth

N_TICK = 320


def _all_members(dates):
    return {d: np.ones(N_TICK, bool) for d in dates}


def _events(D, n=3000, seed=1):
    rng = np.random.default_rng(seed)
    cal = D["cal"]
    t = rng.integers(300, len(cal) - 70, n)
    j = rng.integers(0, len(D["tick"]), n)
    return pd.DataFrame({"stock_code": D["tick"][j], "rcept_dt": cal[t], "rcept_no": np.arange(n).astype(str)})


def test_raw_events_filter(tmp_path):
    d = pd.DataFrame({"corp_code": ["1"] * 5, "stock_code": ["000010", "000020", "000030", "000040", "ABC"],
                      "report_nm": ["영업(잠정)실적(공정공시)", "[기재정정]영업(잠정)실적(공정공시)",
                                    "영업(잠정)실적(공정공시)(자회사의주요경영사항)", "영업(잠정)실적(월별)", "영업(잠정)실적"],
                      "rcept_no": list("12345"), "rcept_dt": ["20050301"] * 5})
    d.to_parquet(tmp_path / "200503.parquet")
    ev = S.raw_events(tmp_path)
    assert ev["stock_code"].tolist() == ["000010"]


def test_attach_day0_next_session_and_reuse():
    D = synth()
    cal = D["cal"]
    # 0번 열을 재사용 코드로 만든다: 같은 기본 코드 두 열, 생애가 나뉨
    D["tick"] = D["tick"].copy()
    D["tick"][1] = D["tick"][0] + "#2"
    D["fi"] = D["fi"].copy()
    D["la"] = D["la"].copy()
    D["la"][0], D["fi"][1] = 1500, 1530
    sat = cal[1600] + pd.Timedelta(days=(5 - cal[1600].weekday()) % 7)        # 토요일 접수
    ev = pd.DataFrame({"stock_code": [D["tick"][0], D["tick"][0]], "rcept_dt": [cal[800], sat], "rcept_no": ["a", "b"]})
    out = S.attach(ev, D, _all_members)
    assert out["j"].tolist() == [0, 1]                                            # day −2 가 생애 안인 열
    assert cal[out["t0"].iloc[1]] >= sat and cal[out["t0"].iloc[1] - 1] < sat     # day0 = 접수일 이상 첫 거래일


def test_eligibility_uses_member_list_at_prior_month_end():
    D = synth()
    cal = D["cal"]
    t = 1000
    me = S.month_end_idx(cal)
    prev = me[me <= t - 2][-1]

    def mem(dates):
        out = {d: np.ones(len(D["tick"]), bool) for d in dates}
        out[cal[prev]][5] = False                                                 # 직전 월말 목록에 없음
        return out
    ev = pd.DataFrame({"stock_code": [D["tick"][5]], "rcept_dt": [cal[t]], "rcept_no": ["x"]})
    assert not S.attach(ev, D, mem)["eligible"].iloc[0]


def test_breaks_ignore_future_events():
    D = synth()
    ev = S.signals(S.attach(_events(D), D, _all_members), D)
    sig = ev["EAR"].to_numpy()
    b0 = P.prior_breaks(ev["t0"].to_numpy(), sig, D["cal"])
    sig2 = sig.copy()
    late = ev["t0"].to_numpy() > np.quantile(ev["t0"], 0.9)
    sig2[late] = 1e9                                                              # 미래 이벤트를 크게 바꿔도
    b1 = P.prior_breaks(ev["t0"].to_numpy(), sig2, D["cal"])
    early = ev["t0"].to_numpy() < ev["t0"].to_numpy()[late].min()
    assert np.allclose(b0[early], b1[early], equal_nan=True)                       # 앞 이벤트의 경계는 그대로


def test_delist_returns_minus_100_after_life():
    D = synth()
    R_dl = S.delist_returns(D)
    j = 25                                                                        # 20~39 는 중간 폐지
    assert D["la"][j] + 1 < len(D["cal"]) and R_dl[D["la"][j] + 1, j] == -1.0
    assert np.array_equal(np.isnan(R_dl[:, 100]), np.isnan(D["R"][:, 100]))       # 끝까지 산 종목은 그대로


def test_verdict_rules():
    base = dict(n_pick=500, empty_share=0.1, ex=0.004, t=1.7, h1=0.001, h2=0.006, ex_dl=0.003)
    assert S.verdict(base) == "통과"
    assert S.verdict({**base, "t": 1.64}) == "탈락"
    assert S.verdict({**base, "h1": -0.0001}) == "탈락"
    assert S.verdict({**base, "ex_dl": -0.0001}) == "탈락"
    assert S.verdict({**base, "n_pick": 299}) == "자료 부족"
    assert S.verdict({**base, "empty_share": 0.51}) == "자료 부족"


def test_planted_signal_wins_noise_does_not():
    D = synth()
    ev = S.signals(S.attach(_events(D, n=4000), D, _all_members), D)
    bench = S.eligible_ew(D, _all_members)
    R_dl = S.delist_returns(D)
    car = ev["CAR"].to_numpy()
    plant = S.evaluate_signal(ev, np.where(np.isfinite(car), car, -np.inf), D, bench, R_dl)
    assert plant["n_pick"] > 300 and plant["ex"] > 0.03 and plant["t"] > 5
    rng = np.random.default_rng(7)
    noise = S.evaluate_signal(ev, rng.normal(size=len(ev)), D, bench, R_dl)
    assert abs(noise["gross_ex"]) < 0.01                                          # 신호 없으면 총초과 ≈ 0
    assert S.verdict(noise) != "통과" or noise["t"] < 3


def test_ear_and_eligibility_ignore_returns_after_day1():
    D = synth()
    cal = D["cal"]
    t = 1200
    ev = pd.DataFrame({"stock_code": [D["tick"][50]], "rcept_dt": [cal[t]], "rcept_no": ["z"]})
    a = S.signals(S.attach(ev, D, _all_members), D)
    D2 = {**D, "R": D["R"].copy()}
    D2["R"][t + 2:] = np.random.default_rng(3).normal(0, 0.1, D2["R"][t + 2:].shape) * np.isfinite(D["R"][t + 2:])
    b = S.signals(S.attach(ev, D2, _all_members), D2)
    assert len(a) == len(b) == 1
    assert a["EAR"].iloc[0] == b["EAR"].iloc[0]                                  # EAR 는 day 0·+1 만
    assert a["CAR"].iloc[0] != b["CAR"].iloc[0]                                  # (CAR 는 미래라 바뀌어야 정상)


def test_eligibility_month_end_strictly_before_day_minus2():
    D = synth()
    cal = D["cal"]
    me = S.month_end_idx(cal)
    k = int(np.searchsorted(me, 1000))
    t = me[k] + 1                                                                 # 월말 바로 다음 세션 → day −2 는 그 월말 전날
    prev, cur = me[k - 1], me[k]

    def mem(dates):
        out = {d: np.ones(N_TICK, bool) for d in dates}
        out[cal[prev]][100] = False                                                 # 써야 할 목록(직전 월말)에는 없음
        return out
    ev = pd.DataFrame({"stock_code": [D["tick"][100]], "rcept_dt": [cal[t]], "rcept_no": ["m"]})
    assert cal[cur] > cal[t - 2]
    assert not S.attach(ev, D, mem)["eligible"].iloc[0]


def test_entry_window_and_verdict_boundaries():
    D = synth()
    ev = S.signals(S.attach(_events(D, n=4000), D, _all_members), D)
    bench = S.eligible_ew(D, _all_members)
    car = ev["CAR"].to_numpy()
    r = S.evaluate_signal(ev, np.where(np.isfinite(car), car, -np.inf), D, bench, S.delist_returns(D))
    assert min(r["pick_by_year"]) >= 2004 and max(r["pick_by_year"]) <= 2014   # 2003 이벤트는 경계용만
    base = dict(n_pick=500, empty_share=0.1, ex=0.004, t=1.65, h1=0.001, h2=0.006, ex_dl=0.003)
    assert S.verdict(base) == "통과"
    assert S.verdict({**base, "h2": -0.0001}) == "탈락"
    assert S.verdict({**base, "h1": float("nan")}) == "자료 부족"
