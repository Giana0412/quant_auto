#!/usr/bin/env python3
"""KR-3 — KR-2 의 EAR 초과수익은 크기·업종·'공시 기업' 노출 때문인가 (설계 고정 2026-12-03, 결과 보기 전).

── 왜 ──────────────────────────────────────────────────────────────────────
KR-2 에서 EAR(공시 day 0~+1 시장 대비 수익) 상위 5분위 롱온리가 적격 EW 대비 월 +0.72%(t 2.65, Holm 0.016)로 통과했다.
그러나 이벤트 시간 Q5−Q1 CAR 은 t 1.2 뿐이고 달력 초과가 Q5 CAR 보다 커서, 일부가 이벤트가 아닌 노출(작은 종목·특정 업종·
잠정실적을 내는 회사 자체) 차이일 수 있다. 🔴 같은 기간·같은 매수 목록이라 KR-2 와 독립이 아니다 — 새 증거가 아니라 KR-2 통과의
해석을 좁히는 시험이다. 독립 증거는 전진 추적(kr.ear_live)이 맡는다.

── 매수 목록 (KR-2 그대로, 바꾸지 않음) ──────────────────────────────────
kr.pead.signal_events → EAR ≥ 직전 365일 이벤트 80분위 → day +1 종가 매수, day +61 종가 매도, 매일 동일가중, 10bp + 거래세.

── 기준 3개 (보유 종목마다 맞춘다, 비용 안 뺌) ─────────────────────────────
월말 a 마다(그 달 a+1…다음 월말 동안 고정) 적격 집합 e = anomalies.eligible_at(a).
SIZE   e 의 시총 근사(a 종가 × 상장주식수) 5분위. 보유 종목 i 는 같은 경계로 분위를 매긴다(i 가 a 에 적격이 아니어도).
       기준 = Σ_{i 보유} (i 분위 e 종목 동일가중 수익) / 보유 수.
IND    DART 회사정보 업종코드(KSIC) 앞 2자리(중분류). e 안에서 5종목 미만 업종과 업종 미상은 '기타' 한 묶음.
       기준 = 보유 종목별 같은 업종(없으면 '기타') e 종목 동일가중 수익의 평균. 🔴 업종은 2026-12 현재 값(이력 없음).
EVENT  같은 기간 매매 가능한 모든 이벤트(5분위 전부, 경계가 정의된 이벤트)를 같은 규칙(day +2…+61, 동일가중)으로 든 포트폴리오의
       총수익. '잠정실적을 내는 회사를 공시 뒤 들고 있기' 자체의 수익을 뺀다 → EAR 로 고른 몫만 남는다.

── 판정 (사전 규칙) ────────────────────────────────────────────────────────
각 기준에 대해: 월 Σ(일간 순수익 − 기준) 평균의 Newey–West p < 0.05 ∧ 두 구간(2021-01 전/후) 평균 양수 ∧ 상폐 −100% 민감도 양수
(EVENT 는 기준 포트폴리오에도 같은 −100% 를 적용, SIZE·IND 기준은 KR-2 처럼 원 수익).
통과 = **세 기준 모두** 위 조건 충족 (교집합 검정이라 다중 비교 보정 없음). 하나라도 못 넘으면 "EAR 초과의 일부는 노출" 로 적는다.
점검 = PLANT(CAR 자체를 신호)도 세 기준 대비 크게 이겨야 한다. 장부 = research.registry, study "kr-ear-neutral", 기준마다 한 줄.
서술 = 매수 종목의 크기 분위·업종 분포 vs 적격 전체.

── 사전 기대 ────────────────────────────────────────────────────────────────
KR-2 전반 +0.21% 로 약했고 이벤트 시간 스프레드가 약하다. 내 예상: SIZE 는 크게 안 줄고(EW 대비라 이미 작은 종목 쪽), EVENT 대비가
가장 많이 줄어 p 0.05 를 못 넘는다 → **통과 못 함** 쪽이 조금 더 그럴듯하다(55%).

실행 (ml/ 에서):
  ../ml/headline-sentiment/.venv/bin/python -m kr.ear_neutral industry   # DART 회사정보 업종코드 (~2,900 호출, 캐시)
  ../ml/headline-sentiment/.venv/bin/python -m kr.ear_neutral run        # → kr/runs/ear_neutral.txt
"""
from __future__ import annotations

import argparse
import glob
import time

import numpy as np
import pandas as pd

from kr import anomalies as A
from kr import loader as L
from kr import pead

STUDY = "kr-ear-neutral"
INDUSTRY = L.RUNS / "dart" / "industry.parquet"
MIN_IND = 5
N_SIZE = 5
BENCHES = ["SIZE", "IND", "EVENT"]


# ── 업종 ────────────────────────────────────────────────────────────────

def corp_codes() -> pd.Series:
    """종목코드 → DART 고유번호 (공정공시 목록에서)."""
    d = pd.concat([pd.read_parquet(f, columns=["corp_code", "stock_code"])
                   for f in glob.glob(str(pead.LIST_DIR / "*.parquet"))])
    d = d[d["stock_code"].str.fullmatch(r"\d{6}")]
    return d.drop_duplicates("stock_code").set_index("stock_code")["corp_code"]


def fetch_industry():
    """적격 후보 전 종목의 KSIC 업종코드를 INDUSTRY 에 누적 (재실행 시 이어서). 받기 실패는 기록하지 않는다."""
    import signal

    from kr import dart
    ev = A.events()
    cc = corp_codes()
    done = set(pd.read_parquet(INDUSTRY)["code"]) if INDUSTRY.exists() else set()
    todo = [c for c in ev["code"] if c not in done]
    print(f"  종목 {len(ev):,} · 받을 것 {len(todo):,} · 고유번호 있음 {sum(c in cc.index for c in todo):,}", flush=True)
    r = dart.reader()

    def _alarm(*_):
        raise TimeoutError("dart company timeout")
    signal.signal(signal.SIGALRM, _alarm)
    buf, fails, t0 = [], {}, time.time()

    def flush():
        if buf:
            old = pd.read_parquet(INDUSTRY) if INDUSTRY.exists() else None
            pd.concat([old, pd.DataFrame(buf)] if old is not None else [pd.DataFrame(buf)],
                      ignore_index=True).to_parquet(INDUSTRY)
            buf.clear()

    for k, c in enumerate(todo, 1):
        key = cc.get(c, c)          # 고유번호가 없으면 종목코드로(현재 상장만 된다)
        try:
            signal.alarm(30)
            x = r.company(key)
            signal.alarm(0)
        except Exception as e:
            signal.alarm(0)
            fails[type(e).__name__] = fails.get(type(e).__name__, 0) + 1
            if sum(fails.values()) <= 3:
                print(f"  실패 {c} {type(e).__name__}: {str(e)[:120]}", flush=True)
            x = None
        if isinstance(x, dict) and x.get("status", "000") == "000":
            ind = x.get("induty_code")
            buf.append(dict(code=c, corp_code=x.get("corp_code"), induty_code=None if ind is None else str(ind)))
        elif x is not None:
            fails[f"status:{x.get('status') if isinstance(x, dict) else type(x).__name__}"] = \
                fails.get(f"status:{x.get('status') if isinstance(x, dict) else type(x).__name__}", 0) + 1
        time.sleep(L.SLEEP)
        if k % 200 == 0:
            flush()
            print(f"  {k}/{len(todo)} · {time.time() - t0:.0f}초 · 실패 {fails}", flush=True)
    flush()
    I = pd.read_parquet(INDUSTRY)
    print(f"  받기 실패 {sum(fails.values())} {fails} · 업종 있음 {I['induty_code'].notna().sum():,}/{len(I):,}")


def division(induty_code) -> str | None:
    """KSIC 업종코드 → 중분류(앞 2자리). 없거나 숫자가 아니면 None."""
    s = "" if induty_code is None else str(induty_code).strip()
    return s[:2] if len(s) >= 2 and s[:2].isdigit() else None


# ── 그룹·기준 (순수 함수) ───────────────────────────────────────────────

def size_groups(cap: np.ndarray, elig: np.ndarray, n: int = N_SIZE) -> np.ndarray:
    """적격 종목 시총으로 n분위 경계를 만들고 모든 종목에 분위(0…n−1)를 매긴다. 시총이 없으면 −1."""
    ce = cap[elig & np.isfinite(cap)]
    g = np.full(len(cap), -1)
    if len(ce) < n:
        return g
    br = np.quantile(ce, np.linspace(0, 1, n + 1)[1:-1])
    f = np.isfinite(cap)
    g[f] = np.searchsorted(br, cap[f], side="right")
    return g


def industry_groups(div: np.ndarray, elig: np.ndarray, min_n: int = MIN_IND) -> np.ndarray:
    """업종 중분류 배열(None 가능) → 그룹 이름. 적격 안에서 min_n 미만 업종·미상은 '기타'."""
    d = np.array([x if x is not None else "기타" for x in div], dtype=object)
    cnt = pd.Series(d[elig]).value_counts()
    big = set(cnt[cnt >= min_n].index) - {"기타"}
    return np.array([x if x in big else "기타" for x in d], dtype=object)


def holdings(picks: pd.DataFrame, n_days: int) -> list[list[int]]:
    """calendar_port 와 같은 보유 규칙: t_in 다음 날 … t_out 까지, 같은 종목은 한 번."""
    hold = [set() for _ in range(n_days)]
    for j, a, b in picks[["j", "t_in", "t_out"]].itertuples(index=False):
        for d in range(a + 1, min(b, n_days - 1) + 1):
            hold[d].add(j)
    return [sorted(h) for h in hold]


def matched_bench(R: np.ndarray, hold: list, month_end: np.ndarray, groups_at, elig_at) -> np.ndarray:
    """보유 종목별 같은 그룹 적격 종목 동일가중 수익의 평균. groups_at(a) → 종목별 그룹, elig_at(a) → 적격 마스크.
    🔴 그룹·적격은 직전 월말 a 의 정보만 쓴다."""
    nd = len(R)
    out = np.zeros(nd)
    for a, b in zip(month_end[:-1], month_end[1:]):
        if a < 300:
            continue
        g, e = groups_at(a), elig_at(a)
        Rb = np.nan_to_num(R[a + 1:b + 1])
        means = {}
        for key in pd.unique(g[e]):
            m = e & (g == key)
            means[key] = Rb[:, m].mean(axis=1)
        overall = Rb[:, e].mean(axis=1) if e.any() else np.zeros(b - a)
        for k, d in enumerate(range(a + 1, b + 1)):
            h = hold[d]
            if h:
                out[d] = np.mean([means.get(g[j], overall)[k] for j in h])
    return out


# ── 실행 ────────────────────────────────────────────────────────────────

def run(signals=("EAR", "PLANT"), log: bool = True) -> str:
    """log=False 는 배관 점검용(PLANT 만 돌려 EAR 숫자를 보지 않고 코드 경로를 확인)."""
    from research import registry
    lines = []

    def say(s=""):
        print(s, flush=True)
        lines.append(s)

    D = A.build()
    cal = D["cal"]
    C, R, Tr = D["C"].to_numpy(), D["R"].to_numpy(), D["T"].to_numpy()
    nd = len(cal)
    _, ev, _, _ = pead.signal_events(D)
    R_dl = pead.delist_returns(D)
    me = pead.month_ends(cal)
    I = pd.read_parquet(INDUSTRY).drop_duplicates("code").set_index("code")
    div = np.array([division(I["induty_code"].get(c)) if c in I.index else None for c in D["C"].columns], dtype=object)
    shares = D["shares"]
    elig_cache = {}

    def elig_at(a):
        if a not in elig_cache:
            elig_cache[a] = A.eligible_at(D, C, Tr, a)
        return elig_cache[a]

    def size_at(a):
        return size_groups(C[a] * shares, elig_at(a))

    def ind_at(a):
        return industry_groups(div, elig_at(a))

    say(f"KR-3 EAR 초과의 노출 점검 (크기·업종·공시기업 기준) — {pd.Timestamp.now():%Y-%m-%d %H:%M}")
    say(f"업종 코드 있음 {sum(d is not None for d in div):,}/{len(div):,} 종목")
    rows = []
    t0 = ev["t0"].to_numpy()
    for s in signals:
        sig = ev["CAR"].to_numpy() if s == "PLANT" else ev[s].to_numpy()
        br = pead.prior_breaks(t0, sig, cal)
        pick = ev[np.isfinite(br) & (sig >= br)]
        traded = ev[np.isfinite(br)]
        hold = holdings(pick, nd)
        live = cal >= cal[traded["t_in"].min()]
        ev_b = pead.calendar_port(R, traded, nd, cal, np.zeros(nd))["gross"].to_numpy()
        ev_b_dl = pead.calendar_port(R_dl, traded, nd, cal, np.zeros(nd))["gross"].to_numpy()
        benches = {"EW": (pead.eligible_ew(D),) * 2,
                   "SIZE": (matched_bench(R, hold, me, size_at, elig_at),) * 2,
                   "IND": (matched_bench(R, hold, me, ind_at, elig_at),) * 2,
                   "EVENT": (ev_b, ev_b_dl)}
        for bname, (b, b_dl) in benches.items():
            port = pead.calendar_port(R, pick, nd, cal, b)
            port_dl = pead.calendar_port(R_dl, pick, nd, cal, b_dl)
            m = pead.monthly(port["ex"][live])
            mdl = pead.monthly(port_dl["ex"][live])
            t_, p_ = A.nw_t(m.to_numpy())
            dts = pd.to_datetime([f"{y}-{mo:02d}-01" for y, mo in m.index])
            rows.append(dict(signal=s, bench=bname, ex=m.mean(), t=t_, p=p_, h1=m[dts < pead.SPLIT].mean(),
                             h2=m[dts >= pead.SPLIT].mean(), ex_dl=mdl.mean(),
                             gross_ex=pead.monthly((port["gross"] - b)[live]).mean(), months=len(m)))
        if s == "EAR":
            # 서술: 매수 종목의 크기 분위·업종 분포 vs 적격 전체 (진입일 직전 월말 기준)
            a_of = me[np.searchsorted(me, pick["t_in"].to_numpy(), side="right") - 1]   # 보유 첫날 직전 월말
            szp = np.array([size_at(a)[j] for a, j in zip(a_of, pick["j"].to_numpy())])
            inp = np.array([ind_at(a)[j] for a, j in zip(a_of, pick["j"].to_numpy())], dtype=object)
            sz_e = np.concatenate([size_at(a)[elig_at(a)] for a in np.unique(a_of)])
            in_e = np.concatenate([ind_at(a)[elig_at(a)] for a in np.unique(a_of)])
            desc_size = (pd.Series(szp).value_counts(normalize=True).sort_index(),
                         pd.Series(sz_e).value_counts(normalize=True).sort_index())
            desc_ind = (pd.Series(inp).value_counts(normalize=True), pd.Series(in_e).value_counts(normalize=True))
    T = pd.DataFrame(rows)
    T["ok"] = (T["p"] < 0.05) & (T["h1"] > 0) & (T["h2"] > 0) & (T["ex_dl"] > 0)
    ear = T[(T.signal == "EAR") & T.bench.isin(BENCHES)]
    passed = bool(ear["ok"].all())

    say(f"매수 목록 = KR-2 EAR 그대로 · 보유 day +2…+61 · 월 수 {int(T['months'].max())}")
    say()
    say(f"{'신호':<6} {'기준':<6} {'월 순초과':>9} {'NW t':>6} {'p':>7} {'전반':>7} {'후반':>7} {'상폐-100%':>9} {'총초과':>7}  조건")
    for _, r in T.iterrows():
        tag = "(KR-2 참고)" if r.bench == "EW" else ("충족" if r.ok else "미충족") if r.signal == "EAR" else "점검"
        say(f"{r.signal:<6} {r.bench:<6} {r.ex:+9.2%} {r.t:+6.2f} {r.p:7.3f} {r.h1:+7.2%} {r.h2:+7.2%} {r.ex_dl:+9.2%} "
            f"{r.gross_ex:+7.2%}  {tag}")
        if log and r.signal == "EAR" and r.bench in BENCHES:
            registry.log(STUDY, f"EAR-vs-{r.bench}", dict(base="kr-pead EAR", min_ind=MIN_IND, n_size=N_SIZE),
                         dict(ex_net_m=r.ex, t=r.t, p=r.p, h1=r.h1, h2=r.h2, ex_dl=r.ex_dl, ok=bool(r.ok),
                              passed_all=passed))
    say()
    say(f"판정: {'통과 — 세 기준 모두 충족' if passed else '통과 못 함 — ' + ', '.join(ear.loc[~ear.ok, 'bench']) + ' 대비 미충족'}")
    if not log:
        return "\n".join(lines)
    say()
    say("매수 종목 크기 분위(0 = 작음) 비중 vs 적격 전체:")
    for k in range(N_SIZE):
        say(f"  {k}: {desc_size[0].get(k, 0):6.1%}  vs {desc_size[1].get(k, 0):6.1%}")
    say("매수 종목 업종 상위 8 (KSIC 중분류) 비중 vs 적격 전체:")
    for k, v in desc_ind[0].head(8).items():
        say(f"  {k:>4}: {v:6.1%}  vs {desc_ind[1].get(k, 0):6.1%}")
    say()
    say("기준: EW = 적격 동일가중(KR-2), SIZE = 같은 시총 5분위, IND = 같은 KSIC 중분류(5종목 미만·미상은 기타), "
        "EVENT = 모든 이벤트 같은 규칙 보유(총수익).")
    say("조건 = NW p<0.05 ∧ 두 구간 양수 ∧ 상폐 −100% 양수. 통과 = SIZE·IND·EVENT 모두 충족.")
    say(f"장부 시도 수 N = {registry.n_trials(STUDY)} (study={STUDY})")
    txt = "\n".join(lines)
    (L.RUNS / "ear_neutral.txt").write_text(txt + "\n")
    T.to_csv(L.RUNS / "ear_neutral.csv", index=False)
    return txt


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["industry", "run"])
    a = ap.parse_args(argv)
    fetch_industry() if a.cmd == "industry" else run()


if __name__ == "__main__":
    main()
