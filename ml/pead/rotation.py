#!/usr/bin/env python3
"""브리핑의 지역·섹터·스타일 ETF 로테이션 순위는 신호인가 — 2009 이후 장기 검증.

── 왜 ──────────────────────────────────────────────────────────────────────
swap.py(2026-11-29)로 개별종목 순위는 정보용으로 내렸다. 브리핑에 '신호'로 남은 건 [지역]/[섹터]/[스타일]
ETF 순위(같은 info_score = 21일 ACWI 대비 초과수익 ÷ √60일 상대변동성) 하나다. 그 검증은
strategy_backtest.py 의 최근 12회뿐이었고, 그 파일 스스로 "창이 이틀 밀리면 적중률 33~67%"라고 적어 뒀다.
ETF 는 티커가 그대로라 생존편향이 없다 — 17년을 그대로 돌릴 수 있다.

── 규칙 (strategy_backtest.run 과 같은 방법론) ───────────────────────────────
유니버스 GROUPS 19개(XLC 2018-06·XLRE 2015-10 상장 전에는 없음) · 벤치 ACWI.
매 리밸런스 t(21거래일마다)에 t 종가까지로 점수 → market_metrics.build_book(상관 0.75 · 역변동성 · 20% 상한,
n=5)으로 북 → t 종가 진입, 다음 21거래일 보유. 상관·변동성 창은 브리핑처럼 직전 126거래일(6개월).
성적 = 구간 누적(북) − 구간 누적(기준), 비용 편도 10bp × Σ|Δw|.
  A   info_score (운영 그대로)
  M3  63일 ACWI 대비 초과수익 (브리핑 3개월 열)
  M12 12-1 모멘텀 (t−252 ~ t−21, 업종 모멘텀 Moskowitz–Grinblatt 1999)
  R1  −(21일 초과수익)  (반전)
  EW  그날 있는 GROUPS ETF 전부 동일가중 (신호 없음 · 기준선)

── 🔴 결정 규칙 (2026-11-29, 결과를 보기 전에 고정) ─────────────────────────
  주 검정: A − EW (10bp) 월간 차의 NW t 단측 p < .05, 그리고 2009–17 · 2018– 두 구간 모두 양수.
    통과 못 하면 [지역]/[섹터]/[스타일] 순위는 '정보용'으로 표기하고, [백테스트] 줄은 이 장기 결과로 바꾼다.
  대안(M3·M12·R1)은 EW 대비 Holm(3) p < .05 + 두 구간 양수일 때만 교체 후보.
  창 정렬: 시작일을 0~20 거래일 밀어 21가지 정렬을 모두 돌려 평균·범위를 같이 낸다 — 판정은 정렬 0.

── 결과 (2026-11-30, 2009-04 ~ 2026-10, 211회, runs/rotation.txt) ────────────────
  EW 대비 연 차 (10bp)       운영 북 규칙      NW t    21가지 정렬 범위        상위 5개 동일가중(필터 없음)
    A   info_score (운영)    −7.0%p       −4.36   −8.7 ~ −5.3            −3.4%p (t −2.46)
    M3  63일 초과             −5.7         −3.58   −6.8 ~ −5.3            −0.5   (t −0.43)
    M12 12-1 모멘텀           −5.4         −3.27   −5.9 ~ −4.3            +1.1   (t +0.69)
    R1  1개월 반전             −4.8         −2.87   −7.3 ~ −4.8            −1.6   (t −1.33)
  무작위 순위 + 운영 북 규칙(10회): −6.7%p [−7.9, −5.4] · 평균 투자 81%.
  결정 규칙: **주 검정 탈락**(A 두 구간 모두 음수 −9.1/−4.9%p), 대안도 전부 탈락.
  · 손실 대부분은 순위가 아니라 **북 규칙**(build_book)에서 나온다 — 무작위 순위로 짜도 −6.7%p. 역변동성 가중이
    20% 상한에 걸린 몫을 재분배하지 않아 ~19% 가 현금으로 남고, 저변동성(유틸리티·필수소비재 등)으로 기운다.
  · 순위 자체도 도움이 안 된다: info_score 상위 5개를 그냥 사도 −3.4%p(t −2.5). 12-1 모멘텀만 +1.1%p(유의 X).
  · strategy_backtest.py 의 최근 12회 숫자는 이 규칙을 '대충 되긴 하나'로 읽게 했지만 장기로는 21가지 정렬 전부 음수.
  점검: 미래 21일 수익을 점수로 심으면 +17%p(북 규칙의 상한·현금 때문에 작다) · 신호 하루 늦춤 −7.0 → −6.3%p.
  → 규칙대로: 브리핑의 [지역]/[섹터]/[스타일] 순위는 정보용 표기, [백테스트] 첫 줄에 이 장기 결과.

실행: ../../.automation/.venv/bin/python rotation.py      (첫 실행에 yfinance 로 받아 runs/etf.pkl 캐시)
"""
from __future__ import annotations

import sys
from math import erfc, sqrt
from pathlib import Path

import numpy as np
import pandas as pd

AUTO = Path(__file__).resolve().parents[2] / ".automation"
sys.path.insert(0, str(AUTO))
from market_metrics import GROUPS, build_book  # noqa: E402  실제 운용 규칙 그대로

RUNS = Path(__file__).resolve().parent / "runs"
CACHE = RUNS / "etf.pkl"
H, LB, WIN, N = 21, 21, 126, 5
COST = 10
START = "2009-04-01"
SPLIT = "2018-01-01"


def prices() -> pd.DataFrame:
    if CACHE.exists():
        return pd.read_pickle(CACHE)
    import yfinance as yf
    tick = {"ACWI": "ACWI"}
    for g in GROUPS.values():
        tick.update({t: t for t in g})
    px = yf.download(list(tick), start="2008-01-01", interval="1d", progress=False, auto_adjust=True)["Close"]
    px = px.dropna(subset=["ACWI"])
    RUNS.mkdir(exist_ok=True)
    px.to_pickle(CACHE)
    return px


def scores(px: pd.DataFrame) -> dict[str, pd.DataFrame]:
    b = px["ACWI"]
    U = px.drop(columns="ACWI")
    e1 = (U / U.shift(LB) - 1).sub(b / b.shift(LB) - 1, axis=0) * 100
    R = U.pct_change(fill_method=None)
    rel = R.sub(b.pct_change(), axis=0)
    rv = rel.rolling(60, min_periods=60).std() * np.sqrt(252) * 100
    A = e1 / rv ** 0.5                                     # market_metrics.info_score (VOL_PENALTY 0.5)
    m3 = (U / U.shift(63) - 1).sub(b / b.shift(63) - 1, axis=0)
    m12 = U.shift(21) / U.shift(252) - 1
    ok = U.notna() & U.shift(252).notna() & rv.notna()     # 같은 후보 풀: 1년 이력
    return {k: v.where(ok) for k, v in {"A": A, "M3": m3, "M12": m12, "R1": -e1}.items()}


def plain_top(ranked, n=N):
    """분해용: 상관 필터·역변동성·상한 없이 상위 n개 동일가중, 100% 투자."""
    top = [r[3] for r in ranked[:n]]
    return {c: 1 / len(top) for c in top}


def run(px: pd.DataFrame, S: dict, offset: int = 0, builder=None) -> pd.DataFrame:
    b = px["ACWI"].to_numpy()
    U = px.drop(columns="ACWI")
    cols = list(U.columns)
    Uv = U.to_numpy()
    t0 = px.index.searchsorted(pd.Timestamp(START)) + offset
    prev = {k: pd.Series(0.0, index=cols) for k in list(S) + ["EW"]}
    rows = []
    for t in range(t0, len(px) - H, H):
        avail = [c for j, c in enumerate(cols) if np.isfinite(Uv[t, j]) and np.isfinite(S["A"].iat[t, j])]
        if len(avail) < 8:
            continue
        seg = np.vstack([Uv[t:t + H + 1]])                 # t 종가 진입 → t+H 종가
        gross = seg[-1] / seg[0] - 1
        bench = b[t + H] / b[t] - 1
        hist = U.iloc[t - WIN + 1:t + 1][avail]              # 🔴 t 까지만 — 상관·변동성 창
        r = dict(date=px.index[t], n=len(avail))
        books = {"EW": {c: 1 / len(avail) for c in avail}}
        for k, sc in S.items():
            v = sc.iloc[t][avail].dropna().sort_values(ascending=False)
            ranked = [(float(x), 0.0, float("nan"), c, "") for c, x in v.items()]
            w = builder(ranked) if builder else build_book(hist, None, ranked, cap=0.20, corr_cap=0.75, n=N)[0]
            books[k] = w
        for k, w in books.items():
            ws = pd.Series(w, dtype=float).reindex(cols).fillna(0.0)
            g = float(np.nansum(ws.to_numpy() * gross))          # 미배분 몫은 현금(0)
            to = float((ws - prev[k]).abs().sum())
            r[f"{k}|g"], r[f"{k}|to"], r[f"{k}|inv"] = g, to, float(ws.sum())
            prev[k] = ws
        r["bench"] = bench
        rows.append(r)
    return pd.DataFrame(rows).set_index("date")


def net(res, k):
    return res[f"{k}|g"] - COST / 1e4 * res[f"{k}|to"]


def nw_t(x) -> float:
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    n = len(x)
    lag = int(np.floor(4 * (n / 100) ** (2 / 9)))
    e = x - x.mean()
    s = e @ e / n
    for k in range(1, lag + 1):
        s += 2 * (1 - k / (lag + 1)) * (e[k:] @ e[:-k]) / n
    return x.mean() / np.sqrt(s / n)


def p1(t):
    return 0.5 * erfc(t / sqrt(2))


def main():
    lines = []

    class Tee:
        def write(self, s):
            sys.__stdout__.write(s)
            lines.append(s)

        def flush(self):
            sys.__stdout__.flush()

    sys.stdout = Tee()
    px = prices()
    S = scores(px)
    print(f"[데이터] GROUPS {px.shape[1] - 1}개 ETF + ACWI · {px.index[0].date()}~{px.index[-1].date()} · 리밸런스 {H}거래일"
          f" · 북 n={N}(상관 0.75 · 역변동성 · 20%) · 비용 편도 {COST}bp")
    res = run(px, S, 0)
    ppy = 252 / H
    print(f"\n[정렬 0]  리밸런스 {len(res)}회 · {res.index[0].date()}~{res.index[-1].date()} · 평균 ETF {res['n'].mean():.0f}개")
    print(f"  {'':<5}{'기간':<10}{'투자':>5}{'회전':>6}{'ACWI 대비 연':>13}{'적중':>6}{'EW 대비 연':>12}{'NW t':>7}{'월 승률':>8}")
    halves = [("2009–17", START, SPLIT), ("2018–", SPLIT, "2100"), ("전체", START, "2100")]
    stats = {}
    for k in ["EW", "A", "M3", "M12", "R1"]:
        for lab, a, b_ in halves:
            q = res[(res.index >= a) & (res.index < b_)]
            x = net(q, k) - q["bench"]
            cell = ""
            if k != "EW":
                d = net(q, k) - net(q, "EW")
                cell = f"{d.mean() * ppy * 100:>+11.2f}%{nw_t(d):>+7.2f}{(d > 0).mean():>8.0%}"
                stats[(k, lab)] = (d.mean(), nw_t(d))
            print(f"  {k if lab == halves[0][0] else '':<5}{lab:<10}{q[f'{k}|inv'].mean():>5.0%}{q[f'{k}|to'].mean() / 2:>6.0%}"
                  f"{x.mean() * ppy * 100:>+12.2f}%{(x > 0).mean():>6.0%}" + cell)

    # ── 창 정렬 21가지 ─────────────────────────────────────────────────
    print("\n[창 정렬 21가지]  시작일을 0~20 거래일 밀었을 때 EW 대비 연 차(10bp) — 평균 [최소, 최대] · t>2 인 정렬 수")
    off = {k: [] for k in ["A", "M3", "M12", "R1"]}
    for o in range(21):  # 느리다(~4분)
        r = run(px, S, o)
        for k in off:
            d = net(r, k) - net(r, "EW")
            off[k].append((d.mean() * ppy, nw_t(d)))
    for k, v in off.items():
        m = np.array([x for x, _ in v])
        ts = np.array([t for _, t in v])
        print(f"  {k:<5}{m.mean() * 100:>+7.2f}% [{m.min() * 100:+.2f}, {m.max() * 100:+.2f}]  · |t| 범위 {ts.min():+.2f}~{ts.max():+.2f}"
              f" · t>2 {int((ts > 2).sum())}/21")

    # ── 결정 ───────────────────────────────────────────────────────────
    print("\n[결정 규칙]")
    mA, tA = stats[("A", "전체")]
    okA = p1(tA) < .05 and stats[("A", "2009–17")][0] > 0 and stats[("A", "2018–")][0] > 0
    print(f"  주 검정 A − EW: 연 {mA * ppy * 100:+.2f}% · t {tA:+.2f} · 단측 p {p1(tA):.3f} · 구간"
          f" {stats[('A', '2009–17')][0] * ppy * 100:+.2f}/{stats[('A', '2018–')][0] * ppy * 100:+.2f}% → {'통과' if okA else '탈락'}")
    ps = {k: p1(stats[(k, '전체')][1]) for k in ("M3", "M12", "R1")}
    order = sorted(ps, key=ps.get)
    hp, run_ = {}, 0.0
    for i, k in enumerate(order):
        run_ = max(run_, min(1.0, (3 - i) * ps[k]))
        hp[k] = run_
    for k in ("M3", "M12", "R1"):
        ok = hp[k] < .05 and stats[(k, "2009–17")][0] > 0 and stats[(k, "2018–")][0] > 0
        print(f"  대안 {k:<4} − EW: t {stats[(k, '전체')][1]:+.2f} · Holm p {hp[k]:.3f} → {'교체 후보' if ok else '탈락'}")

    # ── 점검 ───────────────────────────────────────────────────────────
    print("\n[점검]")
    U = px.drop(columns="ACWI")
    fut = (U.shift(-H) / U - 1).where(S["A"].notna())           # 🔴 일부러 미래 — 배관 확인용
    r = run(px, {"A": fut, "M3": S["M3"], "M12": S["M12"], "R1": S["R1"]}, 0)
    d = net(r, "A") - net(r, "EW")
    print(f"  (a) 다음 21일 수익을 점수로 심음: EW 대비 연 {d.mean() * ppy * 100:+.1f}% (커야 정상)")
    Sl = {k: v.shift(1) for k, v in S.items()}
    r = run(px, Sl, 0)
    d = net(r, "A") - net(r, "EW")
    print(f"  (b) 신호를 하루 늦춤: A − EW 연 {mA * ppy * 100:+.2f}% → {d.mean() * ppy * 100:+.2f}%")
    # ── 분해: 신호 몫 vs 북 구성 몫 ─────────────────────────────────────
    print("\n[분해]  EW 대비 연 차(10bp, 정렬 0) — 북 구성(상관 0.75·역변동성·20% 상한)이 깎는 몫과 순위가 깎는 몫")
    rp = run(px, S, 0, builder=plain_top)
    rng = np.random.default_rng(0)
    rand = []
    for _ in range(10):
        Sr = {"A": pd.DataFrame(rng.random(S["A"].shape), index=S["A"].index, columns=S["A"].columns).where(S["A"].notna())}
        rr = run(px, Sr, 0)
        rand.append((net(rr, "A") - net(rr, "EW")).mean() * ppy)
        inv_r = rr["A|inv"].mean()
    for k in ("A", "M3", "M12", "R1"):
        d = net(rp, k) - net(rp, "EW")
        print(f"  {k:<5} 상위 {N}개 동일가중(필터 없음): {d.mean() * ppy * 100:+.2f}% (t {nw_t(d):+.2f})"
              f"   · 운영 북 규칙: {stats[(k, '전체')][0] * ppy * 100:+.2f}%")
    print(f"  무작위 순위 + 운영 북 규칙 (10회): 평균 {np.mean(rand) * 100:+.2f}% [{min(rand) * 100:+.2f}, {max(rand) * 100:+.2f}]"
          f" · 평균 투자 {inv_r:.0%} — 순위와 무관하게 북 규칙이 내는 몫")

    print("\n  한계: 순위표(19개)는 브리핑에서 '어디로 기우나' 읽는 용도이고, 여기 북(5개)은 그 순위를 그대로 샀을 때다."
          "\n  ETF 보수·세금 없음 · 종가 체결 · 미배분은 현금 0%.")
    pd.DataFrame(res).to_csv(RUNS / "rotation.csv")
    sys.stdout = sys.__stdout__
    (RUNS / "rotation.txt").write_text("".join(lines))


if __name__ == "__main__":
    main()
