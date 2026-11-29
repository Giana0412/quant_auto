#!/usr/bin/env python3
"""운영 스크리너(info_score)를 무엇으로 바꿀까 — 같은 유니버스·같은 비용·**운영 북 그대로**로 비교하고 결정한다.

── 왜 ──────────────────────────────────────────────────────────────────────
signals.py(KAN-11) 는 info_score 상위 5분위가 S&P 500 동일가중(U)보다 연 1.8~2.1%p 못하고, 10bp 부터는
어떤 신호도 U 를 못 넘는다는 걸 보였다. 결론은 "교체 여부는 사용자 판단"으로 남았다. 빠진 것 셋:
  ① 운영 북은 상위 5분위(~100종목)가 아니라 **6종목**(상관 0.75 상한 · 역변동성 · 종목 20% · 섹터 상한)이다.
     6종목이면 잡음이 크다 — 몇 달 단위로 U 를 이길 확률이 얼마인지가 실제로 사람이 보는 숫자다.
  ② 후보에 저변동성(L)·PEAD(P)가 없었다. 둘은 이 저장소에서 따로 양(+)의 흔적을 남긴 신호다
     (KAN-23/27 저위험 α, pead.py drift20 2020 이후, 에이전트 알파 시험 구간 1등).
  ③ 결정 규칙이 없었다. 아래에 **돌리기 전에** 적는다.

── 후보 (전부 신호 s = t−1 종가까지, 진입 t 종가, 월간 21거래일 보유) ────────────
  A  info_score     운영 그대로 (overlay.screen_a)
  M  12-1 모멘텀     C[s−21]/C[s−252] − 1
  R  1개월 반전      −(21일 SPY 대비 초과수익)
  L  저변동성        −(직전 252일 일간수익 표준편차)
  P  PEAD+          최근 10거래일 안 발표 · 직전 90일 SUE 백분위 ≥ 80% 종목을 백분위 순으로.
                    (진입은 반응일+1 종가부터 — overlay.flag_matrices 그대로) 후보가 모자라면 그 회차는 U.
  U  기준선          후보 풀 전부 동일가중 (신호 없음)
후보 풀은 모든 신호에 같다: 그날 S&P 500 편입 · A 의 필터(21일 고저폭 ≥5%, 이력) · 252일 이력.

── 두 틀 ───────────────────────────────────────────────────────────────────
F1 5분위   각 신호 상위 5분위 동일가중 (KAN-11 과 같은 틀 — 신호의 방향)
F2 운영 북  각 신호 순위대로 market_metrics.build_book 규칙을 옮겨 6종목:
            상관(직전 126일 일간수익) 0.75 넘으면 건너뜀 · 역변동성 · 종목 20% 상한 · 합 ≤100% ·
            섹터 상한(기술 50 · 에너지/헬스케어 20 · 금융 10 · 나머지 20, 편출 종목은 섹터 미상 = 상한 없음) ·
            못 채운 몫은 현금(초과수익 0).
수익 = SPY 대비 베타조정 초과수익(overlay.beta_excess) · 비용 = 편도 c bp × Σ|Δw|.

── 🔴 결정 규칙 (2026-11-29, 결과를 보기 전에 고정) ─────────────────────────
  X 가 A 를 대신하려면 F1 · 10bp 에서
    (a) X − U 월간 순수익 차의 NW t 로 단측 p, 후보 5개(A·M·R·L·P) Holm 보정 후 p < .05, 그리고
    (b) 2014–19 · 2020– 두 구간 모두 X − U > 0.
  아무도 통과 못 하면: 순위를 "매수 후보"로 내놓지 않는다 — 브리핑은 신호 없는 유니버스 표(정보용)로,
  페이퍼 북은 회전이 가장 낮은 규칙으로 바꾼다. F2 는 결정에 쓰지 않고, 6종목 북의 잡음 크기를 알리는 데만 쓴다.
🔴 M·R·U 는 KAN-11 에서 이미 같은 기간에 봤다 — 깨끗한 시험 구간이 아니다. L·P 도 다른 틀에서 본 신호다.
   그래서 이 결정은 "이길 근거가 있는가"를 묻는 보수적 규칙이고, 통과해도 과대추정 쪽이다.

── 결과 (2026-11-29, 2014-01 ~ 2026-11, 월간 149회, runs/swap.txt) ─────────────
  U 대비 연 차 (10bp)          F1 5분위      NW t     F2 6종목 북    NW t    북이 3년 누적으로 U 를 이긴 창
    A  info_score (운영)       −3.6%p       −1.96     −2.8%p       −0.79        20%
    M  12-1 모멘텀              −1.1         −0.54     −2.3         −0.44        34%
    R  1개월 반전                −0.7         −0.44     −3.5         −0.62        37%
    L  저변동성                  +2.2         +1.23     +4.1         +1.82        94%
    P  PEAD+                   +4.2         +1.65     +1.5         +0.57        49%
  결정 규칙: **통과 없음.** 가장 가까운 P 도 Holm p .25, L 은 .44 이고 2020– 구간에서 0(+1bp/월).
  · 운영 스크리너(A)는 두 틀·두 구간 모두 U 아래다 — 5개 중 유일하게 F1 t 가 −2 근처.
  · 6종목 북은 잡음이 크다: A 를 들고 12개월 뒤 U 를 이길 확률 43%, 5–95% 범위 −21~+19%p.
    1년 성적으로는 좋은 신호와 나쁜 신호를 거의 못 가른다.
  · L 은 북으로 옮겨도 유일하게 꾸준하다(36개월 창 94% 양수, 95% 하단 −1.6%p) — 다만 2014–19 몫이 크고
    F1 2020– 는 0 이다. 저변동성 이상현상은 이 저장소 밖에서도 잘 알려져 있어 '새 발견'이 아니라 과거 재확인이다.
  · P 는 실적 시즌에만 켜진다(회차의 48%). 하루 늦추면 +4.2 → +2.5%p — 반응일 직후 며칠에 몰려 있어 실행 지연에 민감.
  점검: KAN-11 재현(A −3.50 vs −3.33%, U −1.51 vs −1.52%) · 미래 수익을 점수로 심으면 F1 +115%·F2 +224% ·
        신호를 하루 늦춰도 A·L 은 거의 그대로(시점 경계에 기대는 결과가 아니다).
  → 규칙대로: 브리핑의 순위표는 매수 후보가 아니라 정보로 낮추고, 페이퍼 북은 회전이 가장 낮은 U(동일가중)로.

실행: ../headline-sentiment/.venv/bin/python swap.py     (runs/*.pkl 캐시만 · runs/swap.txt 저장)
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from overlay import (RUNS, SPLITS, START, beta_excess, event_table, flag_matrices, load, member_matrix, nw_t,
                     screen_a)

H = 21
COSTS = (0, 10, 25)
TOP_Q = 0.8
BOOK_N, CAP, CORR_CAP, CORR_WIN = 6, 0.20, 0.75, 126
MIN_POSITION = 0.05
SECTOR_CAPS = {"Information Technology": 0.50, "Energy": 0.20, "Health Care": 0.20, "Financials": 0.10}
SECTOR_CAP_DEFAULT = 0.20
CANDS = ["A  info_score (운영)", "M  12-1 모멘텀", "R  1개월 반전", "L  저변동성", "P  PEAD+"]
BASE = "U  동일가중"


def signals(C: pd.DataFrame, rec: np.ndarray, P: np.ndarray) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    b = C["SPY"]
    R = C.pct_change(fill_method=None)
    e1 = (C / C.shift(21) - 1).sub(b / b.shift(21) - 1, axis=0)
    A = screen_a(C)
    hist = C.rolling(252, min_periods=240).count() >= 240
    pool = A.notna() & hist
    S = {
        CANDS[0]: A,
        CANDS[1]: C.shift(21) / C.shift(252) - 1,
        CANDS[2]: -e1,
        CANDS[3]: -R.rolling(252, min_periods=240).std(),
    }
    # P: 진입일 t 에 켜진 플래그는 신호일 s=t−1 행으로 읽힌다 — 한 칸 당겨 둔다(rec[t] ↔ 행 t−1).
    Pt = np.where(rec & (P >= 0.8), P, np.nan)
    S[CANDS[4]] = pd.DataFrame(Pt, index=C.index, columns=C.columns).shift(-1)
    S = {k: v.where(pool) for k, v in S.items()}
    return S, pool


def book(order: np.ndarray, Rwin: np.ndarray, sec: list, vol: np.ndarray) -> dict[int, float]:
    """market_metrics.build_book 규칙. order = 점수 내림차순 열 번호."""
    chosen, used = [], {}
    for j in order:
        if len(chosen) >= BOOK_N:
            break
        s = sec[j]
        cap_s = None if s is None else SECTOR_CAPS.get(s, SECTOR_CAP_DEFAULT)
        if cap_s is not None and cap_s - used.get(s, 0.0) < MIN_POSITION:
            continue
        if chosen:
            x = Rwin[:, j]
            ok = np.isfinite(x)
            c = 0.0
            for k in chosen:
                y = Rwin[:, k]
                m = ok & np.isfinite(y)
                if m.sum() > 20:
                    c = max(c, abs(np.corrcoef(x[m], y[m])[0, 1]))
            if c > CORR_CAP:
                continue
        chosen.append(j)
        if cap_s is not None:
            used[s] = used.get(s, 0.0) + min(CAP, cap_s - used.get(s, 0.0))
    if not chosen:
        return {}
    v = vol[chosen]
    if len(chosen) < 2 or not np.all(np.isfinite(v) & (v > 0)):
        w = {j: min(CAP, 1 / len(chosen)) for j in chosen}
    else:
        inv = 1 / v
        raw = inv / inv.sum() * min(1.0, CAP * len(chosen))
        w = {j: min(CAP, float(r)) for j, r in zip(chosen, raw)}
    by = {}
    for j in w:
        if sec[j] is not None:
            by.setdefault(sec[j], []).append(j)
    for s, js in by.items():
        lim, tot = SECTOR_CAPS.get(s, SECTOR_CAP_DEFAULT), sum(w[j] for j in js)
        if tot > lim + 1e-9:
            for j in js:
                w[j] *= lim / tot
    return w


def backtest(S: dict, pool: pd.DataFrame, EXv, Rv, Cv, M, idx, sec) -> dict[str, pd.DataFrame]:
    T, J = EXv.shape
    cs = np.vstack([np.zeros(J), np.cumsum(np.nan_to_num(EXv), axis=0)])
    Sv = {k: v.to_numpy() for k, v in S.items()}
    PV = pool.to_numpy()
    vol126 = pd.DataFrame(Rv).rolling(CORR_WIN, min_periods=60).std().to_numpy()
    t0 = idx.searchsorted(pd.Timestamp(START))
    names = [BASE] + CANDS
    prev = {(f, k): np.zeros(J) for f in ("F1", "F2") for k in names}
    rows = {f: [] for f in ("F1", "F2")}
    for t in range(max(t0, 252), T - H, H):
        s = t - 1
        elig = M[s] & PV[s] & np.isfinite(Cv[t])
        if elig.sum() < 50:
            continue
        fwd = cs[t + H + 1] - cs[t + 1]
        u = elig / elig.sum()
        Rwin = Rv[s - CORR_WIN + 1:s + 1]
        r1, r2 = dict(date=idx[t]), dict(date=idx[t])
        for k in names:
            if k == BASE:
                w1 = w2 = u
                act = True
            else:
                sc = np.where(elig, Sv[k][s], np.nan)
                ok = np.isfinite(sc)
                act = ok.sum() >= BOOK_N
                if not act:                                   # P 의 실적 비수기 — 그 회차는 U
                    w1 = w2 = u
                else:
                    top = ok & (sc >= np.nanquantile(sc, TOP_Q)) if ok.sum() >= 25 else ok
                    w1 = top / top.sum()
                    order = np.argsort(-np.where(ok, sc, -np.inf))[:ok.sum()]
                    bw = book(order, Rwin, sec, vol126[s])
                    w2 = np.zeros(J)
                    for j, x in bw.items():
                        w2[j] = x
            for f, w, r in (("F1", w1, r1), ("F2", w2, r2)):
                r[f"{k}|g"] = float(w @ fwd)
                r[f"{k}|to"] = float(np.abs(w - prev[(f, k)]).sum())
                r[f"{k}|act"] = act
                r[f"{k}|n"] = int((w > 0).sum())
                r[f"{k}|inv"] = float(w.sum())
                prev[(f, k)] = w
        rows["F1"].append(r1)
        rows["F2"].append(r2)
    return {f: pd.DataFrame(v).set_index("date") for f, v in rows.items()}


def holm(p: dict) -> dict:
    ks = sorted(p, key=p.get)
    out, run = {}, 0.0
    for i, k in enumerate(ks):
        run = max(run, min(1.0, (len(ks) - i) * p[k]))
        out[k] = run
    return out


def norm_sf(z: float) -> float:
    from math import erfc, sqrt
    return 0.5 * erfc(z / sqrt(2))


def net(res, k, c):
    return res[f"{k}|g"] - c / 1e4 * res[f"{k}|to"]


def table(res: pd.DataFrame, title: str, out: list, frame: str):
    ppy = 252 / H
    print(f"\n[{title}]  리밸런스 {len(res)}회 · 월간 · 연수익(샤프) · 회전 = 회당 편도 교체율 · U 대비 차는 10bp 기준")
    print(f"  {'':<22}{'기간':<9}{'종목':>5}{'투자':>6}{'회전':>6}" + "".join(f"{f'{c}bp':>16}" for c in COSTS)
          + f"{'U 대비':>10}{'NW t':>7}{'월 승률':>8}")
    for k in [BASE] + CANDS:
        for plab, a, b in SPLITS:
            q = res[(res.index >= a) & (res.index < b)]
            cells, rec = "", dict(frame=frame, signal=k, period=plab)
            for c in COSTS:
                x = net(q, k, c)
                ann, sh = x.mean() * ppy, x.mean() / x.std() * np.sqrt(ppy)
                cells += f"{ann * 100:>+8.2f}% ({sh:>+5.2f})"
                rec[f"ann{c}"], rec[f"sh{c}"] = ann, sh
            inc = ""
            if k != BASE:
                d = net(q, k, 10) - net(q, BASE, 10)
                inc = f"{d.mean() * ppy * 100:>+9.2f}%{nw_t(d):>+7.2f}{(d > 0).mean():>8.0%}"
                rec.update(inc10=d.mean() * ppy, t10=nw_t(d), hit=(d > 0).mean())
            print(f"  {k if plab == SPLITS[0][0] else '':<22}{plab:<9}{q[f'{k}|n'].mean():>5.0f}"
                  f"{q[f'{k}|inv'].mean():>6.0%}{q[f'{k}|to'].mean() / 2:>6.0%}" + cells + inc)
            out.append(rec)


def noise(res: pd.DataFrame, months=(2, 6, 12, 36)):
    """6종목 북: m 개월 누적으로 U 를 이길 확률 (겹치는 창, 10bp)."""
    print(f"\n[F2 운영 북의 잡음]  m 개월 누적 (북 − U, 10bp) 이 양수인 창의 비율 · 5–95% 범위 (겹치는 창)")
    print(f"  {'':<22}" + "".join(f"{f'{m}개월':>22}" for m in months))
    for k in CANDS:
        d = net(res, k, 10) - net(res, BASE, 10)
        cells = ""
        for m in months:
            r = d.rolling(m).sum().dropna()
            cells += f"{(r > 0).mean():>6.0%} [{r.quantile(.05) * 100:>+5.1f},{r.quantile(.95) * 100:>+5.1f}]%"
        print(f"  {k:<22}{cells}")


def main():
    lines = []

    class Tee:
        def write(self, s):
            sys.__stdout__.write(s)
            lines.append(s)

        def flush(self):
            sys.__stdout__.flush()

    sys.stdout = Tee()
    win, sector, E, C, V = load()
    EX = beta_excess(C)
    D = event_table(E, C, win)
    T, J = C.shape
    M = member_matrix(win, C.columns, C.index)
    M[:, list(C.columns).index("SPY")] = False
    rec, P = flag_matrices(D, T, J)
    S, pool = signals(C, rec, P)
    sec = [None if sector.get(c) in (None, "(편출)") else sector[c] for c in C.columns]   # 편출 = 섹터 미상
    Rv = C.pct_change(fill_method=None).to_numpy()
    print(f"[데이터] S&P 500 (편입 이력, 편출 포함) · {C.index[0].date()}~{C.index[-1].date()} · 월간 리밸런스"
          f" · 수익 = SPY 대비 베타조정 초과 · 섹터 미상 {sum(x is None for x in sec)}종목")
    res = backtest(S, pool, EX.to_numpy(), Rv, C.to_numpy(), M, C.index, sec)
    out = []
    table(res["F1"], "F1 상위 5분위 동일가중", out, "F1")
    table(res["F2"], "F2 운영 북 (6종목 · 상관 0.75 · 역변동성 · 20% · 섹터 상한)", out, "F2")
    noise(res["F2"])
    pa = res["F1"]["P  PEAD+|act"].mean()
    print(f"\n  P 가 6종목 이상 후보를 가진 회차 {pa:.0%} — 나머지는 U 를 들었다.")

    # ── 결정 ────────────────────────────────────────────────────────────
    print("\n[결정 규칙]  F1 · 10bp · X − U > 0 단측, Holm(5) p < .05, 그리고 두 구간 모두 양수")
    f1, ps, sub = res["F1"], {}, {}
    for k in CANDS:
        d = net(f1, k, 10) - net(f1, BASE, 10)
        ps[k] = norm_sf(nw_t(d))
        sub[k] = [float((d[(d.index >= a) & (d.index < b)]).mean()) for _, a, b in SPLITS[:2]]
    hp = holm(ps)
    winners = []
    for k in CANDS:
        okk = hp[k] < .05 and all(x > 0 for x in sub[k])
        winners += [k] if okk else []
        print(f"  {k:<22} 단측 p {ps[k]:.3f} · Holm {hp[k]:.3f} · 구간별 월 {sub[k][0] * 1e4:+.0f}/{sub[k][1] * 1e4:+.0f}bp"
              f" → {'통과' if okk else '탈락'}")
    to = {k: f1[f"{k}|to"].mean() / 2 for k in [BASE] + CANDS}
    lo = min(to, key=to.get)
    print(f"  → {'교체 후보: ' + ', '.join(winners) if winners else '통과 없음 — 순위를 매수 후보로 내지 않는다'}"
          f" · 회전 최저 규칙 {lo} ({to[lo]:.0%}/월)")

    # ── 점검 ────────────────────────────────────────────────────────────
    print("\n[점검]")
    # (a) KAN-11 재현: 같은 후보 풀 조건(252일 이력 추가)만 다르다 — 숫자가 가까워야 한다
    a0 = net(f1, CANDS[0], 0).mean() * 252 / H
    u0 = net(f1, BASE, 0).mean() * 252 / H
    print(f"  (a) F1 A {a0 * 100:+.2f}% · U {u0 * 100:+.2f}% (0bp, 전체) — KAN-11 −3.33% · −1.52% (후보 풀에 252일 이력 조건 추가)")
    # (b) 심은 신호: 다음 달 초과수익을 그대로 점수로 주면 F1·F2 모두 크게 이겨야 한다 → 백테스트 배관 확인
    cs = np.vstack([np.zeros(J), np.cumsum(np.nan_to_num(EX.to_numpy()), axis=0)])
    fut = np.full((T, J), np.nan)
    for s in range(T - H - 2):
        fut[s] = cs[s + H + 2] - cs[s + 2]                 # 신호일 s → 진입 t=s+1 → t+1..t+H
    Sx = dict(S)
    Sx[CANDS[0]] = pd.DataFrame(fut, index=C.index, columns=C.columns).where(pool)
    rx = backtest({k: Sx[k] for k in CANDS[:1]} | {k: S[k] for k in CANDS[1:]}, pool, EX.to_numpy(), Rv,
                  C.to_numpy(), M, C.index, sec)
    for f in ("F1", "F2"):
        d = net(rx[f], CANDS[0], 10) - net(rx[f], BASE, 10)
        print(f"  (b) 미래 수익을 점수로 심음 · {f}: U 대비 연 {d.mean() * 252 / H * 100:+.0f}% (커야 정상)")
    # (c) 하루 늦게 보면(신호를 한 칸 더 늦춰도) 결과가 크게 안 바뀌어야 한다 — 신호 시점 경계 확인
    Sl = {k: v.shift(1) for k, v in S.items()}
    rl = backtest(Sl, pool, EX.to_numpy(), Rv, C.to_numpy(), M, C.index, sec)
    for k in CANDS:
        a_ = (net(f1, k, 10) - net(f1, BASE, 10)).mean() * 252 / H
        b_ = (net(rl["F1"], k, 10) - net(rl["F1"], BASE, 10)).mean() * 252 / H
        print(f"  (c) 하루 늦춤 · {k:<22} U 대비 {a_ * 100:+.2f}% → {b_ * 100:+.2f}%")

    print("\n  한계: 유니버스 S&P 500(운영은 섹터·스타일·중소형 ETF 상위 보유 — 소급 불가) · 벤치 SPY(운영 ACWI)"
          "\n  · 상폐 수익 0 · 헤지 비용 없음 · 보유 중 비중 표류 무시 · 청산 규칙(익절·손절) 미반영."
          "\n  · M·R·U 는 KAN-11 에서 같은 기간을 이미 봤다 — 깨끗한 시험 구간이 아니다.")
    pd.DataFrame(out).to_csv(RUNS / "swap.csv", index=False)
    sys.stdout = sys.__stdout__
    (RUNS / "swap.txt").write_text("".join(lines))


if __name__ == "__main__":
    main()
