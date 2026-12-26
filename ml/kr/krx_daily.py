"""KRX 날짜별 전 종목 원자료 받기 — KR-5(봉인 구간 2004–2014) 입력. **신호·수익률은 계산하지 않는다.**

왜 지금 받나: KRX Data Marketplace 가 2026-12-25 부터 회원제를 바꾼다(통계 화면은 로그인 없이, 상품 구매 이력이
없는 회원 정보는 일괄 파기). 로그인 없는 경로가 pykrx 로 되는지는 그때 가서야 알 수 있어서, 계정이 살아 있는 동안
원자료를 캐시에 받아 둔다. 원자료를 받는 것은 결과를 보는 것이 아니다 — KR-5 설계 고정 커밋 전에는 이 캐시로
신호·수익을 계산하지 않는다(DESIGN-KR5.md '자료 받기 전 설계 고정' 규칙을 이 사정으로 '계산 전 설계 고정'으로 좁힌다).

받는 것 (거래일마다, 그날 상장된 KOSPI·KOSDAQ·KONEX 전 종목 → 폐지 종목이 자연히 포함된다):
  ohlcv  pykrx get_market_ohlcv(date, market="ALL") 시가·고가·저가·종가·거래량·거래대금·등락률·시가총액
  (cap = get_market_cap 은 2002-01 ~ 2005-05 만 받았다. 시가총액·거래량이 ohlcv 와 같아 쓰지 않는다.
   2026-12-27 KRX 가 연속 요청으로 IP 를 막아(blockError_01) 요청 수를 줄였다 — 간격 QA_KR_SLEEP=2.5 권장.)

달력: KOSPI 지수(1001) 거래일 — pykrx get_index_ohlcv, <RUNS>/krx_daily/calendar.txt 에 고정. 달력의 날만 받는다.
🔴 pykrx 는 KRX 응답 오류를 삼키고 빈 표를 돌려준다(website/comm/util.py dataframe_empty_handler). 그래서 달력의 날에
   빈 표·거래량 합 0 인 표가 오면 휴장으로 보지 않고 **실패**로 센다(다음 실행에서 다시 받는다). `verify` 가 달력과 파일을 맞춘다.

저장: <RUNS>/krx_daily/<kind>/<YYYYMMDD>.parquet. 이미 받은 날은 건너뛰므로 끊겨도 같은 명령으로 이어 받는다.

실행 (ml/ 에서, 로그인 불필요 — 2026-12-27 확인):
  headline-sentiment/.venv/bin/python -m kr.krx_daily fetch 2002-01-01 2015-03-31
  headline-sentiment/.venv/bin/python -m kr.krx_daily verify 2002-01-01 2015-03-31
  headline-sentiment/.venv/bin/python -m kr.krx_daily status
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pandas as pd

from kr.loader import RUNS, _retry

ROOT = RUNS / "krx_daily"
KINDS = ("ohlcv",)            # ohlcv 에 시가총액이 있다(cap 과 같음 확인, 2004-03-15) — 2005-05 이후는 ohlcv 만 받는다(요청 절반)


def _fetch_one(kind: str, ymd: str) -> pd.DataFrame:
    from pykrx import stock
    f = stock.get_market_cap if kind == "cap" else stock.get_market_ohlcv
    return _retry(lambda: f(ymd, market="ALL"))


def calendar(start: str, end: str) -> list[str]:
    """KOSPI 지수 거래일 (YYYYMMDD). 한 번 받아 calendar.txt 에 고정한다."""
    path = ROOT / "calendar.txt"
    if path.exists():
        days = path.read_text().split()
    else:
        from pykrx import stock
        idx = _retry(lambda: stock.get_index_ohlcv("20020101", "20150331", "1001"))
        days = [d.strftime("%Y%m%d") for d in idx.index]
        if len(days) < 3000:
            raise RuntimeError(f"지수 달력이 짧다({len(days)}일) — KRX 응답 확인")
        ROOT.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(days) + "\n")
    s, e = pd.Timestamp(start).strftime("%Y%m%d"), pd.Timestamp(end).strftime("%Y%m%d")
    return [d for d in days if s <= d <= e]


def fetch(start: str, end: str) -> int:
    # 2026-12-25 부터 KRX 통계 화면이 로그인 없이 열린다 — 12/27 로그인 없이 2008-03-14 하루치(1,952종목) 확인.
    for k in KINDS:
        (ROOT / k).mkdir(parents=True, exist_ok=True)
    days = calendar(start, end)
    t0, n_new, n_err, streak = time.time(), 0, 0, 0
    for i, ymd in enumerate(days):
        for kind in KINDS:
            path = ROOT / kind / f"{ymd}.parquet"
            if path.exists():
                continue
            try:
                df = _fetch_one(kind, ymd)
                if df is None or len(df) == 0 or ("거래량" in df.columns and int(df["거래량"].astype("int64").sum()) == 0):
                    raise ValueError("빈 표 또는 거래량 0 — 달력상 거래일이라 실패로 센다")
            except Exception as e:                       # 하루 실패는 건너뛰고 다음 실행에서 다시 받는다
                n_err += 1
                streak += 1
                print(f"[krx_daily] {kind} {ymd} 실패: {type(e).__name__}: {str(e)[:120]}", flush=True)
                if streak >= 3 or n_err >= 20:
                    print("[krx_daily] 연속 3건(또는 누적 20건) 실패 — 멈춘다. KRX 차단(blockError)이면 몇 시간 뒤 다시.", flush=True)
                    return 1
                continue
            streak = 0
            df.index.name = "ticker"
            df.to_parquet(path)
            n_new += 1
        if i % 100 == 0:
            print(f"[krx_daily] {ymd} ({i + 1}/{len(days)}) 새 파일 {n_new} · 실패 {n_err} · {time.time() - t0:.0f}초", flush=True)
    print(f"[krx_daily] 끝: 새 파일 {n_new} · 실패 {n_err} · {time.time() - t0:.0f}초", flush=True)
    return 0 if n_err == 0 else 2


def verify(start: str, end: str) -> int:
    """달력의 날마다 cap·ohlcv 파일이 다 있고, 달력 밖 파일이 없는지. 빠진 날은 fetch 를 다시 돌리면 채워진다."""
    days = set(calendar(start, end))
    bad = 0
    for kind in KINDS:
        have = {p.stem for p in (ROOT / kind).glob("*.parquet")}
        s, e = min(days), max(days)
        have = {d for d in have if s <= d <= e}
        miss, extra = sorted(days - have), sorted(have - days)
        print(f"[{kind}] 달력 {len(days)}일 · 파일 {len(have)} · 빠짐 {len(miss)} {miss[:5]} · 달력 밖 {len(extra)} {extra[:5]}")
        bad += len(miss) + len(extra)
    return 0 if bad == 0 else 1


def status() -> int:
    """연도별 받은 날 수·종목 수 범위만 찍는다(수익·신호 없음)."""
    for kind in KINDS:
        files = sorted((ROOT / kind).glob("*.parquet"))
        by_year: dict[str, list[Path]] = {}
        for p in files:
            by_year.setdefault(p.stem[:4], []).append(p)
        print(f"[{kind}] 파일 {len(files)}개")
        for y, ps in sorted(by_year.items()):
            n = [len(pd.read_parquet(p, columns=[])) for p in (ps[0], ps[-1])]
            print(f"  {y}: {len(ps)}일  첫날 {ps[0].stem} {n[0]}종목 · 끝날 {ps[-1].stem} {n[1]}종목")
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["fetch"] and len(a) == 3:
        sys.exit(fetch(a[1], a[2]))
    if a[:1] == ["verify"] and len(a) == 3:
        sys.exit(verify(a[1], a[2]))
    if a[:1] == ["status"]:
        sys.exit(status())
    print(__doc__)
    sys.exit(64)
