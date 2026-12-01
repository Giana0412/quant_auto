#!/usr/bin/env python3
"""페이퍼 트래킹 — 파이프라인이 **자기가 한 말을 기록하고 스스로 채점**한다.

── 왜 만들었나 ───────────────────────────────────────────────────────────
2026-09-21, 트레이딩 커뮤니티 대화록(26,180건)을 훑다가 이 질문을 봤다:

    "백테스트 차트가 나와서 실전에서 적용해보면 유의미하게 비슷한 성과를 낸 경우가
     있으신가요? 저도 **백테스트 상으로는 너무 퍼포먼스가 좋을 때가 많은데,
     실매매는 항상 대부분 안 나오더라고요.**"

    "가치투자 느낌의 보조 레포트는 되어도 그 자체로 매수매도 판별은 위험하지 않을까요?
     **바이어스 없게 백테스트도 안 될 것 같은데.**"

우리 파이프라인이 정확히 이 구멍을 갖고 있었다. 매일 6종목을 추천하면서
**추천했다는 사실을 아무 데도 남기지 않았다.** 남는 건
  · `_buildup/regime-log.jsonl` — 레짐·브레드스·1등 섹터만
  · `_trades/trade-log.jsonl`  — 사람이 실제로 산 것만 (지금 비어 있다)
즉 **"오늘 뭘 추천했나"가 사라져서 나중에 채점할 수가 없다.**

그래서 브리핑이 내는 표본내(in-sample) 정보비율에 매일 "이건 부풀려진 값"이라고
경고만 붙이고, **정작 편향 없는 숫자는 하나도 못 내고 있었다.**

── 이게 왜 지금 중요한가 ─────────────────────────────────────────────────
교수 B(2026-09-18): "7주 뒤에 성적이 나왔을 때 이 시스템이 실제로 도움이
됐는지 어떻게 판단해야 할까요? **대회 전에 미리 정해둬야 할 판단 기준**이 있을까요?"

대회 시작이 10월 중순이다. **오늘부터 기록하면 시작 시점에 3주치 진짜
아웃오브샘플 기록**이 쌓인다. 백테스트로는 절대 못 얻는 숫자다 —
개별종목 스크리닝은 생존편향 때문에 원리상 백테스트가 불가능하기 때문이다
(§market_metrics screen_universe 주석).

── 어떻게 ────────────────────────────────────────────────────────────────
record: 오늘 모델 북을 **비중까지 그대로** 스냅샷한다. 2026-11-29 부터 모델 북은 스크리닝 필터를
        통과한 전 종목 동일가중(kind=equal_weight)이다 — 그 전 기록은 kind=defensive(순위 상위 6종목).
score : 과거 스냅샷을 오늘 가격으로 다시 재서 **벤치마크 대비** 성과를 낸다.

🔴 **북을 만든 날의 가격으로 진입했다고 가정한다.** 실제 체결이 아니므로
슬리피지·체결 지연이 없다 — 즉 이 숫자도 낙관 쪽으로 치우쳐 있다. 다만
**종목 선택이 사후에 바뀌지 않는다**는 점에서 표본내 지표와는 질이 다르다.
사람이 실제로 산 것은 log_trade.py 가 따로 추적한다(그쪽이 최종 심판이다).

사용:
  .automation/.venv/bin/python .automation/paper_track.py record   # 오늘 북 저장
  .automation/.venv/bin/python .automation/paper_track.py score    # 누적 성적
  .automation/.venv/bin/python .automation/paper_track.py score --detail
  .automation/.venv/bin/python .automation/paper_track.py tearsheet [--kind defensive|equal_weight]
      → quantstats HTML 리포트(.automation/reports/, gitignore). 아래 build_returns 주석 참고.
"""
import json
import sys
import warnings
from datetime import date, datetime
from pathlib import Path

warnings.filterwarnings("ignore")

import pandas as pd
import yfinance as yf

from market_metrics import (
    BENCH, EXTRA, SECTOR_RULES, STOP_FROM_ENTRY,
    STOP_FROM_PEAK, TAKE_PROFIT, equal_weight_book, fetch, screen, screen_universe,
)

LOG = Path("personal/10-market/_paper/book-log.jsonl")

# 🔴 market_metrics 의 BENCH 는 **표시용 한글 라벨("벤치마크")** 이지 티커가 아니다.
# fetch() 가 EXTRA 로 ACWI→"벤치마크" 매핑을 하고 그 뒤로는 라벨로만 다룬다.
# 그걸 모르고 yf.download 에 BENCH 를 넘겼다가 존재하지 않는 종목을 받아
# bench_now 가 None 이 되고 TypeError 로 죽었다. 여기서 라벨→티커를 되짚는다.
BENCH_TICKER = next((t for t, name in EXTRA.items() if name == BENCH), "ACWI")


def _read():
    if not LOG.exists():
        return []
    out = []
    for line in LOG.read_text().splitlines():
        try:
            r = json.loads(line)
        except Exception:
            continue
        if isinstance(r, dict) and "date" in r and "book" in r:
            out.append(r)
    return out


def _write(rows):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    tmp = LOG.with_suffix(LOG.suffix + ".tmp")
    with tmp.open("w") as f:
        for r in sorted(rows, key=lambda r: (r["date"], r.get("kind", ""))):
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    tmp.replace(LOG)


def cmd_record():
    """오늘 북을 스냅샷. 같은 날 같은 종류는 덮어쓴다(하루 여러 번 돌아도 한 줄)."""
    df, _ = fetch()
    if BENCH not in df.columns:
        print("벤치마크를 못 받았다", file=sys.stderr)
        return 1
    b = df[BENCH].dropna()
    src = screen_universe()
    up, down, allr, px, dropped = screen(b, src)
    if not allr:
        print("스크리닝 결과가 없다", file=sys.stderr)
        return 1

    # 🔴 2026-11-29: 순위 상위 6종목(build_book)이 아니라 필터 통과 전 종목 동일가중을 기록한다
    # (§market_metrics.screen 주석 · ml/pead/swap.py — 어떤 순위 신호도 동일가중을 못 넘었다).
    # kind 를 바꿔 예전 'defensive' 기록과 섞이지 않게 한다.
    weights = equal_weight_book(allr, px)
    if not weights:
        print("북을 못 만들었다", file=sys.stderr)
        return 1

    # 진입가 = 오늘 종가. 실제 체결이 아니라 **가정**이라는 걸 필드 이름에 남긴다.
    entry = {s: float(px[s].dropna().iloc[-1]) for s in weights if s in px.columns}

    # 🔴 스냅샷의 날짜는 **어느 종가를 보고 정했나**이지 며칠에 돌렸나가 아니다.
    # 체인은 06:00 KST 에 도는데 그건 미 동부 전날 17:00 이라, 토·일·월 세 번이
    # 전부 **금요일 종가**를 받는다. date.today() 로 찍으면 같은 베팅이 세 줄로
    # 남아 채점에서 세 번 세어진다 — 실제로 9/26 과 9/28 이 소수점까지 같은 값을
    # 내고 있었다(둘 다 9/25 종가). 표본이 3배로 부풀어 승률이 왜곡된다.
    # 거래일로 찍으면 셋이 한 줄로 합쳐진다(아래 dedupe 가 덮어쓴다).
    price_date = b.index[-1].date().isoformat()
    rec = dict(
        date=price_date,
        run_date=date.today().isoformat(),   # 언제 돌았는지는 따로 남긴다
        kind="equal_weight",
        book={s: round(w, 6) for s, w in weights.items()},   # 동일가중 1/198 을 4자리로 자르면 합이 101% 가 된다
        assumed_entry=entry,
        bench_price=float(b.iloc[-1]),
        note="종가 진입 가정 · 실제 체결 아님",
    )
    rows = [r for r in _read() if not (r["date"] == rec["date"] and r.get("kind") == rec["kind"])]
    rows.append(rec)
    _write(rows)
    if rec["date"] != rec["run_date"]:
        print(f"[페이퍼 트래킹] 실행 {rec['run_date']} · 기준 종가 {rec['date']} "
              f"(휴장이라 마지막 거래일로 기록)")
    print(f"[페이퍼 트래킹] {rec['date']} 동일가중 기준선 북 {len(weights)}종목 기록 (각 {1 / len(weights):.2%})")
    print(f"  벤치({BENCH}) {rec['bench_price']:.2f}")
    print(f"\n  → 내일부터 `score` 로 이 북이 벤치를 이겼는지 볼 수 있다.")
    return 0


def _dedupe(rows):
    """같은 종가를 두 번 이상 기록한 스냅샷을 하나로 합친다. (남은 것, 합친 수)

    🔴 날짜가 달라도 **내용이 같으면 같은 베팅이다.** 휴장일에 돌면 직전 거래일
    종가를 그대로 받으므로 토·일·월이 전부 금요일 북이 된다. 그걸 세 건으로 세면
    표본이 3배로 부풀고 승률·평균이 통째로 왜곡된다.

    cmd_record 는 이제 거래일로 찍어 애초에 중복을 안 만들지만, **이미 달력
    날짜로 쌓인 과거 기록**이 있어서 채점 쪽에도 그물을 둔다. 지문은
    (종류, 벤치 종가, 종목별 진입가) — float64 가 소수점까지 같을 확률은 없다.

    로그 원본은 건드리지 않는다. 기록은 기록대로 두고 **셈만 바로잡는다.**
    """
    seen, out, merged = {}, [], 0
    for r in sorted(rows, key=lambda r: r["date"]):
        fp = (r.get("kind", ""), r.get("bench_price"),
              tuple(sorted(r.get("assumed_entry", {}).items())))
        if fp in seen:
            merged += 1
            seen[fp].setdefault("_merged_dates", []).append(r["date"])
            continue
        seen[fp] = r
        out.append(r)
    return out, merged



# ── 손절·익절을 반영한 채점 ──────────────────────────────────────────────
# 🔴 위의 채점은 **사서 오늘까지 안 팔았다**고 가정한다. 그런데 실제 전략엔
# 청산 규칙이 있다(§market_metrics STOP_FROM_*·TAKE_PROFIT·SECTOR_RULES).
# 둘을 안 나누면 "스크리너가 종목을 못 고른 건가, 손절이 안 돈 건가"를 구분할 수
# 없다. 2026-10-23 기준 누적 -7.51%p 가 나왔는데, 9/30 북이 -18.55% 인 건
# **손절 없이 23일을 들고 있었기 때문**이다. 규칙대로였으면 -7% 에서 잘렸다.
#
# 한계를 분명히 적어 둔다:
# · **종가로만 판정한다.** 장중에 선을 깨고 회복한 날은 안 잡힌다 — 실제보다
#   덜 잘리므로 이 숫자도 낙관 쪽이다.
# · **청산 후 현금은 0% 로 둔다.** 실제로는 다음 후보로 재투입하겠지만, 그걸
#   가정하면 스크리너를 두 번 평가하는 셈이라 여기선 묶어 둔다.
# · 섹터는 **오늘 기준** 유니버스에서 가져온다. 스냅샷에 섹터를 안 남겼다.

_SECTOR_CACHE = {}


def _sector_of(sym):
    if not _SECTOR_CACHE:
        try:
            _SECTOR_CACHE.update(
                {k: v.get("sector") for k, v in screen_universe().items()})
        except Exception:
            _SECTOR_CACHE["_"] = None     # 실패해도 매번 다시 시도하지 않는다
    return _SECTOR_CACHE.get(sym)


def simulate_exit(ser, entry, start):
    """진입 후 청산 규칙을 날짜순으로 적용. (수익률%, 청산일, 사유)."""
    rule = SECTOR_RULES.get(_sector_of(ser.name) or "", {})
    stop_e = rule.get("stop", STOP_FROM_ENTRY)
    take = rule.get("take", TAKE_PROFIT)

    fwd = ser[ser.index.date > start]     # 산 날 종가로 샀으니 다음 날부터 본다
    peak = entry
    for ts, px_ in fwd.items():
        px_ = float(px_)
        peak = max(peak, px_)
        r_entry = (px_ / entry - 1) * 100
        r_peak = (px_ / peak - 1) * 100
        if r_entry >= take:
            return r_entry, ts.date(), "익절"
        if r_entry <= stop_e:
            return r_entry, ts.date(), "손절"
        if r_peak <= STOP_FROM_PEAK:
            return r_entry, ts.date(), "트레일링"
    if len(fwd):
        return (float(fwd.iloc[-1]) / entry - 1) * 100, None, "보유중"
    return 0.0, None, "보유중"


def cmd_score(detail=False):
    rows = _read()
    if not rows:
        print("[페이퍼 트래킹] 기록이 없다 — `record` 를 먼저 돌린다")
        return 0
    raw_n = len(rows)
    rows, merged = _dedupe(rows)

    syms = sorted({s for r in rows for s in r["book"]})
    px = yf.download(syms + [BENCH_TICKER], period="6mo", interval="1d",
                     progress=False, auto_adjust=True)["Close"]
    if BENCH_TICKER not in px.columns:
        print(f"벤치마크({BENCH_TICKER})를 못 받았다", file=sys.stderr)
        return 1

    def last(sym):
        s = px[sym].dropna() if sym in px.columns else pd.Series(dtype=float)
        return float(s.iloc[-1]) if len(s) else None

    bench_now = last(BENCH_TICKER)
    if bench_now is None:
        # 위 체크를 통과해도 전 구간이 NaN 이면 여기로 온다 — 죽지 말고 알린다
        print(f"벤치마크({BENCH_TICKER}) 가격이 비어 있다", file=sys.stderr)
        return 1
    print(f"[페이퍼 트래킹] 스냅샷 {len(rows)}건 · 오늘 기준 재평가")
    if merged:
        # 🔴 조용히 버리지 않는다 — 표본 수가 줄어든 이유는 결과의 일부다.
        print(f"  ⚠️ 기록 {raw_n}건 중 {merged}건은 **같은 종가를 다시 기록한 것**이라 합쳤다.")
        print(f"     (휴장일에 돌면 직전 거래일 종가를 그대로 받는다 — 같은 베팅이다)")
    print(f"  🔴 종가 진입 가정이라 슬리피지가 빠져 있다 — 낙관 쪽으로 치우친 값이다.")
    print(f"  다만 **종목 선택이 사후에 바뀌지 않아** 표본내 지표와는 질이 다르다.\n")
    print(f"  {'기록일':<12}{'보유일':>5}{'보유만':>9}{'손절적용':>10}"
          f"{'벤치':>8}{'초과(손절)':>11}   청산")

    # 🔴 보유일을 달력으로 세면 안 된다. 기준 종가 날짜가 마지막 종가 날짜와 같으면
    # 시장 시간이 하나도 안 지났다 — 수익 0 이 "이기지 못한 1건"으로 승률을 깎는다.
    last_px_date = px.index[-1].date()

    results = []
    for r in sorted(rows, key=lambda r: r["date"]):
        snap = date.fromisoformat(r["date"])
        if snap >= last_px_date:
            continue                      # 아직 장이 한 번도 안 지났다
        held = (date.today() - snap).days
        tot_w = sum(r["book"].values())
        if tot_w <= 0:
            continue
        hold = stop = 0.0
        exits = []
        missing = []
        for sym, w in r["book"].items():
            e = r.get("assumed_entry", {}).get(sym)
            n = last(sym)
            if not e or not n:
                missing.append(sym)
                continue
            hold += w * (n / e - 1)
            ser = px[sym].dropna() if sym in px.columns else None
            if ser is None or not len(ser):
                stop += w * (n / e - 1)
                continue
            ser.name = sym
            ret, when, why = simulate_exit(ser, e, snap)
            stop += w * ret / 100
            if why != "보유중":
                exits.append(f"{sym}{'↑' if why == '익절' else '↓'}")
        hold_pct, stop_pct = hold * 100, stop * 100
        bench_ret = ((bench_now / r["bench_price"] - 1) * 100
                     if r.get("bench_price") else float("nan"))
        results.append(dict(date=r["date"], kind=r.get("kind", "?"), held=held, port=hold_pct,
                            stop=stop_pct, bench=bench_ret,
                            excess=hold_pct - bench_ret,
                            excess_stop=stop_pct - bench_ret))
        print(f"  {r['date']:<12}{held:>4}일{hold_pct:>+8.2f}%{stop_pct:>+9.2f}%"
              f"{bench_ret:>+7.2f}%{stop_pct - bench_ret:>+10.2f}%p   "
              f"{' '.join(exits[:5]) if exits else '—'}"
              f"{'  [동일가중]' if r.get('kind') == 'equal_weight' else ''}")
        if missing:
            print(f"               ⚠️ 가격 없음: {' '.join(missing)}")

    if not results:
        print("  아직 하루도 지나지 않았다 — 내일 다시 본다")
        return 0

    # 🔴 종류(kind)별로 따로 센다 — 2026-11-29 전 'defensive'(순위 6종목)와 그 뒤 'equal_weight'(동일가중)는
    #    다른 전략이라 한 평균으로 섞으면 어느 쪽 성적인지 알 수 없다.
    allres = pd.DataFrame(results)
    for kind, d in allres.groupby("kind", sort=False):
        d = d.reset_index(drop=True)
        print(f"\n  ═══ {'동일가중 기준선' if kind == 'equal_weight' else '순위 6종목 (2026-11-29 전)' if kind == 'defensive' else kind} ═══")
        w_hold = int((d.excess > 0).sum())
        w_stop = int((d.excess_stop > 0).sum())
        print(f"\n  ── 누적 ({len(d)}건) ──")
        print(f"  {'':16}{'보유만':>12}{'손절적용':>12}")
        print(f"  {'벤치를 이긴 수':16}{f'{w_hold}건 {w_hold/len(d)*100:.0f}%':>12}"
              f"{f'{w_stop}건 {w_stop/len(d)*100:.0f}%':>12}")
        print(f"  {'평균 초과수익':16}{f'{d.excess.mean():+.2f}%p':>12}"
              f"{f'{d.excess_stop.mean():+.2f}%p':>12}")
        print(f"  {'중앙값':16}{f'{d.excess.median():+.2f}%p':>12}"
              f"{f'{d.excess_stop.median():+.2f}%p':>12}")
        print(f"  {'최악':16}{f'{d.excess.min():+.2f}%p':>12}"
              f"{f'{d.excess_stop.min():+.2f}%p':>12}")
        gap = d.excess_stop.mean() - d.excess.mean()
        print(f"\n  → 손절 규칙이 평균 {gap:+.2f}%p 를 바꿨다.")
        print("    🔴 '보유만' 은 전략이 아니다 — 실제 전략엔 청산 규칙이 있다.")
        print("    판단은 **손절적용** 쪽으로 해야 한다. 다만 종가 판정이라 이것도 낙관 쪽이고,")
        print("    청산 후 현금을 0% 로 묶어 둬서 재투입 이익은 빠져 있다.")
        if len(d) < 10:
            print(f"\n  ⚠️ 표본 {len(d)}건이다. **아무 결론도 내리면 안 된다.**")
            print("     매일 한 건씩 쌓인다 — 6종목 북은 1년도 신호 판별에 모자랐다(ml/pead/swap.py).")
    return 0


# ── quantstats 티어시트 ───────────────────────────────────────────────────
TEARSHEET = Path(".automation/reports/paper-tearsheet.html")


def build_returns(rows, px, bench_col):
    """스냅샷 기록을 **이어 붙인 일간 수익률**(북, 벤치)로 바꾼다.

    score 는 스냅샷마다 "그날 사서 오늘까지"를 따로 재서 평균한다(스냅샷끼리 겹친다). quantstats 는
    하나의 일간 수익률 계열이 필요해서 다르게 읽는다: **그날그날 기록된 최신 북을 들고 있었다면**.
    스냅샷 i 의 북은 종가 d_i 에 사서 d_{i+1} 종가까지 들고(다음 스냅샷에서 갈아탄다), 마지막 북은 오늘까지.
    비중 합이 1 미만인 부분은 현금 0% 다.

    🔴 score 와 다른 점 — **손절·익절 규칙을 적용하지 않는다**(규칙 반영은 score 의 '손절적용' 열).
    그리고 같은 낙관 가정(종가 진입·슬리피지 0)을 갖는다. 가격이 없는 종목은 그 날 0% 로 둔다(현금).
    반환: (북 수익률 Series, 벤치 수익률 Series, 가격 없는 (종목, 스냅샷일) 목록)
    """
    ret = px.pct_change(fill_method=None)
    snaps, missing = sorted(rows, key=lambda r: r["date"]), []
    out = []
    for i, r in enumerate(snaps):
        d0 = pd.Timestamp(r["date"])
        d1 = pd.Timestamp(snaps[i + 1]["date"]) if i + 1 < len(snaps) else ret.index[-1]
        seg = ret[(ret.index > d0) & (ret.index <= d1)]
        w = {s: x for s, x in r["book"].items() if s in ret.columns}
        missing += [(s, r["date"]) for s in r["book"] if s not in ret.columns]
        out.append((seg[list(w)].fillna(0.0) * pd.Series(w)).sum(axis=1) if w else seg.iloc[:, 0] * 0.0)
    book = pd.concat(out) if out else pd.Series(dtype=float)
    book = book[~book.index.duplicated(keep="last")].sort_index()
    bench = ret[bench_col].reindex(book.index).fillna(0.0)
    return book, bench, missing


def cmd_tearsheet(argv):
    """페이퍼 기록 전체를 quantstats HTML 티어시트로. 인자: --kind K (기본: 전부 시간순으로 이음)."""
    import quantstats as qs      # 무거워서 이 명령에서만 가져온다 (체인이 import 하는 경로에 안 올린다)
    kind = argv[argv.index("--kind") + 1] if "--kind" in argv else None
    rows, merged = _dedupe([r for r in _read() if kind in (None, r.get("kind"))])
    if len(rows) < 2:
        print("[티어시트] 스냅샷이 2건 미만이다", file=sys.stderr)
        return 1
    syms = sorted({s for r in rows for s in r["book"]})
    start = (pd.Timestamp(min(r["date"] for r in rows)) - pd.Timedelta(days=7)).date().isoformat()
    px = yf.download(syms + [BENCH_TICKER], start=start, interval="1d",
                     progress=False, auto_adjust=True)["Close"]
    if BENCH_TICKER not in px.columns:
        print(f"벤치마크({BENCH_TICKER})를 못 받았다", file=sys.stderr)
        return 1
    book, bench, missing = build_returns(rows, px, BENCH_TICKER)
    book.index, bench.index = book.index.tz_localize(None), bench.index.tz_localize(None)
    book.name, bench.name = "북", BENCH_TICKER
    TEARSHEET.parent.mkdir(parents=True, exist_ok=True)
    qs.reports.html(book, benchmark=bench, output=str(TEARSHEET), periods_per_year=252,
                    title=f"페이퍼 트래킹 — 북 vs {BENCH_TICKER} ({book.index[0].date()}~{book.index[-1].date()})")
    print(f"[티어시트] {TEARSHEET} · 거래일 {len(book)} · 스냅샷 {len(rows)}건"
          f"{f' (중복 {merged}건 합침)' if merged else ''}")
    print(f"  누적 북 {qs.stats.comp(book):+.2%} · 벤치 {qs.stats.comp(bench):+.2%} · "
          f"샤프 {qs.stats.sharpe(book):.2f} · 최대낙폭 {qs.stats.max_drawdown(book):.2%}")
    if missing:
        print(f"  ⚠️ 가격 없는 종목 {len(missing)}건 → 그 날 현금(0%) 처리: "
              f"{', '.join(sorted({s for s, _ in missing})[:8])}")
    if len(book) < 60:
        print(f"  ⚠️ 거래일 {len(book)}일 — 연환산 지표(샤프·변동성)는 표본이 짧아 아무것도 말해주지 못한다.")
    return 0


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("record", "score", "tearsheet"):
        print(__doc__.split("사용:")[-1].strip())
        return 1
    if sys.argv[1] == "record":
        return cmd_record()
    if sys.argv[1] == "tearsheet":
        return cmd_tearsheet(sys.argv[2:])
    return cmd_score("--detail" in sys.argv)


if __name__ == "__main__":
    sys.exit(main())
