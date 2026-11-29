#!/usr/bin/env python3
"""agent_alpha 의 자식 프로세스 — 에이전트 코드를 실행하는 곳. 저장소 코드를 import 하지 않는다.

두 가지 모드:
  repl  <features.parquet>              stdin 으로 JSON 한 줄 {"code": ...} 를 받아 지속 전역에서 실행,
                                        stdout 으로 JSON 한 줄 {"out": ..., "err": ...} 을 돌려준다.
                                        전역에 `X` (월×종목 피처 표, 라벨 없음) 를 미리 올린다.
  score <features.parquet> <src.py> <out.parquet>
                                        src 의 `score(X_m)` 를 **한 달씩** 호출 — 다른 달 행을 볼 수 없다.

🔴 이 프로세스에는 라벨이 없다. 라벨은 부모(agent_alpha)만 갖고 있다. 시험 구간(holdout) 피처는
   score 모드에서 부모가 따로 넘길 때만 읽힌다 — repl 에는 개발 구간 피처 파일 경로만 간다.
🔴 check_code 는 보안 경계가 아니라 감사 장치다: 파일·네트워크·내부 속성 접근을 정적으로 막고,
   막힌 시도도 부모가 장부에 남긴다. 우회 가능한 파이썬 샌드박스라는 점은 STUDIES.md 에 적었다.
"""
from __future__ import annotations

import ast
import builtins
import contextlib
import io
import json
import re
import sys
import traceback
import warnings

ALLOWED_MODULES = {"numpy", "pandas", "scipy", "sklearn", "math", "statistics", "itertools",
                   "collections", "functools", "lightgbm", "warnings"}
BANNED_NAMES = {"open", "exec", "eval", "compile", "__import__", "globals", "locals", "vars", "input",
                "breakpoint", "getattr", "setattr", "delattr", "memoryview", "exit", "quit", "help"}
BANNED_ATTR = re.compile(r"^(_.*|read|read_\w+|to_(csv|parquet|pickle|feather|hdf|sql|excel|json|clipboard|stata|html|"
                         r"latex|xml|orc|markdown)|load|loads|save|savez\w*|savetxt|loadtxt|fromfile|tofile|"
                         r"genfromtxt|memmap|system|popen|DataReader|os|sys|io|common|path|subprocess|builtins|"
                         r"modules|glob|shutil|pathlib|Path|parquet|pickle|compat|get_engine|socket|ctypes|open_memmap|dump|dumps|lib|"
                         r"tempfile|mmap)$")
MAX_OUT = 6000


def check_code(src: str) -> str | None:
    """허용되지 않는 구문이면 이유(문자열), 아니면 None."""
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return f"SyntaxError: {e}"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] not in ALLOWED_MODULES:
                    return f"import of '{a.name}' is not allowed (allowed: {sorted(ALLOWED_MODULES)})"
        elif isinstance(node, ast.ImportFrom):
            if node.level or (node.module or "").split(".")[0] not in ALLOWED_MODULES:
                return f"import from '{node.module}' is not allowed"
        elif isinstance(node, ast.Name) and node.id in BANNED_NAMES:
            return f"name '{node.id}' is not allowed"
        elif isinstance(node, ast.Attribute) and BANNED_ATTR.match(node.attr):
            return f"attribute '.{node.attr}' is not allowed (no file/network I/O or dunder access)"
    return None


def _safe_builtins() -> dict:
    b = {k: v for k, v in vars(builtins).items() if k not in BANNED_NAMES}
    real_import = builtins.__import__

    def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level or name.split(".")[0] not in ALLOWED_MODULES:
            raise ImportError(f"import of '{name}' is not allowed")
        return real_import(name, globals, locals, fromlist, level)

    b["__import__"] = guarded_import
    return b


def _fresh_globals() -> dict:
    import numpy as np
    import pandas as pd
    return {"__builtins__": _safe_builtins(), "__name__": "agent", "np": np, "pd": pd}


def _truncate(s: str) -> str:
    return s if len(s) <= MAX_OUT else s[:MAX_OUT // 2] + f"\n... [{len(s) - MAX_OUT} chars truncated] ...\n" + s[-MAX_OUT // 2:]


def run_cell(src: str, G: dict) -> dict:
    """노트북처럼: 마지막 문장이 식이면 그 값을 출력한다."""
    why = check_code(src)
    if why:
        return {"out": "", "err": f"BLOCKED: {why}"}
    buf = io.StringIO()
    err = None
    try:
        tree = ast.parse(src)
        last = tree.body[-1] if tree.body and isinstance(tree.body[-1], ast.Expr) else None
        if last is not None:
            tree.body = tree.body[:-1]
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf), warnings.catch_warnings():
            warnings.simplefilter("ignore")
            exec(compile(tree, "<cell>", "exec"), G)
            if last is not None:
                v = eval(compile(ast.Expression(last.value), "<cell>", "eval"), G)
                if v is not None:
                    print(repr(v))
    except Exception:
        tb = traceback.format_exc().splitlines()
        err = "\n".join([l for l in tb if 'File "/' not in l][-12:])   # 경로는 숨긴다
    return {"out": _truncate(buf.getvalue()), "err": _truncate(err) if err else None}


def repl(feat_path: str):
    import os
    import pandas as pd
    # 프로토콜은 복제한 fd 로만 쓴다 — C 확장이 fd 1 에 직접 찍는 출력이 한 줄 JSON 을 깨지 않게.
    proto = os.fdopen(os.dup(1), "w")
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 1)
    sys.stdout = open(os.devnull, "w")
    G = _fresh_globals()
    G["X"] = pd.read_parquet(feat_path)
    proto.write(json.dumps({"ready": True}) + "\n")
    proto.flush()
    for line in sys.stdin:
        req = json.loads(line)
        res = run_cell(req["code"], G)
        proto.write(json.dumps(res) + "\n")
        proto.flush()


def _clean_tb(limit: int = 8) -> str:
    tb = traceback.format_exc().splitlines()
    return "\n".join([l for l in tb if 'File "/' not in l][-limit:])   # 경로는 숨긴다


def score(feat_path: str, src_path: str, out_path: str):
    """score(X_m) 를 달마다 따로 호출해 (month, id, pred) 를 쓴다. 실패는 stderr + 종료코드 2."""
    import numpy as np
    import pandas as pd
    src = open(src_path).read()
    why = check_code(src)
    if why:
        print(f"BLOCKED: {why}", file=sys.stderr)
        sys.exit(2)
    G = _fresh_globals()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            exec(compile(src, "<signal>", "exec"), G)
    except Exception:
        print("signal source raised while loading:\n" + _clean_tb(), file=sys.stderr)
        sys.exit(2)
    fn = G.get("score")
    if not callable(fn):
        print("source must define a function `score(X)`", file=sys.stderr)
        sys.exit(2)
    F = pd.read_parquet(feat_path)
    feats = [c for c in F.columns if c not in ("month", "id")]
    out = []
    for m, Xm in F.groupby("month", sort=True):
        Xm = Xm.set_index("id")[feats].copy()
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                s = fn(Xm)
        except Exception:
            print("score() raised on a month cross-section:\n" + _clean_tb(6), file=sys.stderr)
            sys.exit(2)
        s = pd.Series(s)
        if not s.index.isin(Xm.index).all() or len(s) == 0:
            if len(s) == len(Xm):
                s = pd.Series(np.asarray(s, float), index=Xm.index)
            else:
                print("score(X) must return a Series indexed like X (or an array of len(X))", file=sys.stderr)
                sys.exit(2)
        s = pd.to_numeric(s, errors="coerce").replace([np.inf, -np.inf], np.nan)
        out.append(pd.DataFrame({"month": m, "id": s.index, "pred": s.values}))
    pd.concat(out, ignore_index=True).to_parquet(out_path)


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "repl":
        repl(sys.argv[2])
    elif mode == "score":
        score(sys.argv[2], sys.argv[3], sys.argv[4])
    else:
        raise SystemExit(f"unknown mode {mode}")
