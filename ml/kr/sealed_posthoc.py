# 실행: cd ml && PYTHONPATH=. ../ml/headline-sentiment/.venv/bin/python kr/sealed_posthoc.py  (장부에 한 줄 더 쓴다 — 다시 돌리지 않는다)
"""KR-5 결과 뒤 점검(사후, 판정 아님): 등락률이 비조정 감자·재상장으로 +100% 넘는 셀을 시장EW 에서 빼고 EAR·CAR 다시."""
import numpy as np, pandas as pd, warnings, json
warnings.filterwarnings("ignore")
from kr import kr_ml as M, pead as P, sealed as S
from research import registry
D, raw, ev0, ev = S._load()
bad = np.nan_to_num(D["R"]) > 1.0
R_mkt = np.where(bad, np.nan, D["R"])
orig = P.market_ew
P.market_ew = lambda R, Tr: orig(R_mkt, Tr)          # EAR·CAR 의 시장EW 만 바꾼다 (포트폴리오 수익은 그대로)
se = S.signals(ev, D)
P.market_ew = orig
cal = D["cal"]
bench = S.eligible_ew(D, lambda d: M.members(d, D["tick"]))
R_dl = S.delist_returns(D)
r = S.evaluate_signal(se, se["EAR"].to_numpy(), D, bench, R_dl)
sig = se["EAR"].to_numpy()
qs = np.column_stack([P.prior_breaks(se["t0"].to_numpy(), sig, cal, q) for q in (0.2, 0.4, 0.6, 0.8)])
tin = cal[se["t_in"].to_numpy()]
ok = np.isfinite(qs).all(1) & np.isfinite(se["CAR"].to_numpy()) & (tin >= pd.Timestamp(S.ENTRY[0])) & (tin <= pd.Timestamp(S.ENTRY[1]))
qn = (sig[:, None] >= qs).sum(1) + 1
byq = pd.Series(se["CAR"].to_numpy()[ok]).groupby(qn[ok]).mean()
d = pd.DataFrame({"q": qn[ok], "car": se["CAR"].to_numpy()[ok], "ym": tin[ok].to_period("M")})
sp = (d[d.q == 5].groupby("ym")["car"].mean() - d[d.q == 1].groupby("ym")["car"].mean()).dropna()
v = S.verdict(r)
print(f"제외 셀 {int(bad.sum())} · 매수 {r['n_pick']} · 월 순초과 {r['ex']:+.2%} (t {r['t']:+.2f}) · 2004–08 {r['h1']:+.2%} · 2009– {r['h2']:+.2%} · "
      f"상폐 {r['ex_dl']:+.2%} · 총초과 {r['gross_ex']:+.2%} · {v}")
print("CAR 분위:", " · ".join(f"Q{k} {x:+.2%}" for k, x in byq.items()), f"· Q5−Q1 {sp.mean():+.2%} (t {M.nw_t(sp.to_numpy())[0]:+.1f})")
registry.log(S.STUDY, "EAR_mktfix_posthoc", {"note": "결과 뒤 점검: 시장EW 에서 등락률>+100% 셀 제외, 판정 아님"},
             {k: x for k, x in r.items() if k != "pick_by_year"} | {"verdict": v})
print("장부 N =", registry.n_trials(S.STUDY))
