#!/usr/bin/env python3
"""공시 이벤트 달력 — 10-K/10-Q 의 '예정 이벤트'가 실적 밖 큰 변동을 설명하는가 (0단계 정규식 · 1단계 LLM 파일럿).

── 왜 ──────────────────────────────────────────────────────────────────────
KAN-24 에서 HAR 위 이득의 61–72% 가 실적 달력이었다. 같은 논리로, 공시에 적힌 다른 예정 이벤트(FDA 결정일, 인수 종결,
재판, 분사 배분일 …)를 달력으로 만들면 실적 밖 변동을 더 설명할까. 에이전트 알파 실험의 교훈("LLM 은 정보를 구조화하고,
계산은 엔진이") 대로 LLM 은 날짜만 뽑는다.

── 잣대 (0·1단계 공통, 실행 전 고정) ─────────────────────────────────────────
z = |베타조정 초과수익| / 직전 66세션 초과수익 표준편차(shift 1). 실적 창(반응일 −1…+1)과 비편입 일은 뺀다.
'적중' = 이벤트 창(시작 −1 … 끝 +1 세션) 안에 z > 4 인 날이 있다. 기대 = 1 − (1 − p)^(창 안 유효 세션 수),
p = 그 종목·그 해의 비실적 4σ 일 비율. 배율 = 적중률 / 기대. 분산 배율 = 창 안 평균 z² / 그 종목·해의 평균 z².
부채 만기·주주총회는 위약 대조(배율 ≈ 1 이어야 한다).

── 🔴 미래 정보 ─────────────────────────────────────────────────────────────
· 이벤트는 공시 접수일(accept_utc) 뒤 날짜만. 1단계 문장 중복 제거도 접수 순서대로(먼저 나온 공시가 가진다).
· LLM 은 결과를 알 수 있다(학습 시점이 표본 뒤). 그래서 ① 원문 인용(quote)이 그 공시 문장에 그대로 있어야 하고
  ② 날짜 문구(date_text)가 인용 안에 있어야 하며 ③ 날짜 문구에 '일'이 없는데 창이 28일보다 짧으면 사후 지식으로
  좁힌 것으로 보고 해당 달 전체로 넓힌다.

실행 (ml/ 에서):
  python -m research.event_cal regex            # 0단계: 전 공시 정규식 (~7분, 8 프로세스)
  python -m research.event_cal eval-regex       # 0단계 적중표
  python -m research.event_cal snip             # 1단계 표본 문장 통계 (LLM 없음)
  python -m research.event_cal extract --workers 3   # 1단계 LLM 추출 (Claude Code 구독, 이어 돌리기 가능)
  python -m research.event_cal eval-pilot       # 1단계: 같은 공시에서 정규식 vs LLM
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

from research import edgar, panel  # noqa: E402

OUT = panel.RUNS / "event_cal"
Z_JUMP = 4.0

# ── 0단계: 정규식 ───────────────────────────────────────────────────────────────

MON = "January|February|March|April|May|June|July|August|September|October|November|December"
DATE = re.compile(rf"\b({MON})\s+(\d{{1,2}}),\s+(20\d\d)\b")
KW = {
    "deal": r"expected to (?:close|be completed|be consummated)|anticipate[sd]? (?:closing|completing)|merger agreement|tender offer",
    "fda": r"\bPDUFA\b|target action date|advisory committee|FDA (?:decision|action|approval)",
    "legal": r"\btrial\b|\bhearing\b|oral argument|\bjury\b|\bverdict\b|\bruling\b|court (?:will|is expected)",
    "holder": r"special meeting|stockholders? (?:will )?vote|shareholders? (?:will )?vote|annual meeting",
    "corp": r"investor day|analyst day|spin-?off|separation|distribution date",
    "debt": r"\bmatur(?:e|es|ity)\b|\bredeem|\bredemption\b",
    "patent": r"patent (?:expir|protection)|exclusivity|loss of exclusivity",
}
KWR = {k: re.compile(v, re.I) for k, v in KW.items()}
SENT = re.compile(r"(?<=[.;])\s+(?=[A-Z(])")


def _accept_day(acc_utc) -> pd.Timestamp:
    return pd.Timestamp(acc_utc).tz_convert(None).normalize()


def _scan(row):
    cik, acc, tk, acc_utc = row
    d = edgar.load_text(int(cik), acc)
    if not d:
        return []
    t0 = _accept_day(acc_utc)
    out = []
    for s in SENT.split(d["text"]):
        if len(s) > 800 or not DATE.search(s):
            continue
        kinds = [k for k, r in KWR.items() if r.search(s)]
        if not kinds:
            continue
        for m in DATE.finditer(s):
            try:
                dt = pd.Timestamp(f"{m.group(1)} {m.group(2)} {m.group(3)}")
            except ValueError:
                continue
            if 1 <= (dt - t0).days <= 365:
                for k in kinds:
                    out.append(dict(ticker=tk, acc=acc, accept=t0, start=dt, end=dt, kind=k, sent=s[:400]))
    return out


def regex_scan(procs: int = 8) -> pd.DataFrame:
    F = pd.read_parquet(edgar.EDGAR / "filings.parquet")
    rows = list(F[["cik", "acc", "ticker", "accept_utc"]].itertuples(index=False, name=None))
    with Pool(procs) as p:
        res = [r for rr in p.imap_unordered(_scan, rows, chunksize=40) for r in rr]
    E = pd.DataFrame(res).drop_duplicates(["ticker", "start", "kind", "acc"])
    OUT.mkdir(parents=True, exist_ok=True)
    E.to_parquet(OUT / "regex.parquet")
    return E


# ── 잣대: 비실적 4σ 일 · z² ─────────────────────────────────────────────────────

class Jumps:
    def __init__(self):
        raw = panel.load_raw()
        _, _, ex = panel.beta_excess(raw.C)
        sig = ex.rolling(66, min_periods=40).std().shift(1)
        Z = (ex / sig).abs()
        mem = panel.member_mask(raw).reindex_like(Z).fillna(False).astype(bool).to_numpy()
        earn = np.zeros(Z.shape, bool)
        for j, g in panel._events(raw).groupby("j"):
            for i0 in g["i0"].to_numpy():
                earn[max(i0 - 1, 0):i0 + 2, j] = True
        z = Z.to_numpy()
        self.valid = mem & np.isfinite(z) & ~earn
        self.z2 = np.where(self.valid, z ** 2, np.nan)
        self.jump = self.valid & (z > Z_JUMP)
        self.sess, self.cols = Z.index, Z.columns
        yr = self.sess.year.to_numpy()
        self.years = np.unique(yr)
        self.yr_idx = np.searchsorted(self.years, yr)
        V = pd.DataFrame(self.valid).groupby(yr).sum().to_numpy()
        self.p = pd.DataFrame(self.jump).groupby(yr).sum().to_numpy() / np.maximum(V, 1)
        self.mz2 = pd.DataFrame(self.z2).groupby(yr).mean().to_numpy()
        self.share = float(self.jump.sum() / self.valid.sum())
        self.n_jumps = int(self.jump.sum())

    def score(self, E: pd.DataFrame) -> pd.DataFrame:
        """E: ticker, start, end → hit, exp, z2_ratio, n_valid 열 추가 (창 = start−1 … end+1 세션)."""
        E = E[E["ticker"].isin(self.cols)].copy()
        s = np.searchsorted(self.sess.to_numpy(), pd.to_datetime(E["start"]).to_numpy())
        e = np.searchsorted(self.sess.to_numpy(), pd.to_datetime(E["end"]).to_numpy(), side="right") - 1
        jj = self.cols.get_indexer(E["ticker"])
        hit, exp, zr, nv = [], [], [], []
        for a, b, j in zip(s, e, jj):
            a, b = max(a - 1, 0), min(max(b, a) + 1, len(self.sess) - 1)
            if a >= len(self.sess) - 1:
                hit.append(np.nan), exp.append(np.nan), zr.append(np.nan), nv.append(0)
                continue
            v = self.valid[a:b + 1, j]
            n = int(v.sum())
            y = self.yr_idx[a]
            p = self.p[y, j]
            nv.append(n)
            if n == 0 or not np.isfinite(p):
                hit.append(np.nan), exp.append(np.nan), zr.append(np.nan)
                continue
            hit.append(float(self.jump[a:b + 1, j].any()))
            exp.append(1 - (1 - p) ** n)
            m = self.mz2[y, j]
            zr.append(np.nanmean(self.z2[a:b + 1, j]) / m if m > 0 else np.nan)
        E["hit"], E["exp"], E["z2_ratio"], E["n_valid"] = hit, exp, zr, nv
        return E.dropna(subset=["hit", "exp"])


def hit_table(E: pd.DataFrame, by: str = "kind") -> pd.DataFrame:
    g = E.groupby(by)
    T = g.agg(n=("hit", "size"), hit=("hit", "mean"), exp=("exp", "mean"), z2_ratio=("z2_ratio", "mean"),
              z2_med=("z2_ratio", "median"), win=("n_valid", "median"))
    T["lift"] = T["hit"] / T["exp"]
    T["excess_hits"] = (T["hit"] - T["exp"]) * T["n"]
    T["z"] = (T["hit"] - T["exp"]) / np.sqrt(T["exp"] * (1 - T["exp"]) / T["n"])
    # z² 배율의 t (이벤트 독립 가정 — 같은 종목 반복 언급은 상관됨 → 과대)
    T["z2_t"] = g["z2_ratio"].apply(lambda x: (x.mean() - 1) / (x.std(ddof=1) / np.sqrt(len(x))) if len(x) > 2 else np.nan)
    return T.sort_values("lift", ascending=False)


# ── 1단계: 표본 · 문장 ──────────────────────────────────────────────────────────

PILOT_SECTOR = "Health Care"
PILOT_YEARS = (2020, 2024)            # 공시 접수 연도 — 이벤트가 데이터 안(2026-11)에 들어오게
EVENT_KW = re.compile(
    r"PDUFA|action date|advisory committee|FDA|EMA|CHMP|approval|regulatory decision|top-?line|data readout|"
    r"read-?out|results (?:are|is) expected|phase (?:1|2|3|I{1,3})\b|pivotal|trial|hearing|jury|verdict|ruling|court|"
    r"merger|acquisition|tender offer|expected to (?:close|be completed)|closing|spin-?off|separation|distribution|"
    r"investor day|special meeting|vote|patent|exclusivity|generic|biosimilar|launch|matur|redeem|redemption", re.I)
TIME_KW = re.compile(rf"\b(?:{MON})\b|\bquarter\b|\bhalf of\b|\byear[- ]end\b|\bmid-?20\d\d\b|\b(?:early|late|end of) 20\d\d\b|"
                     r"\bby 20\d\d\b|\bin 20\d\d\b|\bQ[1-4]\b", re.I)
MAX_SENT = 40
MAX_LEN = 600


def pilot_filings() -> pd.DataFrame:
    raw = panel.load_raw()
    hc = [t for t, s in raw.sector.items() if s == PILOT_SECTOR]
    F = pd.read_parquet(edgar.EDGAR / "filings.parquet")
    F = F[F["ticker"].isin(hc)].copy()
    F["accept"] = F["accept_utc"].map(_accept_day)
    F = F[F["accept"].dt.year.between(*PILOT_YEARS)]
    return F.sort_values(["ticker", "accept_utc"]).drop_duplicates("acc").reset_index(drop=True)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def snippets(F: pd.DataFrame) -> dict[str, list[str]]:
    """공시별 후보 문장 — 이벤트 키워드 + 시간 표현, 그 종목의 **이전 공시에 없던** 문장만(접수 순)."""
    out = {}
    Fall = pd.read_parquet(edgar.EDGAR / "filings.parquet")
    for tk, G in F.groupby("ticker", sort=False):
        seen: set[str] = set()
        # 🔴 표본 시작 전 공시도 '본 문장'으로 넣는다 — 2020년 첫 공시가 묵은 문장으로 부풀지 않게
        prev = Fall[(Fall["ticker"] == tk) & (Fall["accept_utc"] < G["accept_utc"].min())].sort_values("accept_utc").tail(4)
        for r in prev.itertuples():
            d = edgar.load_text(int(r.cik), r.acc)
            if d:
                seen.update(hashlib.md5(_norm(s).lower().encode()).hexdigest() for s in SENT.split(d["text"]))
        for r in G.itertuples():
            d = edgar.load_text(int(r.cik), r.acc)
            if not d:
                continue
            keep = []
            for s in SENT.split(d["text"]):
                s = _norm(s)
                h = hashlib.md5(s.lower().encode()).hexdigest()
                new = h not in seen
                seen.add(h)
                if new and 40 <= len(s) <= MAX_LEN and EVENT_KW.search(s) and TIME_KW.search(s):
                    keep.append(s)
            out[r.acc] = keep[:MAX_SENT]
    return out


# ── 1단계: LLM 추출 (Claude Code 구독) ──────────────────────────────────────────

LLM_MODEL = "claude-opus-5-5"
TYPES = ["fda", "trial_readout", "deal", "legal", "holder", "corp", "patent", "launch", "debt", "other"]

EXTRACT_SYSTEM = f"""You extract SCHEDULED or EXPECTED FUTURE corporate events from sentences of SEC filings. \
For each filing you get its id, its filing date, and numbered sentences taken from it.

Return ONLY a JSON object: {{"events": [ ... ]}}. Each event:
{{"filing": "<filing id>", "type": one of {TYPES}, "quote": "<exact copy of the sentence substring that states the \
event and its timing>", "date_text": "<exact date/timing phrase copied from the quote>", "window_start": "YYYY-MM-DD", \
"window_end": "YYYY-MM-DD"}}

Rules:
- Only events that, as of the filing date, are still in the FUTURE and have a stated date or time window \
(e.g. "PDUFA date of March 26, 2024", "expected to close in the second half of 2023", "top-line data in mid-2022").
- Derive window_start/window_end ONLY from the text and the filing date. "second half of 2023" -> 2023-07-01..2023-12-31; \
"mid-2024" -> 2024-05-01..2024-08-31; "by the end of 2025" -> filing date..2025-12-31; an exact date -> that day for both. \
NEVER use your own knowledge of what later happened or of actual dates; if the text gives no usable timing, skip it.
- Types: fda = regulatory decision/approval/advisory committee (any agency); trial_readout = clinical data expected; \
deal = M&A closing/expiration/outside date; legal = trial, hearing, ruling; holder = shareholder meeting/vote; \
corp = spin-off/separation/distribution, investor day; patent = patent or exclusivity expiry, generic entry; \
launch = product launch; debt = debt maturity/redemption; other = anything else scheduled.
- Copy quote and date_text character-for-character. No commentary. If there are no events, return {{"events": []}}."""


def _batch_prompt(rows: list[dict]) -> str:
    parts = []
    for r in rows:
        lines = "\n".join(f"  [{i + 1}] {s}" for i, s in enumerate(r["sents"]))
        parts.append(f"### filing {r['acc']} (filed {r['accept']})\n{lines}")
    return "Extract events from these filings.\n\n" + "\n\n".join(parts)


def _claude(prompt: str, timeout: int = 900) -> tuple[str | None, dict]:
    with tempfile.TemporaryDirectory(prefix="ec_") as cwd:
        cmd = ["claude", "-p", prompt, "--tools", "", "--strict-mcp-config", "--setting-sources", "",
               "--disable-slash-commands", "--system-prompt", EXTRACT_SYSTEM, "--model", LLM_MODEL, "--effort", "low",
               "--output-format", "json", "--no-session-persistence"]
        env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_API_KEY")}
        env.update(DISABLE_OMC="1", OMC_SKIP_HOOKS="all")
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd, env=env)
        except subprocess.TimeoutExpired:
            return None, {"error": "timeout"}
    try:
        res = json.loads(r.stdout)
    except json.JSONDecodeError:
        return None, {"error": (r.stderr or r.stdout)[-500:]}
    meta = {k: res.get(k) for k in ("is_error", "num_turns", "total_cost_usd", "duration_ms")}
    return (None if res.get("is_error") else res.get("result")), meta


def _parse_json(text: str) -> list[dict] | None:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0)).get("events")
    except (json.JSONDecodeError, AttributeError):
        return None


_DAY = re.compile(rf"\b(?:{MON})\s+\d{{1,2}}\b|\b\d{{1,2}}/\d{{1,2}}/\d{{2,4}}\b|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{MON})\b", re.I)


def validate(ev: dict, sents: list[str], accept: pd.Timestamp) -> tuple[dict | None, str]:
    """(정제된 이벤트 | None, 사유)."""
    q, dt = _norm(str(ev.get("quote", ""))), _norm(str(ev.get("date_text", "")))
    if not q or not any(q.lower() in s.lower() for s in sents):
        return None, "quote_not_in_text"
    if not dt or dt.lower() not in q.lower():
        return None, "date_text_not_in_quote"
    try:
        a, b = pd.Timestamp(ev["window_start"]), pd.Timestamp(ev["window_end"])
    except (KeyError, ValueError, TypeError):
        return None, "bad_dates"
    if b < a:
        a, b = b, a
    if b <= accept:
        return None, "not_future"
    a = max(a, accept + pd.Timedelta(days=1))
    if (b - accept).days > 3 * 365:
        return None, "too_far"
    widened = False
    if not _DAY.search(dt) and (b - a).days < 28:           # 🔴 '일' 없는 문구를 하루로 좁혔다 → 달 전체로
        a, b = a.replace(day=1), (b + pd.offsets.MonthEnd(0))
        a = max(a, accept + pd.Timedelta(days=1))
        widened = True
    t = ev.get("type") if ev.get("type") in TYPES else "other"
    return dict(type=t, quote=q, date_text=dt, start=a.normalize(), end=b.normalize(), widened=widened,
                precise=bool(_DAY.search(dt)) and (b - a).days <= 3), "ok"


def extract(workers: int = 3, batch: int = 8, limit: int | None = None, log=print):
    OUT.mkdir(parents=True, exist_ok=True)
    F = pilot_filings()
    sp = OUT / "pilot_snippets.json"
    S = json.loads(sp.read_text()) if sp.exists() else snippets(F)
    sp.write_text(json.dumps(S))
    done_p = OUT / "pilot_raw.jsonl"
    done = set()
    if done_p.exists():
        for line in open(done_p):
            done.update(json.loads(line)["accs"])
    rows = [dict(acc=r.acc, accept=str(r.accept.date()), sents=S.get(r.acc, [])) for r in F.itertuples()]
    rows = [r for r in rows if r["sents"] and r["acc"] not in done]
    if limit:
        rows = rows[:limit]
    batches = [rows[i:i + batch] for i in range(0, len(rows), batch)]
    log(f"남은 공시 {len(rows)} · 배치 {len(batches)} · 작업자 {workers}")

    def run(b):
        t0 = time.time()
        text, meta = _claude(_batch_prompt(b))
        evs = _parse_json(text) if text else None
        rec = dict(accs=[r["acc"] for r in b], ok=evs is not None, events=evs or [], meta=meta, raw=None if evs is not None else text,
                   sec=round(time.time() - t0, 1))
        return rec

    with ThreadPoolExecutor(workers) as ex, open(done_p, "a") as fh:
        for i, rec in enumerate(ex.map(run, batches)):
            if not rec["ok"]:                     # 실패한 배치는 기록하지 않는다 → 다시 돌리면 재시도
                log(f"  배치 {i}: 실패 {str(rec['meta'])[:200]}")
                if "limit" in json.dumps(rec).lower():
                    log("사용 한도로 보인다 — 멈춤")
                    break
                continue
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            log(f"  배치 {i + 1}/{len(batches)}: 이벤트 {len(rec['events'])} · {rec['sec']}초 · 명목 ${rec['meta'].get('total_cost_usd') or 0:.3f}")


def pilot_events() -> tuple[pd.DataFrame, pd.Series]:
    F = pilot_filings().set_index("acc")
    S = json.loads((OUT / "pilot_snippets.json").read_text())
    rows, why = [], []
    for line in open(OUT / "pilot_raw.jsonl"):
        rec = json.loads(line)
        accs = set(rec["accs"])
        for ev in rec["events"]:
            acc = str(ev.get("filing", "")).strip()
            if acc not in accs:
                why.append("unknown_filing")
                continue
            r = F.loc[acc]
            v, reason = validate(ev, S.get(acc, []), r["accept"])
            why.append(reason)
            if v:
                rows.append(dict(ticker=r["ticker"], acc=acc, accept=r["accept"], **v))
    E = pd.DataFrame(rows).drop_duplicates(["ticker", "start", "end", "type"])
    return E, pd.Series(why).value_counts()


# ── CLI ───────────────────────────────────────────────────────────────────────

def main(argv=None):
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("regex")
    sp.add_parser("eval-regex")
    sp.add_parser("snip")
    x = sp.add_parser("extract")
    x.add_argument("--workers", type=int, default=3)
    x.add_argument("--batch", type=int, default=8)
    x.add_argument("--limit", type=int)
    sp.add_parser("eval-pilot")
    a = ap.parse_args(argv)
    pd.set_option("display.width", 200)
    if a.cmd == "regex":
        E = regex_scan()
        print(len(E), "events;", E["acc"].nunique(), "filings")
    elif a.cmd == "eval-regex":
        J = Jumps()
        E = J.score(pd.read_parquet(OUT / "regex.parquet").drop_duplicates(["ticker", "start", "kind"]))
        print(f"비실적 4σ 일 비율 {J.share:.5f} · 총 {J.n_jumps}")
        print(hit_table(E).round(3).to_string())
    elif a.cmd == "snip":
        F = pilot_filings()
        S = snippets(F)
        (OUT).mkdir(parents=True, exist_ok=True)
        (OUT / "pilot_snippets.json").write_text(json.dumps(S))
        n = pd.Series({k: len(v) for k, v in S.items()})
        ch = sum(len(s) for v in S.values() for s in v)
        print(f"공시 {len(F)} · 문장 있는 공시 {(n > 0).sum()} · 문장 {n.sum()} (공시당 중앙 {n.median():.0f}, 상한 {MAX_SENT}에 걸린 공시 {(n >= MAX_SENT).sum()})")
        print(f"총 {ch / 1e6:.2f}M 자 ≈ {ch / 4 / 1e6:.2f}M 토큰 (입력)")
    elif a.cmd == "extract":
        extract(a.workers, a.batch, a.limit)
    elif a.cmd == "eval-pilot":
        J = Jumps()
        L, why = pilot_events()
        print("검증 결과\n" + why.to_string())
        Fp = set(pilot_filings()["acc"])
        R = pd.read_parquet(OUT / "regex.parquet")
        R = R[R["acc"].isin(Fp)].drop_duplicates(["ticker", "start", "kind"])
        print(f"\n== 같은 공시 {len(Fp)}건 · 정규식 (정확한 날짜만)")
        print(hit_table(J.score(R)).round(3).to_string())
        Ls = J.score(L.rename(columns={"type": "kind"}))
        print(f"\n== LLM ({len(L)} 이벤트, 넓힘 {int(L['widened'].sum())})")
        print(hit_table(Ls).round(3).to_string())
        print("\n== LLM 정밀도별 (precise = 날짜 문구에 일이 있고 창 ≤ 3일)")
        print(hit_table(Ls, "precise").round(3).to_string())
        Ls.to_parquet(OUT / "pilot_scored.parquet")


if __name__ == "__main__":
    main()
