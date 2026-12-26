"""KRX 날짜별 전 종목 원자료 받기 — KR-5(봉인 구간 2004–2014) 입력. **신호·수익률은 계산하지 않는다.**

왜 지금 받나: KRX Data Marketplace 가 2026-12-25 부터 회원제를 바꾼다(통계 화면은 로그인 없이, 상품 구매 이력이
없는 회원 정보는 일괄 파기). 로그인 없는 경로가 pykrx 로 되는지는 그때 가서야 알 수 있어서, 계정이 살아 있는 동안
원자료를 캐시에 받아 둔다. 원자료를 받는 것은 결과를 보는 것이 아니다 — KR-5 설계 고정 커밋 전에는 이 캐시로
신호·수익을 계산하지 않는다(DESIGN-KR5.md '자료 받기 전 설계 고정' 규칙을 이 사정으로 '계산 전 설계 고정'으로 좁힌다).

받는 것 (거래일마다, 그날 상장된 KOSPI·KOSDAQ·KONEX 전 종목 → 폐지 종목이 자연히 포함된다):
  cap    pykrx get_market_cap(date, market="ALL")   종가·시가총액·거래량·거래대금·상장주식수 (비수정)
  ohlcv  pykrx get_market_ohlcv(date, market="ALL") 시가·고가·저가·종가·거래량·거래대금·등락률

저장: <RUNS>/krx_daily/<kind>/<YYYYMMDD>.parquet. 휴장일(빈 표)은 <RUNS>/krx_daily/holidays.txt 에 적는다.
이미 받은 날은 건너뛰므로 끊겨도 같은 명령으로 이어 받는다.

실행 (ml/ 에서, 로그인 불필요 — 2026-12-27 확인):
  headline-sentiment/.venv/bin/python -m kr.krx_daily fetch 2002-01-01 2015-03-31
  headline-sentiment/.venv/bin/python -m kr.krx_daily status
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pandas as pd

from kr.loader import RUNS, _retry

ROOT = RUNS / "krx_daily"
KINDS = ("cap", "ohlcv")
HOLI = ROOT / "holidays.txt"


def _fetch_one(kind: str, ymd: str) -> pd.DataFrame:
    from pykrx import stock
    f = stock.get_market_cap if kind == "cap" else stock.get_market_ohlcv
    return _retry(lambda: f(ymd, market="ALL"))


def _holidays() -> set[str]:
    return set(HOLI.read_text().split()) if HOLI.exists() else set()


def fetch(start: str, end: str) -> int:
    # 2026-12-25 부터 KRX 통계 화면이 로그인 없이 열린다 — 12/27 로그인 없이 2008-03-14 하루치(1,952종목) 확인.
    for k in KINDS:
        (ROOT / k).mkdir(parents=True, exist_ok=True)
    holi = _holidays()
    days = [d.strftime("%Y%m%d") for d in pd.bdate_range(start, end)]
    t0, n_new, n_err = time.time(), 0, 0
    for i, ymd in enumerate(days):
        if ymd in holi:
            continue
        for kind in KINDS:
            path = ROOT / kind / f"{ymd}.parquet"
            if path.exists():
                continue
            try:
                df = _fetch_one(kind, ymd)
            except Exception as e:                       # 하루 실패는 건너뛰고 다음 실행에서 다시 받는다
                n_err += 1
                print(f"[krx_daily] {kind} {ymd} 실패: {type(e).__name__}: {str(e)[:120]}", flush=True)
                if n_err >= 20:
                    print("[krx_daily] 실패 20건 — 멈춘다(로그인 만료·차단 의심)", flush=True)
                    return 1
                continue
            # 휴장일: 로그인 없는 경로는 빈 표가 아니라 종가·거래량이 모두 0 인 표를 준다(2008-01-01 확인).
            if df is not None and len(df) and "거래량" in df.columns and int(df["거래량"].sum()) == 0:
                df = df.iloc[0:0]
            if df is None or len(df) == 0:
                if kind == "cap":                        # 휴장일 — 두 표 모두 빈다
                    with HOLI.open("a") as fh:
                        fh.write(ymd + "\n")
                    holi.add(ymd)
                    break
                continue
            df.index.name = "ticker"
            df.to_parquet(path)
            n_new += 1
        if i % 100 == 0:
            print(f"[krx_daily] {ymd} ({i + 1}/{len(days)}) 새 파일 {n_new} · 실패 {n_err} · {time.time() - t0:.0f}초", flush=True)
    print(f"[krx_daily] 끝: 새 파일 {n_new} · 실패 {n_err} · {time.time() - t0:.0f}초", flush=True)
    return 0 if n_err == 0 else 2


def status() -> int:
    """연도별 받은 날 수·종목 수 범위만 찍는다(수익·신호 없음)."""
    holi = _holidays()
    for kind in KINDS:
        files = sorted((ROOT / kind).glob("*.parquet"))
        by_year: dict[str, list[Path]] = {}
        for p in files:
            by_year.setdefault(p.stem[:4], []).append(p)
        print(f"[{kind}] 파일 {len(files)}개, 휴장 표시 {len(holi)}일")
        for y, ps in sorted(by_year.items()):
            n = [len(pd.read_parquet(p, columns=[])) for p in (ps[0], ps[-1])]
            print(f"  {y}: {len(ps)}일  첫날 {ps[0].stem} {n[0]}종목 · 끝날 {ps[-1].stem} {n[1]}종목")
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["fetch"] and len(a) == 3:
        sys.exit(fetch(a[1], a[2]))
    if a[:1] == ["status"]:
        sys.exit(status())
    print(__doc__)
    sys.exit(64)
