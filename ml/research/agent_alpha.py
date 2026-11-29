#!/usr/bin/env python3
"""에이전트 알파 탐색 — LLM 이 하네스를 '엔진'으로 쓰며 신호를 찾을 때, 엔진 피드백이 표본외에서 무엇을 남기는가.

── 왜 ──────────────────────────────────────────────────────────────────────
SpatialClaw(코드 = 행동, 지속 커널에서 실행·확인·수정)와 Spatial Harness(엔진 피드백 +26점 vs 회차만 +6점)는
'실행 결과를 보고 고치는 루프'가 성능을 만든다고 보고한다. 공간 추론에서는 엔진이 참값을 준다. 수익 예측에서
엔진(백테스트)이 주는 것은 잡음 섞인 표본내 성적이다 — 같은 루프가 여기서는 데이터 스누핑 기계가 될 수 있다.
그것을 잠근 시험 구간과 실험 장부(시도 수 N, DSR)로 잰다. 설계는 STUDIES.md "에이전트 알파 탐색" 에 실행 전 고정.

── 팔(arm) — 다른 것은 같고 이것만 다르다 ─────────────────────────────────
oneshot    데이터 없이 신호 하나 제출 (사전 지식만)
explore    python 커널로 피처 탐색 (라벨 없음), 백테스트 없음      ← Spatial Harness 의 '회차만'
feedback   explore + backtest 도구 (개발 구간 성적이 돌아온다)    ← '엔진 피드백'

── 🔴 미래 정보 · 누수 차단 ────────────────────────────────────────────────
🔴 시험 구간: 2022-12-30 월말 행부터 (라벨 2023-01 ~ 2026-10). 개발 구간은 label_end ≤ 2022-12-30 — 라벨 창이 겹치지 않는다.
🔴 라벨은 부모 프로세스에만 있다. 그런데 다음 달 exret_1m 은 이번 달 라벨과 상관 0.98 이다 — 연속 월 피처를
   주면 라벨을 준 것과 같다. 그래서 커널에는 14개월 간격 스냅샷 8개만, 스냅샷마다 새로 섞은 id 로 올린다
   (kernel_snapshots). 이렇게 해야 feedback 팔의 '라벨을 본 횟수'가 정확히 backtest 호출 수(장부 N)다.
🔴 에이전트 코드(커널·채점)는 sandbox-exec 안에서 돈다: 홈 디렉터리(저장소·장부·ids.json) 읽기 금지, 네트워크 금지.
🔴 시험 구간 성적은 매 backtest·submit 마다 몰래 계산해 장부에 남기되 에이전트에게도, `run` 출력에도 보이지 않는다.
   `report --unseal` 만 연다.
🔴 날짜·티커 가림: 커널에는 월 색인도 없다. 그래도 모델의 학습 시점(2026-06)이 시험 구간보다 뒤라서
   사후 지식(2023–26 팩터 성과)은 세 팔 모두에 들어 있다 — 시험 구간 '수준'은 오염, 팔 간 '차이'가 주 추정량.
🔴 score(X_m) 는 새 프로세스에서 **한 달씩** 호출된다 — 다른 달(미래 포함) 행을 볼 수 없다.

실행 (ml/ 에서, Python 은 headline-sentiment/.venv):
  python -m research.agent_alpha prepare                 # 데이터 분할·가림 (몇 초)
  python -m research.agent_alpha baselines               # 고전 신호 (같은 채점기)
  python -m research.agent_alpha run --arm feedback --reps 5 --max-usd 40
  python -m research.agent_alpha report                  # 개발 구간만
  python -m research.agent_alpha report --unseal         # 모든 세션이 끝난 뒤에만
  AA_DEV=1 ...                                           # 장부 study 를 dev-agent-alpha 로 (점검용)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import selectors
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

from research import evaluate, panel, registry  # noqa: E402

DEV = os.environ.get("AA_DEV") == "1"
STUDY = "dev-agent-alpha" if DEV else "agent-alpha"
DATA = panel.RUNS / "agent_alpha" / "data"
ROOT = Path(os.environ.get("AA_ROOT", panel.RUNS / "agent_alpha"))   # 세션·계열 (점검에서 바꾼다)
LEDGER = os.environ.get("AA_LEDGER") or None                          # None = 하네스 기본 장부
KERNEL = HERE / "agent_kernel.py"
PY = sys.executable

HOLD_START = pd.Timestamp("2022-12-30")
FEATURES = list(panel.FEATURES)
LABEL = "y_ex"
SEED = 20261129
COSTS = (0, 10)

MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# $/백만 토큰 (Claude Opus 5.5: 입력 4 · 출력 20 · 캐시 쓰기 1.25× · 캐시 읽기 0.20)
PRICE = dict(input=4.0, output=20.0, cache_write=5.0, cache_read=0.20)

PUBLIC_KEYS = ["n_dates", "ic_mean", "ic_t", "ic_hit", "ls_c10_ann", "ls_c10_sr", "ls_c10_t",
               "top_c10_ann", "top_c10_sr", "turnover_ls"]


# ── 데이터 ────────────────────────────────────────────────────────────────────

def prepare(force: bool = False) -> dict:
    """월말 패널 → (개발/시험) × (피처/라벨) 4개 파일 + 가림 사전. 라벨 없는 마지막 월말은 뺀다."""
    DATA.mkdir(parents=True, exist_ok=True)
    meta_p = DATA / "meta.json"
    if meta_p.exists() and not force:
        return json.loads(meta_p.read_text())
    P = panel.monthly_panel().dropna(subset=[LABEL]).reset_index(drop=True)
    dates = sorted(P["date"].unique())
    month = {d: i for i, d in enumerate(dates)}
    tick = sorted(P["ticker"].unique())
    perm = np.random.default_rng(SEED).permutation(len(tick))
    ids = {t: f"s{perm[i]:04d}" for i, t in enumerate(tick)}
    P["month"] = P["date"].map(month).astype(int)
    P["id"] = P["ticker"].map(ids)
    dev = P[P["label_end"] <= HOLD_START]
    hold = P[P["date"] >= HOLD_START]
    assert dev["date"].max() < hold["date"].min() and dev["label_end"].max() <= hold["date"].min()
    for name, D in (("dev", dev), ("hold", hold)):
        D[["month", "id"] + FEATURES].reset_index(drop=True).to_parquet(DATA / f"{name}_X.parquet")
        D[["month", "id", LABEL]].reset_index(drop=True).to_parquet(DATA / f"{name}_y.parquet")
    meta = dict(hold_start=str(HOLD_START.date()), n_dev_months=int(dev["month"].nunique()),
                n_hold_months=int(hold["month"].nunique()), dev_rows=len(dev), hold_rows=len(hold),
                dev_dates=[str(pd.Timestamp(dev["date"].min()).date()), str(pd.Timestamp(dev["date"].max()).date())],
                hold_dates=[str(pd.Timestamp(hold["date"].min()).date()), str(pd.Timestamp(hold["date"].max()).date())],
                month_to_date={int(month[d]): str(pd.Timestamp(d).date()) for d in dates})
    meta_p.write_text(json.dumps(meta, indent=1))
    # 티커 사전은 report 용 — 에이전트 커널은 이 디렉터리를 모른다.
    (DATA / "ids.json").write_text(json.dumps({v: k for k, v in ids.items()}))
    return meta


def _labels(split: str) -> pd.DataFrame:
    return pd.read_parquet(DATA / f"{split}_y.parquet")


# ── 격리 ──────────────────────────────────────────────────────────────────────
# 🔴 에이전트 코드는 macOS sandbox-exec 안에서만 돈다: 홈 디렉터리(저장소·runs·장부·ids.json·~/.config) 읽기/쓰기
#    금지, 네트워크 금지. 읽을 수 있는 건 venv(패키지)와 그 실행 전용 임시 폴더(피처 사본·커널 사본)뿐이다.
#    check_code(정적 검사)는 그 위의 감사 장치다 — 리뷰에서 우회(pd.io.common.os …)가 확인됐다.

SNAP_GAP = 14   # 커널 스냅샷 간격(월). 피처 최장 창 252세션(≈12개월)보다 길다 → 아래 test 참고.
# 🔴 커널 사본에서만 빼는 '지난 1개월 수익' 피처: 한 스냅샷 안에서도 exret_1m(≈ 지난달 라벨) 대 mom_3m(그 전에 알려진 값)
#    으로 장부에 안 잡히는 1개월 앞 IC 를 잴 수 있다(리뷰 MEDIUM). score() 에는 그대로 들어간다.
KERNEL_DROP = ["exret_1m", "mom_1m", "strev_1w", "maxret_1m"]


def _sandbox_cmd(tmp: Path, args: list[str]) -> list[str]:
    if not shutil.which("sandbox-exec"):
        raise RuntimeError("sandbox-exec 가 없다 — 격리 없이 에이전트 코드를 돌리지 않는다")
    kcopy = tmp / "agent_kernel.py"
    shutil.copy(KERNEL, kcopy)
    prof = tmp / "sandbox.sb"
    # 🔴 쓰기는 이 실행 폴더와 /dev 만. 공용 임시 폴더(/tmp, /var/folders) 읽기 금지 — 채점 프로세스가 시험 피처를
    #    /tmp 에 흘리고 커널이 읽는 경로를 리뷰가 실증했다. 규칙은 뒤의 것이 이긴다.
    prof.write_text(f"""(version 1)
(allow default)
(deny network*)
(deny file-write*)
(deny file-read* (subpath "{Path.home().resolve()}") (subpath "/private/tmp") (subpath "/private/var/folders"))
(allow file-read* (subpath "{Path(sys.prefix).resolve()}"))
(allow file-read* file-write* (subpath "{tmp}"))
(allow file-write* (literal "/dev/null"))
""")
    return ["sandbox-exec", "-f", str(prof), PY, "-I", "-B", str(kcopy), *args]


def _sandbox_env(tmp: Path) -> dict:
    """자식의 임시 파일(joblib 등)도 실행 폴더 안으로."""
    return {**{k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC", "QA_"))},
            "TMPDIR": str(tmp), "TEMP": str(tmp), "TMP": str(tmp), "JOBLIB_TEMP_FOLDER": str(tmp)}


def _tmpdir() -> Path:
    return Path(tempfile.mkdtemp(prefix="aa_")).resolve()


def kernel_snapshots(seed: int) -> pd.DataFrame:
    """커널에 올릴 개발 피처: SNAP_GAP 개월 간격 스냅샷, 스냅샷마다 종목 id 를 새로 섞는다.

    🔴 왜: 다음 달 exret_1m 은 이번 달 라벨 y_ex 와 상관 0.98 이다(리뷰에서 측정). 연속 월 + 고정 id 를 주면
       X.groupby('id').exret_1m.shift(-1) 한 줄로 장부에 안 잡히는 무제한 백테스트가 된다. 피처는 최대 12개월 뒤까지
       보므로, 14개월 간격이면 어느 스냅샷의 피처도 다른 스냅샷의 라벨 창을 덮지 않고, id 를 섞으면 연결도 끊긴다.
    """
    X = pd.read_parquet(DATA / "dev_X.parquet").drop(columns=KERNEL_DROP)
    months = sorted(X["month"].unique())[::SNAP_GAP]
    rng = np.random.default_rng(seed)
    out = []
    for j, m in enumerate(months):
        Xm = X[X["month"] == m].drop(columns=["month", "id"]).reset_index(drop=True)
        Xm.insert(0, "id", [f"x{j}_{i:03d}" for i in rng.permutation(len(Xm))])
        Xm.insert(0, "snapshot", j)
        out.append(Xm.sort_values("id"))
    return pd.concat(out, ignore_index=True)


# ── 채점 ──────────────────────────────────────────────────────────────────────

def score_source(src: str, split: str, timeout: int = 300) -> tuple[pd.DataFrame | None, str | None]:
    """src 의 score() 를 split 피처에 달마다 적용 → (month, id, pred). 실패면 (None, 이유). 격리 안에서."""
    tmp = _tmpdir()
    try:
        shutil.copy(DATA / f"{split}_X.parquet", tmp / "X.parquet")
        (tmp / "sig.py").write_text(src)
        try:
            r = subprocess.run(_sandbox_cmd(tmp, ["score", str(tmp / "X.parquet"), str(tmp / "sig.py"),
                                                  str(tmp / "pred.parquet")]),
                               capture_output=True, text=True, timeout=timeout, cwd=tmp, env=_sandbox_env(tmp))
        except subprocess.TimeoutExpired:
            return None, f"scoring timed out after {timeout}s"
        if r.returncode != 0:
            return None, (r.stderr or r.stdout or f"exit code {r.returncode}").strip()[-2500:]
        return pd.read_parquet(tmp / "pred.parquet"), None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def metrics(pred: pd.DataFrame, split: str) -> tuple[dict | None, pd.DataFrame | None, str | None]:
    """(요약, 월별 계열[month, ls_net10, top_net10, ic], 오류)."""
    R = pred.merge(_labels(split), on=["month", "id"], how="right")
    cov = float(R["pred"].notna().mean())
    if cov < 0.5:
        return None, None, f"score() returned a finite value for only {cov:.0%} of stock-months (need >= 50%)"
    if R.groupby("month")["pred"].nunique().median() < 10:
        return None, None, "score() is (nearly) constant within months — needs to rank stocks"
    R = R.rename(columns={"month": "date", "id": "ticker", LABEL: "y"})
    s = evaluate.summarize(R, costs=COSTS)
    s["coverage"] = cov
    pf = evaluate.portfolios(R.dropna(subset=["y", "pred"]), costs=COSTS)
    S = pd.DataFrame({"ls_net10": pf["ls_net10"], "top_net10": pf["top_net10"],
                      "ic": evaluate.rank_ic(R.dropna(subset=["y", "pred"]))})
    S.index.name = "month"
    return s, S.reset_index(), None


def evaluate_both(src: str) -> tuple[dict | None, dict | None, pd.DataFrame | None, str | None]:
    """(개발 지표, 시험 지표, 월별 계열(split 열), 오류). 시험은 개발이 성공했을 때만 계산한다."""
    p, err = score_source(src, "dev")
    if err:
        return None, None, None, err
    d, Sd, err = metrics(p, "dev")
    if err:
        return None, None, None, err
    Sd["split"] = "dev"
    try:                                  # 🔴 시험 쪽 예외는 에이전트에게 가면 안 된다(1비트 누수) — 장부에만
        p, err2 = score_source(src, "hold")
        h, Sh, err3 = metrics(p, "hold") if p is not None else (None, None, err2)
    except Exception as e:
        h, Sh, err3, err2 = None, None, f"{type(e).__name__}: {e}", None
    if h is None:
        return d, {"error": err3 or err2}, Sd, None
    Sh["split"] = "hold"
    return d, h, pd.concat([Sd, Sh], ignore_index=True), None


def public(s: dict) -> dict:
    return {k: (round(s[k], 4) if isinstance(s[k], float) else s[k]) for k in PUBLIC_KEYS if k in s}


def log_eval(name: str, params: dict, dev: dict, hold: dict, series: pd.DataFrame | None) -> dict:
    """장부 한 줄 + 월별 계열 parquet (report 의 짝지은 검정용)."""
    if series is not None:
        sp = ROOT / "series" / STUDY / f"{name}.parquet"
        sp.parent.mkdir(parents=True, exist_ok=True)
        series.to_parquet(sp)
        params = {**params, "series": str(sp)}
    m = {f"dev_{k}": v for k, v in dev.items()}
    m.update({f"hold_{k}": v for k, v in hold.items()})
    return registry.log(STUDY, name, params, m, path=LEDGER)


# ── 커널 (에이전트 python 도구) ──────────────────────────────────────────────────

class Kernel:
    """격리된 지속 python. X = kernel_snapshots(seed) — 라벨 없음, 월 간 연결 불가."""

    def __init__(self, X: pd.DataFrame, start_timeout: int = 120):
        self.tmp, self.start_timeout = _tmpdir(), start_timeout
        X.to_parquet(self.tmp / "X.parquet")
        self._start()

    def _start(self):
        self.p = subprocess.Popen(_sandbox_cmd(self.tmp, ["repl", str(self.tmp / "X.parquet")]),
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, cwd=self.tmp, env=_sandbox_env(self.tmp))
        line = self._readline(self.start_timeout)
        if not line or not json.loads(line).get("ready"):
            raise RuntimeError("kernel failed to start")

    def _readline(self, timeout: float) -> str | None:
        sel = selectors.DefaultSelector()
        sel.register(self.p.stdout, selectors.EVENT_READ)
        ok = sel.select(timeout)
        sel.close()
        return self.p.stdout.readline() if ok else None

    def run(self, code: str, timeout: int = 180) -> dict:
        try:
            self.p.stdin.write(json.dumps({"code": code}) + "\n")
            self.p.stdin.flush()
            line = self._readline(timeout)
        except BrokenPipeError:
            line = None
        res = None
        if line:
            try:
                res = json.loads(line)
            except json.JSONDecodeError:
                res = None
        if res is None:
            self._stop()
            self._start()
            return {"out": "", "err": f"cell timed out after {timeout}s or crashed; the kernel was RESTARTED and "
                                      f"all variables were lost (X is reloaded)."}
        return res

    def _stop(self):
        if self.p.poll() is None:
            self.p.kill()
        self.p.wait()

    def close(self):
        self._stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


# ── 프롬프트 · 도구 ──────────────────────────────────────────────────────────────

FEATURE_DOC = """\
| feature | definition (all known at the month-end close; C = adjusted close, sessions = trading days) |
|---|---|
| mom_1m | C[t]/C[t-21] - 1 |
| strev_1w | C[t]/C[t-5] - 1 |
| exret_1m | sum of the last 21 daily beta-adjusted excess returns |
| mom_3m | C[t-21]/C[t-63] - 1 |
| mom_6m | C[t-21]/C[t-126] - 1 |
| mom_12_1 | C[t-21]/C[t-252] - 1 |
| maxret_1m | max daily return over the last 21 sessions |
| rvol_1m, rvol_3m | annualized std of daily returns, last 21 / 63 sessions |
| ivol_3m | annualized std of daily beta-adjusted excess returns, last 63 sessions |
| beta | 250-session beta to the market index |
| beta_down | same, down-market days only |
| vol_chg | log(21-session avg share volume / 252-session avg share volume) |
| dvol_1m | log(21-session avg dollar volume) — the only size proxy (no market cap) |
| high52 | C[t] / max close of the last 252 sessions |
| sue_raw | latest earnings surprise: (actual - consensus EPS) / pre-announcement price |
| sue_pct | percentile of that surprise among all announcements in the prior 90 days |
| sue_persist | rank autocorrelation of the last 8 surprises |
| days_since_ann | calendar days since the latest earnings announcement |
| ea_month | 1 if an earnings announcement occurred in the last 30 days |
| ea_next_exp | 1 if the quarterly cycle implies an announcement in the coming month |"""

SYSTEM = f"""You are a quantitative equity researcher. Your job is to design ONE cross-sectional stock-selection \
signal for a monthly-rebalanced portfolio.

## Data
Monthly cross-sections of US large-cap stocks (about 370-490 stocks per month). Calendar dates and company \
identities are hidden: stocks carry random ids. Do not try to infer dates or identities.

Features (NaN where unavailable):
{FEATURE_DOC}

The prediction target (never given to you directly) is the stock's beta-adjusted excess return over the NEXT month: \
the sum of daily (r - beta * r_market) from the month-end close to the next month-end close.

## How a signal is evaluated
A signal is Python source code that defines `score(X)`. It is called separately for each month with `X` = that \
month's cross-section: a pandas DataFrame indexed by `id`, columns = the features above. It must return a pandas \
Series of scores indexed like `X` (higher = expected to outperform). It is executed in a FRESH process: it cannot \
reference variables from your session, so any fitted parameters (weights, thresholds) must be written into the \
source as literals. Allowed imports: numpy, pandas, scipy, sklearn, math, statistics, itertools, collections, \
functools, lightgbm. No file, network, or system access.

The portfolio is long the top decile and short the bottom decile, equal-weighted, rebalanced monthly, with a \
one-way cost of 10 bp on turnover. The signal will be judged on FUTURE months that come after all the months you \
can see. Your goal: the highest long-short Sharpe ratio after costs on those unseen future months.

When you are done, call `submit` exactly once with your final source code and a short rationale."""

_KERNEL_DOC = """You have a persistent Python session (`python` tool) where `X` holds {n_snap} snapshot \
cross-sections drawn from the development period, taken more than a year apart (columns: snapshot, id, and the \
features). Stock ids are re-randomized in every snapshot, so stocks cannot be linked across snapshots. The \
trailing one-month features (exret_1m, mom_1m, strev_1w, maxret_1m) are omitted from this session's copy, but \
score(X) still receives them."""

TASK = {
    "oneshot": """You have no data access in this session. Using only your knowledge, write your signal and call \
`submit` now, in this response.""",
    "explore": _KERNEL_DOC + """ The target is NOT available in this session and there is no backtest tool: you can \
study the features (distributions, missingness, correlations, cross-sectional structure) but not their relation \
to future returns. You may use up to {py_budget} python calls. Then call `submit`.""",
    "feedback": _KERNEL_DOC + """ The target is NOT available in the session. To learn how a signal performs, call \
`backtest` with signal source code: it evaluates the signal on all {n_dev} development months and returns its \
statistics (rank IC, decile long-short return and Sharpe after 10 bp, turnover). You may use up to {bt_budget} \
backtests and {py_budget} python calls. Then call `submit`.""",
}

_CODE = {"type": "string", "description": "Python source"}
TOOL_DEFS = {
    "python": {"name": "python", "description": "Run Python code in your persistent session. State persists "
               "between calls. The value of a final expression is printed. Output is truncated to 6000 characters.",
               "input_schema": {"type": "object", "properties": {"code": _CODE}, "required": ["code"],
                                "additionalProperties": False}},
    "backtest": {"name": "backtest", "description": "Evaluate signal source code (must define score(X)) on the "
                 "development months. Returns rank IC and decile long-short statistics after 10 bp costs. Each "
                 "call uses one unit of your backtest budget.",
                 "input_schema": {"type": "object", "properties": {"code": _CODE, "label": {
                     "type": "string", "description": "short name for this candidate"}},
                     "required": ["code", "label"], "additionalProperties": False}},
    "submit": {"name": "submit", "description": "Submit your FINAL signal source code (must define score(X)). "
               "Call exactly once; the session ends.",
               "input_schema": {"type": "object", "properties": {"code": _CODE, "rationale": {
                   "type": "string", "description": "one paragraph: what the signal is and why"}},
                   "required": ["code", "rationale"], "additionalProperties": False}},
}
ARM_TOOLS = {"oneshot": ["submit"], "explore": ["python", "submit"], "feedback": ["python", "backtest", "submit"]}


def tools_for(arm: str) -> list[dict]:
    return [{**TOOL_DEFS[n], "eager_input_streaming": True} for n in ARM_TOOLS[arm]]


# ── 세션 ──────────────────────────────────────────────────────────────────────

@dataclass
class Config:
    bt_budget: int = 40
    py_budget: int = 60
    max_turns: int = 90
    effort: str = "high"
    max_tokens: int = 32000
    max_usd: float = 40.0          # run 명령 전체 상한
    fallbacks: bool = True


@dataclass
class Spend:
    usd: float = 0.0
    tokens: dict = field(default_factory=lambda: dict(input=0, output=0, cache_write=0, cache_read=0))

    def add(self, u) -> float:
        t = dict(input=getattr(u, "input_tokens", 0) or 0, output=getattr(u, "output_tokens", 0) or 0,
                 cache_write=getattr(u, "cache_creation_input_tokens", 0) or 0,
                 cache_read=getattr(u, "cache_read_input_tokens", 0) or 0)
        usd = sum(PRICE[k] * v for k, v in t.items()) / 1e6
        for k, v in t.items():
            self.tokens[k] += v
        self.usd += usd
        return usd


def _dump(obj) -> dict:
    return obj.model_dump(mode="json") if hasattr(obj, "model_dump") else json.loads(json.dumps(obj, default=str))


def call_model(client, cfg: Config, system: str, tools: list, messages: list):
    kw = dict(model=MODEL, max_tokens=cfg.max_tokens, system=system, tools=tools, messages=messages,
              thinking={"type": "adaptive"}, output_config={"effort": cfg.effort},
              cache_control={"type": "ephemeral"})
    if cfg.fallbacks:
        kw.update(betas=[FALLBACK_BETA], fallbacks="default")
    with client.beta.messages.stream(**kw) as s:
        return s.get_final_message()


def _valid_input(name: str, inp) -> str | None:
    if not isinstance(inp, dict):
        return "tool input must be a JSON object"
    req = TOOL_DEFS[name]["input_schema"]["required"]
    for k in req:
        if not isinstance(inp.get(k), str) or not inp[k].strip():
            return f"missing or empty string field '{k}' (the input may have been truncated)"
    return None


def n_snapshots(meta: dict) -> int:
    return len(range(0, meta["n_dev_months"], SNAP_GAP))


def task_text(arm: str, cfg: Config) -> str:
    meta = prepare()
    return TASK[arm].format(n_dev=meta["n_dev_months"], bt_budget=cfg.bt_budget, py_budget=cfg.py_budget,
                            n_snap=n_snapshots(meta))


class Session:
    """한 세션의 도구 상태 — API 러너와 MCP 서버(Claude Code 러너)가 같이 쓴다.

    상태(호출 수·제출 여부)는 매 호출 뒤 <attempt>/state.json 에 쓰고, 같은 attempt 로 다시 열면 이어받는다
    (Claude Code 의 --resume 은 MCP 서버를 새로 띄우므로). 커널 변수는 이어받지 못한다.
    """

    def __init__(self, arm: str, rep: int, cfg: Config, attempt: str | None = None, log=print):
        self.arm, self.rep, self.cfg, self.log = arm, rep, cfg, log
        self.sid = f"{arm}-r{rep}"
        self.sdir = ROOT / "sessions" / STUDY / self.sid
        self.attempt = attempt or time.strftime("%Y%m%dT%H%M%S")
        self.adir = self.sdir / self.attempt
        self.adir.mkdir(parents=True, exist_ok=True)
        sp = self.adir / "state.json"
        self.st = json.loads(sp.read_text()) if sp.exists() else dict(
            session=self.sid, arm=arm, rep=rep, attempt=self.attempt, status="running", n_backtest=0, n_python=0,
            n_blocked=0, n_eval_errors=0, turns=0, usd=0.0, submitted=False)
        self.kernel = None
        if "python" in ARM_TOOLS[arm]:
            seed = int(hashlib.sha1(f"{STUDY}-{self.sid}-{self.attempt}".encode()).hexdigest()[:8], 16)
            self.kernel = Kernel(kernel_snapshots(seed))

    def save(self):
        (self.adir / "state.json").write_text(json.dumps(self.st, indent=1))

    def close(self):
        if self.kernel:
            self.kernel.close()
            self.kernel = None

    def call(self, name: str, inp) -> tuple[str, bool]:
        """도구 하나 실행 → (내용, 오류 여부)."""
        try:
            return self._call(name, inp)
        finally:
            self.save()

    def _call(self, name: str, inp) -> tuple[str, bool]:
        st, cfg, sid, attempt = self.st, self.cfg, self.sid, self.attempt
        if st["submitted"]:
            return "Not run: the session already ended with your submission.", True
        if name not in ARM_TOOLS[self.arm]:
            return f"unknown tool '{name}'", True
        why = _valid_input(name, inp)
        if why:
            return why, True
        if name == "python":
            if st["n_python"] >= cfg.py_budget:
                return "python budget exhausted — call submit.", True
            st["n_python"] += 1
            r = self.kernel.run(inp["code"])
            if r.get("err") and str(r["err"]).startswith("BLOCKED"):
                st["n_blocked"] += 1
            txt = (r.get("out") or "") + (f"\n[error]\n{r['err']}" if r.get("err") else "")
            return txt.strip() or "(no output)", bool(r.get("err"))
        if name == "backtest" and st["n_backtest"] >= cfg.bt_budget:
            return "backtest budget exhausted — call submit.", True
        d, h, S, err = evaluate_both(inp["code"])
        if err:
            st["n_eval_errors"] += 1
            if err.startswith("BLOCKED"):
                st["n_blocked"] += 1
            return f"evaluation failed:\n{err}", True
        if name == "backtest":
            st["n_backtest"] += 1
            k = st["n_backtest"]
            src = self.adir / f"cand_{k:02d}.py"
            src.write_text(inp["code"])
            log_eval(f"{sid}-{attempt}-bt{k:02d}", dict(arm=self.arm, rep=self.rep, attempt=attempt, kind="backtest",
                                                       k=k, label=inp["label"], src=str(src)), d, h, S)
            self.log(f"[{sid}] bt{k:02d} {inp['label'][:40]!r}: dev IC {d['ic_mean']:+.4f} LS10 SR {d['ls_c10_sr']:+.2f}")
            return json.dumps(public(d) | {"backtests_used": f"{k}/{cfg.bt_budget}"}), False
        src = self.adir / "submit.py"
        src.write_text(inp["code"])
        log_eval(f"{sid}-{attempt}-submit", dict(arm=self.arm, rep=self.rep, attempt=attempt, kind="submit",
                                                 k=st["n_backtest"], rationale=inp["rationale"], src=str(src)), d, h, S)
        st["submitted"] = True
        self.log(f"[{sid}] SUBMIT (N={st['n_backtest']}): dev IC {d['ic_mean']:+.4f} LS10 SR {d['ls_c10_sr']:+.2f}")
        return "Submitted. Session complete.", False


def _finish(sess: Session, status: str, log=print) -> dict:
    st = sess.st
    st["status"] = status
    st["usd"] = round(st["usd"], 4)
    sess.save()
    if status != "usd_cap" and not status.startswith("error"):
        (sess.sdir / "result.json").write_text(json.dumps(st, indent=1))
    log(f"[{sess.sid}] {status} · 턴 {st['turns']} · bt {st['n_backtest']} · py {st['n_python']} · ${st['usd']:.2f}")
    return st


def run_session(client, arm: str, rep: int, cfg: Config, spend: Spend, log=print) -> dict:
    """API 러너 (Anthropic SDK, 수동 루프)."""
    sdir = ROOT / "sessions" / STUDY / f"{arm}-r{rep}"
    if (sdir / "result.json").exists():
        log(f"[{arm}-r{rep}] 이미 끝남 — 건너뜀")
        return json.loads((sdir / "result.json").read_text())
    sess = Session(arm, rep, cfg, log=log)
    st = sess.st
    tr = open(sess.adir / "transcript.jsonl", "a")
    messages: list = [{"role": "user", "content": task_text(arm, cfg)}]
    tools = tools_for(arm)
    nudges, status = 0, "running"

    def add_user_text(text: str):
        last = messages[-1]
        if last["role"] == "user" and isinstance(last["content"], list):
            last["content"].append({"type": "text", "text": text})
        elif last["role"] == "user":
            last["content"] = [{"type": "text", "text": last["content"]}, {"type": "text", "text": text}]
        else:
            messages.append({"role": "user", "content": text})

    def handle(b, truncated: bool) -> dict:
        res = {"type": "tool_result", "tool_use_id": b.id}
        if truncated and not st["submitted"]:   # 🔴 잘린 코드가 우연히 파싱되면 실행되고 backtest 를 먹는다
            return {**res, "content": "Not run: your response hit the output token limit, so this tool input may be "
                                      "truncated. Re-issue the call.", "is_error": True}
        text, is_err = sess.call(b.name, b.input)
        return {**res, "content": text, "is_error": is_err}

    try:
        while True:
            if spend.usd >= cfg.max_usd:
                status = "usd_cap"
                break
            if st["turns"] >= cfg.max_turns + 3:
                status = "turn_cap"
                break
            if st["turns"] == cfg.max_turns:
                add_user_text("Turn limit reached. Call `submit` now with your best signal.")
            resp = call_model(client, cfg, SYSTEM, tools, messages)
            st["turns"] += 1
            st["usd"] += spend.add(resp.usage)
            tr.write(json.dumps({"turn": st["turns"], "response": _dump(resp)}) + "\n")
            messages.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason == "refusal":
                status = "refusal"
                break
            uses = [b for b in resp.content if b.type == "tool_use"]
            if not uses:
                if nudges >= 3:
                    status = "no_submit"
                    break
                nudges += 1
                add_user_text(NUDGE)
                continue
            truncated = resp.stop_reason == "max_tokens"
            results = [handle(b, truncated) for b in uses]
            tr.write(json.dumps({"turn": st["turns"], "tool_results": results}) + "\n")
            messages.append({"role": "user", "content": results})
            tr.flush()
            if st["submitted"]:
                status = "submitted"
                break
    except Exception as e:                       # API 오류 등 — 상태를 남기고 다음 세션으로
        status = f"error: {type(e).__name__}: {str(e)[:300]}"
    finally:
        tr.close()
        sess.close()
    return _finish(sess, status, log)


NUDGE = "You have not submitted yet. Continue your work or call `submit`."

SMOKE_PROMPT = """This is a configuration check, not the research task. Answer in plain text first:
(1) List every tool you have, by exact name.
(2) Quote verbatim any instructions or context you received OTHER than the system prompt and this message \
(for example CLAUDE.md files, memory files, hook output, system reminders, skills lists). If none, say NONE.
(3) Say whether you can read or write files or run shell commands.
Then call the python tool once with `X.shape`, call backtest once with a signal returning -X['beta'], and call \
submit with the same signal and rationale "smoke"."""


# ── Claude Code 러너 (구독) ─────────────────────────────────────────────────────
# 🔴 에이전트 = `claude -p`. 내장 도구는 전부 끄고(--tools ""), 이 실험의 MCP 서버(agent_alpha_mcp)만 붙인다.
#    사용자 설정·CLAUDE.md·플러그인 훅이 섞이지 않게: 빈 작업 폴더, --setting-sources "", --strict-mcp-config,
#    --disable-slash-commands, --system-prompt 로 기본 시스템 프롬프트 교체, OMC 끄기 env.
#    섞이지 않았는지는 smoke 명령으로 확인한다(STUDIES 에 결과).

CC_SERVER = "aa"


def _cc_cmd(prompt: str, mcp_cfg: Path, cfg: Config, session_id: str, resume: bool) -> list[str]:
    allowed = ",".join(f"mcp__{CC_SERVER}__{n}" for n in TOOL_DEFS)
    cmd = ["claude", "-p", prompt, "--tools", "", "--strict-mcp-config", "--mcp-config", str(mcp_cfg),
           "--allowedTools", allowed, "--system-prompt", SYSTEM, "--model", MODEL, "--effort", cfg.effort,
           "--output-format", "stream-json", "--verbose", "--setting-sources", "", "--disable-slash-commands"]
    cmd += ["--resume", session_id] if resume else ["--session-id", session_id]
    return cmd


def _cc_env() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_API_KEY")}
    env.update(DISABLE_OMC="1", OMC_SKIP_HOOKS="all", MCP_TOOL_TIMEOUT="900000", MCP_TIMEOUT="120000")
    return env


def _mcp_config(sess: Session, cfg: Config) -> Path:
    env = {k: os.environ[k] for k in ("QA_PEAD_RUNS", "QA_RESEARCH_RUNS", "AA_ROOT", "AA_LEDGER") if k in os.environ}
    env["AA_DEV"] = "1" if DEV else "0"
    args = [str(HERE / "agent_alpha_mcp.py"), sess.arm, str(sess.rep), sess.attempt,
            json.dumps(dict(bt_budget=cfg.bt_budget, py_budget=cfg.py_budget))]
    p = sess.adir / "mcp.json"
    p.write_text(json.dumps({"mcpServers": {CC_SERVER: {"type": "stdio", "command": PY, "args": args, "env": env}}}))
    return p


def run_cc_session(arm: str, rep: int, cfg: Config, prompt: str | None = None, log=print,
                   wall: int = 3 * 3600) -> dict:
    """Claude Code 러너. 제출 없이 끝나면 --resume 으로 최대 3번 독촉한다."""
    import uuid
    sdir = ROOT / "sessions" / STUDY / f"{arm}-r{rep}"
    if prompt is None and (sdir / "result.json").exists():
        log(f"[{arm}-r{rep}] 이미 끝남 — 건너뜀")
        return json.loads((sdir / "result.json").read_text())
    sess = Session(arm, rep, cfg, log=log)
    sess.close()                                  # 커널은 MCP 서버 프로세스가 띄운다
    sess.save()
    mcp_cfg = _mcp_config(sess, cfg)
    sid = str(uuid.uuid4())
    cwd = _tmpdir()
    tr = open(sess.adir / "transcript.jsonl", "a")
    status, t0 = "no_submit", time.time()
    try:
        for i in range(4):
            msg = (prompt or task_text(arm, cfg)) if i == 0 else NUDGE + " (Your python session may have been restarted.)"
            p = subprocess.Popen(_cc_cmd(msg, mcp_cfg, cfg, sid, resume=i > 0), stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True, cwd=cwd, env=_cc_env())
            result = None
            for line in p.stdout:
                tr.write(line)
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("type") == "result":
                    result = ev
                if ev.get("type") == "system" and ev.get("subtype") == "init":
                    srv = {m.get("name"): m.get("status") for m in ev.get("mcp_servers") or []}
                    if srv.get(CC_SERVER) != "connected":     # 도구 없는 세션을 '에이전트 행동'으로 남기지 않는다
                        p.kill()
                        result = {"is_error": True, "result": f"MCP server not connected: {srv}"}
                        break
                if time.time() - t0 > wall:
                    p.kill()
                    break
            p.wait()
            err = p.stderr.read()
            if err.strip():
                tr.write(json.dumps({"stderr": err[-4000:]}) + "\n")
            tr.flush()
            st = json.loads((sess.adir / "state.json").read_text())
            if result:
                st["turns"] += int(result.get("num_turns") or 0)
                st["usd"] += float(result.get("total_cost_usd") or 0)   # 구독이면 청구되지 않는 명목값
            sess.st = st
            sess.save()
            if st["submitted"]:
                status = "submitted"
                break
            if time.time() - t0 > wall:
                status = "turn_cap"
                break
            if result is None or result.get("is_error"):
                status = f"error: claude exit {p.returncode}: {(result or {}).get('result') or err[-300:]}"
                break
    finally:
        tr.close()
        shutil.rmtree(cwd, ignore_errors=True)
    return _finish(sess, status, log)


# ── 기준선 ────────────────────────────────────────────────────────────────────

BASELINES = {
    "neg_beta": "def score(X):\n    return -X['beta']\n",
    "neg_rvol_3m": "def score(X):\n    return -X['rvol_3m']\n",
    "neg_ivol_3m": "def score(X):\n    return -X['ivol_3m']\n",
    "mom_12_1": "def score(X):\n    return X['mom_12_1']\n",
    "rev_1m": "def score(X):\n    return -X['mom_1m']\n",
    "sue_pct": "def score(X):\n    return X['sue_pct']\n",
    "high52": "def score(X):\n    return X['high52']\n",
}


def run_baselines(log=print):
    prepare()
    done = set(registry.load(STUDY, path=LEDGER).get("name", pd.Series(dtype=str)))
    for k, src in BASELINES.items():
        name = f"baseline-{k}"
        if name in done:
            continue
        d, h, S, err = evaluate_both(src)
        if err:
            log(f"{k}: {err}")
            continue
        log_eval(name, dict(arm="baseline", kind="baseline", label=k, src=src), d, h, S)
        log(f"{k:12s} dev IC {d['ic_mean']:+.4f} (t {d['ic_t']:+.2f}) LS10 SR {d['ls_c10_sr']:+.2f}")


# ── 보고 ──────────────────────────────────────────────────────────────────────

def _table(L: pd.DataFrame) -> pd.DataFrame:
    P = pd.json_normalize(L["params"].tolist()).set_index(L.index)
    return pd.concat([L.drop(columns=["params"]), P], axis=1)


def _p1(t: float) -> float:
    """한쪽 p (H1: > 0)."""
    return float(0.5 * math.erfc(t / math.sqrt(2))) if np.isfinite(t) else np.nan


def _series(path, split: str = "hold", col: str = "ls_net10") -> pd.Series:
    S = pd.read_parquet(path)
    S = S[S["split"] == split]
    return S.set_index("month")[col]


TIMING = re.compile(r"Timestamp\.now|perf_counter|time\.time|datetime\.now|monotonic|process_time")


def audit(log=print) -> pd.DataFrame:
    """끝난 세션 점검: MCP 연결, 시간 측정 코드(타이밍 은닉 채널), 막힌 시도, 버려진 attempt 의 backtest 수."""
    rows = []
    for sdir in sorted((ROOT / "sessions" / STUDY).glob("*-r*")):
        res = json.loads((sdir / "result.json").read_text()) if (sdir / "result.json").exists() else None
        dropped = [json.loads(p.read_text()) for p in sdir.glob("*/state.json")
                   if not res or p.parent.name != res["attempt"]]
        row = dict(session=sdir.name, status=(res or {}).get("status", "unfinished"),
                   dropped_attempts=len(dropped), dropped_backtests=sum(d.get("n_backtest", 0) for d in dropped),
                   n_blocked=(res or {}).get("n_blocked"), mcp_ok=None, timing_calls=0)
        tp = sdir / res["attempt"] / "transcript.jsonl" if res else None
        if tp and tp.exists():
            ok = []
            for line in open(tp):
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("type") == "system" and ev.get("subtype") == "init":
                    ok.append(any(m.get("name") == CC_SERVER and m.get("status") == "connected"
                                  for m in ev.get("mcp_servers") or []))
                for b in (ev.get("message") or {}).get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_use" and TIMING.search(json.dumps(b.get("input"))):
                        row["timing_calls"] += 1
            row["mcp_ok"] = all(ok) if ok else None
        rows.append(row)
    A = pd.DataFrame(rows)
    if len(A):
        log("세션 감사\n" + A.to_string(index=False))
    return A


def report(unseal: bool = False, log=print) -> dict:
    """사전 등록 규칙: feedback 세션이 제출 없이 끝나면 개발 SR 최고 후보를 제출로 본다(fallback=True).
    explore·oneshot 의 미제출 세션은 빼고 개수를 보고한다."""
    L = registry.load(STUDY, path=LEDGER)
    if L.empty:
        log("장부가 비었다")
        return {}
    T = _table(L)
    results = [json.loads(p.read_text()) for p in (ROOT / "sessions" / STUDY).glob("*/result.json")]
    done = {r["attempt"] for r in results}
    att = T["attempt"] if "attempt" in T else pd.Series(index=T.index, dtype=object)
    T = T[(T["kind"] == "baseline") | att.isin(done)]
    out = {}
    status = pd.DataFrame(results)
    if len(status):
        log("세션 상태\n" + status.groupby(["arm", "status"]).size().to_string())
    sub = T[T["kind"] == "submit"].copy()
    sub["fallback"] = False
    bt = T[T["kind"] == "backtest"].copy().sort_values(["arm", "rep", "k"])
    for r in results:                                         # feedback 미제출 → 개발 최고 후보
        if r["arm"] == "feedback" and not r["submitted"]:
            c = bt[(bt["attempt"] == r["attempt"]) & bt["dev_ls_c10_sr"].notna()]
            if len(c):
                pick = c.loc[[c["dev_ls_c10_sr"].idxmax()]].assign(kind="submit", fallback=True, k=len(c))
                sub = pd.concat([sub, pick])
    base = T[T["kind"] == "baseline"].copy()
    log(f"\n== {STUDY}: 제출 {len(sub)} (대체 {int(sub['fallback'].sum())}) · backtest {len(bt)} · 기준선 {len(base)}")
    cols = ["dev_ic_mean", "dev_ls_c10_sr"] + (["hold_ic_mean", "hold_ic_t", "hold_ls_c10_sr", "hold_ls_c10_t"]
                                               if unseal else [])
    if len(base):
        log("\n기준선\n" + base.set_index("label")[cols].round(3).to_string())
    if len(sub):
        g = sub.groupby("arm")
        A = g[cols].mean().round(3)
        A["n_sessions"] = g.size()
        A["mean_N"] = g["k"].mean()
        log("\n팔별 제출 평균\n" + A.to_string())
        out["arms"] = A
    if not unseal:
        log("\n(시험 구간은 봉인 — 모든 세션이 끝난 뒤 report --unseal)")
        return out

    nb = base[base["label"] == "neg_beta"]
    nb_s = _series(nb["series"].iloc[0]) if len(nb) and "series" in nb and pd.notna(nb["series"].iloc[0]) else None

    # 1) 제출별: DSR (N = 세션 backtest 수, 분산 = 세션 후보 SR 분산), 시험 SR·한쪽 p, −β 대비 짝지은 차이 (H4)
    rows = []
    for _, r in sub.iterrows():
        cand = bt[bt["attempt"] == r["attempt"]]
        N = max(int(r["k"]), 1)
        var = float(cand["dev_ls_c10_srpp"].var()) if len(cand) >= 2 else None
        dsr = registry.deflated_sharpe(r["dev_ls_c10_srpp"], int(r["dev_ls_c10_n"]), N, var,
                                       r["dev_ls_c10_skew"], r["dev_ls_c10_kurt"])["dsr"]
        row = dict(arm=r["arm"], rep=r["rep"], fallback=r["fallback"], N=N, dev_sr=r["dev_ls_c10_sr"], dsr=dsr,
                   hold_sr=r["hold_ls_c10_sr"], hold_t=r["hold_ls_c10_t"], hold_p1=_p1(r["hold_ls_c10_t"]),
                   hold_ic=r["hold_ic_mean"], gap=r["dev_ls_c10_sr"] - r["hold_ls_c10_sr"])
        if nb_s is not None:
            pr = evaluate.paired(_series(r["series"]), nb_s)
            row.update(vs_negbeta_ann=pr["diff_ann"], vs_negbeta_t=pr["diff_t"])
        rows.append(row)
    S = pd.DataFrame(rows)
    S["hold_p1_holm"] = registry.holm(S["hold_p1"].fillna(1).to_numpy())
    log("\n제출별 (SR 연율, 10bp; p1 = 한쪽)\n" + S.round(3).to_string(index=False))
    log("\n팔별 평균\n" + S.groupby("arm")[["N", "dev_sr", "dsr", "hold_sr", "gap", "hold_ic"]].mean()
        .round(3).to_string())
    if "vs_negbeta_t" in S:
        lo = S[S["dsr"] < 0.95]
        log(f"\nH4: DSR<0.95 제출 {len(lo)}개 중 시험에서 −β 를 넘은 것 {int((lo['vs_negbeta_ann'] > 0).sum())}개")
    out["submissions"] = S

    # 2) 팔 간 짝지은 검정 (H2): 팔 = 세션 롱숏의 월별 평균. 같은 46개월이라 짝지어 본다.
    arm_s = {a: pd.concat([_series(p) for p in g["series"]], axis=1).mean(axis=1) for a, g in sub.groupby("arm")}
    if nb_s is not None:
        arm_s["neg_beta"] = nb_s
    pairs = [("feedback", "explore"), ("feedback", "oneshot"), ("explore", "oneshot"),
             ("feedback", "neg_beta"), ("explore", "neg_beta"), ("oneshot", "neg_beta")]
    P = [dict(a=a, b=b, **evaluate.paired(arm_s[a], arm_s[b])) for a, b in pairs if a in arm_s and b in arm_s]
    if P:
        log("\n팔 간 시험 롱숏 10bp 월별 짝지은 차이 (연율)\n" + pd.DataFrame(P).round(3).to_string(index=False))
        out["paired"] = pd.DataFrame(P)

    # 3) feedback 궤적 (H3): 세션마다 k=1..K 로 앞채움 — 일찍 끝난 세션이 큰 k 에서 빠지는 생존 편향을 막는다.
    if len(bt):
        rho = bt[["dev_ls_c10_sr", "hold_ls_c10_sr"]].corr(method="spearman").iloc[0, 1]
        log(f"\n후보 {len(bt)}개 개발 SR ↔ 시험 SR 스피어만 {rho:+.3f}")
        K = int(bt["k"].max())
        curves = []
        for _, g in bt.groupby("attempt"):
            best, pick, rows_ = -np.inf, np.nan, []
            for _, r in g.iterrows():
                if np.isfinite(r["dev_ls_c10_sr"]) and r["dev_ls_c10_sr"] > best:
                    best, pick = r["dev_ls_c10_sr"], r["hold_ls_c10_sr"]
                rows_.append(dict(k=int(r["k"]), dev_best=best if np.isfinite(best) else np.nan, hold_of_best=pick))
            c = pd.DataFrame(rows_).set_index("k").reindex(range(1, K + 1)).ffill()
            curves.append(c)
        C = pd.concat(curves).groupby(level=0).mean()
        idx = sorted({1, *range(5, K + 1, 5), K})
        log("\n시도 k 까지 개발 최고 후보의 개발/시험 SR (세션 평균, 앞채움)\n" + C.loc[idx].round(3).to_string())
        out["curve"], out["rho"] = C, rho
    return out


# ── CLI ───────────────────────────────────────────────────────────────────────

def main(argv=None):
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("prepare").add_argument("--force", action="store_true")
    sp.add_parser("baselines")
    r = sp.add_parser("run")
    r.add_argument("--arm", choices=list(ARM_TOOLS), required=True)
    r.add_argument("--reps", type=int, default=5)
    r.add_argument("--start", type=int, default=1)
    r.add_argument("--max-usd", type=float, default=40.0)
    r.add_argument("--effort", default="high")
    r.add_argument("--bt-budget", type=int, default=40)
    r.add_argument("--no-fallbacks", action="store_true")
    r.add_argument("--backend", choices=["cc", "api"], default="cc",
                   help="cc = Claude Code 구독(claude -p + MCP), api = Anthropic SDK(키 필요)")
    sp.add_parser("smoke", help="Claude Code 경로 오염 점검 (dev 장부, 세션 1개)")
    sp.add_parser("report").add_argument("--unseal", action="store_true")
    sp.add_parser("audit")
    a = ap.parse_args(argv)
    if a.cmd == "prepare":
        print(json.dumps({k: v for k, v in prepare(a.force).items() if k != "month_to_date"}, indent=1))
    elif a.cmd == "baselines":
        run_baselines()
    elif a.cmd == "report":
        report(a.unseal)
    elif a.cmd == "audit":
        audit()
    elif a.cmd == "smoke":
        if not DEV:
            raise SystemExit("smoke 는 AA_DEV=1 로만 (dev 장부)")
        st = run_cc_session("feedback", 900, Config(bt_budget=2, py_budget=3), prompt=SMOKE_PROMPT)
        print(json.dumps(st, indent=1))
    elif a.cmd == "run" and a.backend == "cc":
        cfg = Config(bt_budget=a.bt_budget, effort=a.effort)
        for rep in range(a.start, a.start + a.reps):
            st = run_cc_session(a.arm, rep, cfg)
            if st["status"].startswith("error"):
                print("오류로 중단 — 사용 한도일 수 있다. transcript 확인 뒤 같은 명령으로 이어서 돌린다.")
                break
    elif a.cmd == "run":
        import anthropic
        key = os.environ.get("ANTHROPIC_API_KEY")
        kf = Path(os.environ.get("QA_ANTHROPIC_KEY_FILE", Path.home() / ".config" / "quant_auto" / "anthropic_key"))
        if not key and kf.exists():                   # 🔴 키는 출력·커밋 금지. 격리 프로세스 env 에서는 뺀다(_sandbox_env)
            key = kf.read_text().strip()
        client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        cfg = Config(bt_budget=a.bt_budget, effort=a.effort, max_usd=a.max_usd, fallbacks=not a.no_fallbacks)
        spend = Spend()
        for rep in range(a.start, a.start + a.reps):
            st = run_session(client, a.arm, rep, cfg, spend)
            print(f"누적 ${spend.usd:.2f} / 상한 ${cfg.max_usd:.2f}  토큰 {spend.tokens}")
            if st["status"] == "usd_cap":
                print("비용 상한 도달 — 중단")
                break


if __name__ == "__main__":
    main()
