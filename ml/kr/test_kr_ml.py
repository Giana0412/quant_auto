"""KR-ML 테스트 — 미래 차단·학습창·통계 식·심은 신호 (합성 자료, 네트워크 없음).

실행: cd ml && headline-sentiment/.venv/bin/python -m pytest -q kr/test_kr_ml.py
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from kr import kr_ml as M


def synth(n_stock: int = 320, start="2003-01-02", end="2015-02-27", seed: int = 0) -> dict:
    """load_daily 와 같은 꼴의 합성 행렬. 몇 종목은 중간 상장·폐지."""
    rng = np.random.default_rng(seed)
    cal = pd.bdate_range(start, end)
    T = len(cal)
    r = rng.normal(0.0003, 0.02, (T, n_stock))
    fi = np.zeros(n_stock, int)
    la = np.full(n_stock, T - 1)
    fi[:20] = rng.integers(100, T // 2, 20)
    la[20:40] = rng.integers(T // 2, T - 30, 20)
    pos = np.arange(T)[:, None]
    life = (pos >= fi) & (pos <= la)
    r = np.where(life, r, np.nan)
    r[fi, np.arange(n_stock)] = np.nan
    P = np.where(life, np.exp(np.nancumsum(np.log1p(np.nan_to_num(r)), axis=0)), np.nan)
    C = P * rng.uniform(2000, 50000, n_stock)
    shares = rng.uniform(1e6, 1e8, n_stock)
    CAP = C * shares
    V = np.where(life, rng.uniform(1e8, 1e10, (T, n_stock)), np.nan)
    Tr = life & (rng.uniform(size=(T, n_stock)) > 0.02)
    return dict(cal=cal, tick=np.array([f"{i:05d}0" for i in range(n_stock)]), C=C, R=r, P=P, V=V, CAP=CAP,
                T=Tr, life=life, fi=fi, la=la)


def _all_members(dates, tick):
    return {d: np.ones(len(tick), bool) for d in dates}


def test_stats_match_research():
    from research import evaluate, registry
    x = np.random.default_rng(1).normal(0.001, 0.02, 90)
    assert M.lrv(x) == pytest.approx(evaluate.lrv(x))
    p = np.array([0.01, 0.04, 0.3])
    assert np.allclose(M.holm(p), registry.holm(p))


def test_features_no_future():
    D = synth()
    t = 1500
    f0 = M.features_at(D, t)
    e0 = M.eligible_at(D, t, np.ones(len(D["tick"]), bool))
    D2 = {k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in D.items()}
    for k in ["C", "R", "P", "V", "CAP"]:
        D2[k][t + 1:] = D2[k][t + 1:] * 3 + 7
    D2["T"][t + 1:] = ~D2["T"][t + 1:]
    f1 = M.features_at(D2, t)
    e1 = M.eligible_at(D2, t, np.ones(len(D["tick"]), bool))
    for k in M.FEATURES:
        assert np.allclose(f0[k], f1[k], equal_nan=True), k
    assert (e0 == e1).all()
    assert set(f0) == set(M.FEATURES)


def test_train_window_ends_before_test_year():
    d = pd.Series(pd.date_range("2004-01-31", "2014-12-31", freq="ME"))
    for y in M.TEST_YEARS:
        tr = d[M.train_mask(d, y)]
        # 마지막 학습 결정의 라벨(다음 달 수익)은 y 년 1월 전에 끝난다
        assert (tr.max() + pd.offsets.MonthEnd(1)) < pd.Timestamp(y, 1, 1)
        assert not (d[M.train_mask(d, y)].dt.year >= y).any()


def test_next_returns_delist():
    D = synth()
    j = 25                                     # 중간 폐지 종목
    t = D["la"][j] - 5
    g, gdl = M.next_returns(D, t, t + 20)
    assert gdl[j] == -1.0 and g[j] > -1.0
    assert np.isfinite(g).all()


def test_simulate_costs():
    S = pd.DataFrame({"date": [pd.Timestamp("2008-01-31")] * 2 + [pd.Timestamp("2008-02-29")] * 2,
                      "ticker": ["a", "b", "a", "b"], "ret_next": [0.1, 0.0, 0.0, 0.0]})
    W = {pd.Timestamp("2008-01-31"): pd.Series({"a": 1.0}), pd.Timestamp("2008-02-29"): pd.Series({"b": 1.0})}
    out = M.simulate(S, W)
    assert out[0, 0] == pytest.approx(0.1)
    assert out[0, 1] == pytest.approx((1 - 10e-4) * 1.1 - 1)            # 첫 진입 매수만
    assert out[1, 2] == pytest.approx(1.0) and out[1, 3] == pytest.approx(1.0)
    assert out[1, 1] == pytest.approx((1 - 2 * 10e-4 - 0.003) * 1.0 - 1)


@pytest.mark.slow
def test_planted_signal_wins_end_to_end():
    D = synth()
    panel = M.build_panel(D, member_fn=_all_members)
    assert panel["date"].nunique() == 132
    o = M.evaluate(panel, verbose=False)
    assert o["plant_ex"] > 0.05 and o["plant_t"] > 10
    # 순수 잡음 → 어떤 모델도 통과하면 안 된다(우연 통과는 드물다 — 시드 고정)
    assert not any(r["passed"] for r in o["rows"])
