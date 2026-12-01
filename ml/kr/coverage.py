"""커버리지 보고서: python -m kr.coverage [--start 2023-01-01] [--end 2024-12-31]  (ml/ 에서 실행)

연도별: 상장 종목 수, 가격이 있는 종목 수, 상장폐지 종목 중 가격이 있는 수, 결측 비율.
결측 비율 = 기대 세션(코스피 지수가 있는 날 중 그 종목이 상장돼 있던 날)에서 거래일 행이 없는 몫.
정지일(volume 0)도 결측으로 센다 — `halt` 열에 따로 보인다. 표본이 부분 기간이면 첫·끝 연도는 그 기간만 본다.
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd

from . import loader as L


def sample_events(ev: pd.DataFrame, start, end) -> pd.DataFrame:
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    m = (ev["delist_date"].isna() | (ev["delist_date"] >= s)) & (ev["list_date"].isna() | (ev["list_date"] <= e))
    return ev[m & ~ev["is_spac"]].reset_index(drop=True)


def coverage(ev: pd.DataFrame, prices: dict, sessions: pd.DatetimeIndex, start, end) -> pd.DataFrame:
    rows = []
    S0, S1 = pd.Timestamp(start), pd.Timestamp(end)
    for y in range(S0.year, S1.year + 1):
        a, b = max(pd.Timestamp(f"{y}-01-01"), S0), min(pd.Timestamp(f"{y}-12-31"), S1)
        sess = sessions[(sessions >= a) & (sessions <= b)]
        listed = ev[(ev["list_date"].isna() | (ev["list_date"] <= b)) & (ev["delist_date"].isna() | (ev["delist_date"] > a))]
        have = exp = got = halt = 0
        dl_n = dl_cov = 0
        for r in listed.itertuples():
            lo = a if pd.isna(r.list_date) else max(a, r.list_date)
            hi = b if pd.isna(r.delist_date) else min(b, r.delist_date - pd.Timedelta(days=1))
            ss = sess[(sess >= lo) & (sess <= hi)]
            p = prices.get(r.code)
            n_tr = n_halt = 0
            if p is not None and len(p):
                q = p.loc[(p.index >= lo) & (p.index <= hi)]
                n_tr = int(q["traded"].sum())
                n_halt = int((~q["traded"]).sum())
            if n_tr:
                have += 1
            exp += len(ss)
            got += min(n_tr, len(ss))
            halt += n_halt
            if pd.notna(r.delist_date) and a <= r.delist_date <= b:
                dl_n += 1
                dl_cov += int(n_tr > 0)
        rows.append({"year": y, "listed": len(listed), "kospi": int((listed["market"] == "KOSPI").sum()),
                     "kosdaq": int((listed["market"] == "KOSDAQ").sum()), "with_price": have,
                     "delisted_in_year": dl_n, "delisted_with_price": dl_cov,
                     "missing_share": 1 - got / exp if exp else np.nan, "halt_share": halt / exp if exp else np.nan})
    return pd.DataFrame(rows)


def to_markdown(cov: pd.DataFrame, meta: dict) -> str:
    t = cov.copy()
    t["missing_share"] = (t["missing_share"] * 100).round(2).astype(str) + "%"
    t["halt_share"] = (t["halt_share"] * 100).round(2).astype(str) + "%"
    head = "| " + " | ".join(t.columns) + " |\n|" + "---|" * len(t.columns) + "\n"
    body = "".join("| " + " | ".join(str(v) for v in r) + " |\n" for r in t.itertuples(index=False))
    notes = "\n".join(f"- {k}: {v}" for k, v in meta.items())
    return (f"# 한국 데이터 층 커버리지 (자동 생성)\n\n{notes}\n\n{head}{body}\n"
            "열: listed = 그 해 하루라도 상장(스팩 제외 보통주), with_price = 거래일 행이 1개 이상, "
            "delisted_with_price = 그 해 상장폐지된 종목 중 가격이 있는 수, missing_share = 기대 세션 중 거래일 행 없음, "
            "halt_share = volume 0 행(정지) / 기대 세션.\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=L.SAMPLE_START)
    ap.add_argument("--end", default=L.SAMPLE_END)
    ap.add_argument("--out", default=str(L.HERE / "COVERAGE.md"))
    a = ap.parse_args()
    t0 = time.time()
    ev = L.listing_events()
    ev = sample_events(ev, a.start, a.end)
    print(f"표본 종목 {len(ev)} (현재 상장 {int(ev['delist_date'].isna().sum())}, 폐지 {int(ev['delist_date'].notna().sum())})")
    prices = L.load_universe_prices(ev["code"], a.start, a.end)
    firsts = {c: (p.index.min() if p is not None and len(p) else pd.NaT) for c, p in prices.items()}
    ev = L.fill_list_dates(ev, firsts, a.start)
    # 현재 상장인데 표본 기간 가격이 0행 = 대부분 표본 끝 뒤 신규상장(상장일 모름). 상장 시점을 모르니 제외하고 센다.
    nodata = ev["list_date"].isna() & ev["delist_date"].isna() & ev["code"].map(lambda c: not len(prices.get(c) if prices.get(c) is not None else []))
    ev = ev[~nodata].reset_index(drop=True)
    sessions = L.load_index("KOSPI", a.start, a.end).index
    cov = coverage(ev, prices, sessions, a.start, a.end)
    fail = sum(1 for p in prices.values() if p is None)
    meta = {"표본 기간": f"{a.start} ~ {a.end} (사전 선언한 표본)", "표본 종목(제외 후)": len(ev),
            "가격 요청 실패": fail, "가격 0행 현재상장(표본 끝 뒤 신규상장으로 보고 제외)": int(nodata.sum()),
            "생성": time.strftime("%Y-%m-%d"), "소요": f"{time.time() - t0:.0f}초",
            "시총": "근사(수정종가 × 기준 주식수) — KRX 로그인 없이는 정확한 일별 시총 없음"}
    md = to_markdown(cov, meta)
    Path(a.out).write_text(md)
    print(md)


if __name__ == "__main__":
    main()
