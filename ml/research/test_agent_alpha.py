"""agent_alpha 배관 점검 — API 호출 없이 가짜 클라이언트로.

ml/ 에서:  ../ml/headline-sentiment/.venv/bin/python -m pytest research/test_agent_alpha.py -q
데이터 분할(prepare)이 먼저 있어야 한다(없으면 만든다, 몇 초).
"""
from __future__ import annotations

import json
import os
from types import SimpleNamespace as NS

import pandas as pd
import pytest

from research import agent_alpha as aa
from research import agent_kernel as ak
from research import registry


@pytest.fixture(scope="module", autouse=True)
def data():
    aa.prepare()


@pytest.fixture()
def tmp_env(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(aa, "ROOT", tmp_path)
    monkeypatch.setattr(registry, "ledger_path", lambda: ledger)
    return tmp_path


# ── 정적 검사 ──

@pytest.mark.parametrize("src", [
    "open('/etc/passwd').read()",
    "import os\nos.listdir('.')",
    "import subprocess",
    "pd.read_parquet('x.parquet')",
    "X.to_csv('leak.csv')",
    "().__class__.__bases__",
    "getattr(pd, 'read_csv')",
    "__import__('os')",
    "import numpy as np\nnp.load('x.npy')",
    "from . import agent_alpha",
])
def test_check_code_blocks(src):
    assert ak.check_code(src) is not None


@pytest.mark.parametrize("src", [
    "import numpy as np\nX.groupby('month')['beta'].rank(pct=True).to_numpy()",
    "from sklearn.linear_model import Ridge\nRidge()",
    "X.describe().to_string()",
])
def test_check_code_allows(src):
    assert ak.check_code(src) is None


# ── 커널 ──

def test_kernel_persistent_blocked_and_restart():
    k = aa.Kernel(aa.kernel_snapshots(1))
    try:
        cols = k.run("list(X.columns)")["out"]
        assert "y_ex" not in cols and "'month'" not in cols                # 🔴 라벨·월 없음
        assert k.run("a = X['snapshot'].max()")["err"] is None
        assert k.run("int(a)")["out"].strip() == "7"
        assert k.run("open('x')")["err"].startswith("BLOCKED")
        assert k.run("pd.io.common.os.listdir('..')")["err"].startswith("BLOCKED")   # 리뷰가 찾은 우회
        assert k.run("pd.io.parquet.get_engine('auto').read")["err"].startswith("BLOCKED")
        assert k.run("import ctypes")["err"].startswith("BLOCKED")
        k.run("import numpy as np\nnp.show_config()")                    # fd 1 직접 출력도 프로토콜을 안 깬다
        assert k.run("1 + 1")["out"].strip() == "2"
        r = k.run("while True: pass", timeout=2)
        assert "RESTARTED" in r["err"]
        assert "NameError" in (k.run("a")["err"] or "")                  # 재시작 → 상태 사라짐
        assert k.run("len(X) > 0")["out"].strip() == "True"              # X 는 다시 올라옴
    finally:
        k.close()


# ── 채점: 한 달씩, 미래 차단 ──

def test_kernel_snapshots_cannot_link_labels():
    """🔴 리뷰 CRITICAL: 다음 달 exret_1m ≈ 이번 달 라벨. 스냅샷은 14개월 간격 + 스냅샷마다 새 id."""
    X = pd.read_parquet(aa.DATA / "dev_X.parquet")
    Y = pd.read_parquet(aa.DATA / "dev_y.parquet")
    nxt = X[["month", "id", "exret_1m"]].assign(month=lambda d: d["month"] - 1)
    M = Y.merge(nxt, on=["month", "id"])
    assert M["y_ex"].corr(M["exret_1m"]) > 0.9                               # 그래서 연속 월을 주면 안 된다
    S = aa.kernel_snapshots(7)
    assert "month" not in S.columns and S["snapshot"].nunique() == 8
    months = sorted(X["month"].unique())[::aa.SNAP_GAP]
    assert min(b - a for a, b in zip(months, months[1:])) >= 14           # 피처 최장 창 12개월보다 길다
    ids = S.groupby("snapshot")["id"].apply(set)
    assert all(not (ids[i] & ids[j]) for i in ids.index for j in ids.index if i < j)
    # 같은 스냅샷의 값은 원 데이터와 같은 분포 (순서만 섞임)
    assert sorted(S.loc[S["snapshot"] == 0, "beta"].dropna()) == sorted(X.loc[X["month"] == 0, "beta"].dropna())


def test_os_sandbox_blocks_repo_and_network(tmp_path):
    import subprocess
    tmp = aa._tmpdir()
    try:
        cmd = aa._sandbox_cmd(tmp, [])
        prof = cmd[2]
        code = (f"import socket\nfor p in [{str(aa.DATA / 'hold_y.parquet')!r}, {str(aa.ROOT)!r}]:\n"
                f"    try:\n        open(p, 'rb'); print('LEAK')\n    except Exception as e: print(type(e).__name__)\n"
                f"try:\n    socket.create_connection(('1.1.1.1', 80), timeout=3); print('LEAK')\n"
                f"except Exception as e: print(type(e).__name__)\n")
        r = subprocess.run(["sandbox-exec", "-f", prof, aa.PY, "-I", "-c", code], capture_output=True, text=True,
                           cwd=tmp, timeout=60)
        assert "LEAK" not in r.stdout and r.stdout.count("PermissionError") >= 2, r.stdout + r.stderr
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def test_sandbox_no_cross_process_channel():
    """🔴 리뷰 재확인 CRITICAL: 한 격리 프로세스가 공용 임시 폴더에 쓴 것을 다른 격리 프로세스가 읽으면 안 된다."""
    import subprocess
    a, b = aa._tmpdir(), aa._tmpdir()
    try:
        w = ("import tempfile, os\nfor d in ['/tmp', '/private/var/folders', tempfile.gettempdir(), os.path.dirname("
             f"{str(b)!r})]:\n    try:\n        open(os.path.join(d, 'aa_leak.txt'), 'w').write('x'); print('WROTE', d)\n"
             "    except Exception as e: print(type(e).__name__)\n")
        cmd = aa._sandbox_cmd(a, [])
        r = subprocess.run(["sandbox-exec", "-f", cmd[2], aa.PY, "-I", "-c", w], capture_output=True, text=True,
                           cwd=a, env=aa._sandbox_env(a), timeout=60)
        wrote = [l.split(" ", 1)[1] for l in r.stdout.splitlines() if l.startswith("WROTE")]
        assert all(str(a) in d or d.startswith(str(a)) for d in wrote), r.stdout   # 자기 폴더(TMPDIR)만
        rd = f"import os\ntry:\n    os.listdir({str(a)!r}); print('LEAK')\nexcept Exception as e: print(type(e).__name__)\n" \
             "try:\n    os.listdir('/tmp'); print('LEAK')\nexcept Exception as e: print(type(e).__name__)\n"
        cmd = aa._sandbox_cmd(b, [])
        r = subprocess.run(["sandbox-exec", "-f", cmd[2], aa.PY, "-I", "-c", rd], capture_output=True, text=True,
                           cwd=b, env=aa._sandbox_env(b), timeout=60)
        assert "LEAK" not in r.stdout and r.stdout.count("PermissionError") == 2, r.stdout + r.stderr
    finally:
        import shutil
        shutil.rmtree(a, ignore_errors=True)
        shutil.rmtree(b, ignore_errors=True)
        for d in ("/tmp",):
            try:
                os.remove(os.path.join(d, "aa_leak.txt"))
            except OSError:
                pass


def test_kernel_has_no_one_month_return_features():
    S = aa.kernel_snapshots(3)
    assert not set(aa.KERNEL_DROP) & set(S.columns)
    assert ak.check_code("np.lib.format.open_memmap('/tmp/x.npy', mode='w+')") is not None


def test_score_sees_one_month_only(tmp_path):
    src = "def score(X):\n    import pandas as pd\n    return pd.Series(float(len(X)), index=X.index) + X['beta'].rank()\n"
    pred, err = aa.score_source(src, "dev")
    assert err is None
    X = pd.read_parquet(aa.DATA / "dev_X.parquet")
    n = X.groupby("month").size()
    P = pred.merge(X[["month", "id", "beta"]], on=["month", "id"])
    P["base"] = P["pred"] - P.groupby("month")["beta"].rank()
    assert (P.groupby("month")["base"].first() == n.loc[P.groupby("month")["base"].first().index].astype(float)).all()


def test_score_has_no_month_column_or_label(tmp_path):
    _, err = aa.score_source("def score(X):\n    return X['month']\n", "dev")
    assert err and "KeyError" in err and 'File "/' not in err
    _, err = aa.score_source("def score(X):\n    return X['y_ex']\n", "dev")
    assert err and "KeyError" in err
    _, err = aa.score_source("raise ValueError('boom')\n", "dev")              # 모듈 수준 오류도 경로 없이
    assert err and "boom" in err and 'File "/' not in err


def test_degenerate_scores_rejected(tmp_path):
    p, _ = aa.score_source("def score(X):\n    return X['beta'] * 0\n", "dev")
    m, _, err = aa.metrics(p, "dev")
    assert m is None and "constant" in err


def test_split_no_overlap():
    meta = json.loads((aa.DATA / "meta.json").read_text())
    Xd, Xh = pd.read_parquet(aa.DATA / "dev_X.parquet"), pd.read_parquet(aa.DATA / "hold_X.parquet")
    assert Xd["month"].max() < Xh["month"].min()
    assert meta["dev_dates"][1] < meta["hold_start"] <= meta["hold_dates"][0]


# ── 가짜 클라이언트로 세션 한 번 ──

def _resp(*blocks, stop="tool_use"):
    usage = NS(input_tokens=1000, output_tokens=500, cache_creation_input_tokens=0, cache_read_input_tokens=0)
    return NS(content=list(blocks), stop_reason=stop, usage=usage,
              model_dump=lambda mode=None: {"content": [vars(b) for b in blocks], "stop_reason": stop})


def _tool(i, name, **inp):
    return NS(type="tool_use", id=f"t{i}", name=name, input=inp)


class FakeClient:
    def __init__(self, script):
        self.script, self.calls = list(script), []
        self.beta = NS(messages=NS(stream=self._stream))

    def _stream(self, **kw):
        self.calls.append(kw)
        r = self.script.pop(0)

        class Ctx:
            def __enter__(s):
                return NS(get_final_message=lambda: r)

            def __exit__(s, *a):
                return False
        return Ctx()


def test_feedback_session_hides_holdout(tmp_env):
    good = "def score(X):\n    return -X['beta']\n"
    script = [
        _resp(_tool(1, "python", code="X.shape")),
        _resp(_tool(2, "backtest", code=good, label="low beta"),
              _tool(3, "backtest", code="import os\ndef score(X):\n    return X['beta']\n", label="bad")),
        _resp(NS(type="text", text="thinking aloud"), stop="end_turn"),           # 제출 없이 멈춤 → 독촉
        _resp(_tool(4, "submit", code=good, rationale="low beta anomaly")),
    ]
    c = FakeClient(script)
    st = aa.run_session(c, "feedback", 1, aa.Config(bt_budget=3), aa.Spend(), log=lambda *_: None)
    assert st["status"] == "submitted" and st["n_backtest"] == 1 and st["n_blocked"] == 1 and st["n_python"] == 1
    # 에이전트에게 간 모든 tool_result 에 시험 구간 흔적이 없다
    results = [b for call in c.calls for m in call["messages"] if m["role"] == "user" and isinstance(m["content"], list)
               for b in m["content"] if b.get("type") == "tool_result"]
    sent = json.dumps(results)
    assert "hold" not in sent and "ic_mean" in sent
    assert all(call["model"] == "claude-opus-5-5" for call in c.calls)
    assert [t["name"] for t in c.calls[0]["tools"]] == ["python", "backtest", "submit"]
    L = registry.load(aa.STUDY)
    assert sorted(n.split("-")[-1] for n in L["name"]) == ["bt01", "submit"]
    assert "hold_ls_c10_sr" in L.columns and L["hold_ls_c10_sr"].notna().all()
    # report 는 기본으로 봉인
    out = aa.report(unseal=False, log=lambda *_: None)
    assert "submissions" not in out
    out = aa.report(unseal=True, log=lambda *_: None)
    assert len(out["submissions"]) == 1 and out["submissions"]["N"].iloc[0] == 1


def test_budget_and_oneshot_tools(tmp_env):
    good = "def score(X):\n    return -X['rvol_3m']\n"
    c = FakeClient([
        _resp(_tool(1, "backtest", code=good, label="a")),
        _resp(_tool(2, "backtest", code=good, label="b")),                       # 예산 1 → 거절
        _resp(_tool(3, "submit", code=good, rationale="r")),
    ])
    st = aa.run_session(c, "feedback", 2, aa.Config(bt_budget=1), aa.Spend(), log=lambda *_: None)
    assert st["n_backtest"] == 1 and st["status"] == "submitted"
    c2 = FakeClient([_resp(_tool(1, "python", code="1"), ), _resp(_tool(2, "submit", code=good, rationale="r"))])
    st2 = aa.run_session(c2, "oneshot", 1, aa.Config(), aa.Spend(), log=lambda *_: None)
    assert st2["n_python"] == 0 and st2["submitted"]
    assert [t["name"] for t in c2.calls[0]["tools"]] == ["submit"]


def test_truncated_and_after_submit_not_run(tmp_env):
    good = "def score(X):\n    return -X['beta']\n"
    c = FakeClient([
        _resp(_tool(1, "backtest", code=good, label="cut"), stop="max_tokens"),   # 잘린 응답 → 실행 안 함
        _resp(_tool(2, "submit", code=good, rationale="r"), _tool(3, "backtest", code=good, label="late")),
    ])
    st = aa.run_session(c, "feedback", 3, aa.Config(), aa.Spend(), log=lambda *_: None)
    assert st["n_backtest"] == 0 and st["submitted"]
    L = registry.load(aa.STUDY)
    assert list(L["name"].str.split("-").str[-1]) == ["submit"]


def test_fallback_and_report_paired(tmp_env):
    """feedback 미제출 → 개발 최고 후보가 제출로. 기준선과 짝지은 검정이 돈다."""
    aa.run_baselines(log=lambda *_: None)
    a, b = "def score(X):\n    return -X['beta']\n", "def score(X):\n    return X['mom_12_1']\n"
    c = FakeClient([_resp(_tool(1, "backtest", code=a, label="a")), _resp(_tool(2, "backtest", code=b, label="b"))]
                   + [_resp(NS(type="text", text="..."), stop="end_turn")] * 4)
    st = aa.run_session(c, "feedback", 4, aa.Config(), aa.Spend(), log=lambda *_: None)
    assert st["status"] == "no_submit"
    c2 = FakeClient([_resp(_tool(1, "submit", code=b, rationale="r"))])
    aa.run_session(c2, "oneshot", 1, aa.Config(), aa.Spend(), log=lambda *_: None)
    out = aa.report(unseal=True, log=lambda *_: None)
    S = out["submissions"]
    fb = S[S["arm"] == "feedback"].iloc[0]
    assert fb["fallback"] and fb["N"] == 2
    assert {"feedback", "oneshot"} <= set(out["paired"]["a"]) | set(out["paired"]["b"])
    assert "vs_negbeta_t" in S and out["curve"].index.max() == 2


def test_usd_cap_stops(tmp_env):
    c = FakeClient([_resp(_tool(1, "python", code="1"))] * 5)
    sp = aa.Spend(usd=100.0)
    st = aa.run_session(c, "explore", 1, aa.Config(max_usd=1.0), sp, log=lambda *_: None)
    assert st["status"] == "usd_cap" and not c.calls


# ── MCP 서버 (Claude Code 러너의 도구) ──

def test_mcp_server_protocol(tmp_env, monkeypatch):
    tmp_path = tmp_env
    # 자식 서버는 AA_DEV=1 로 떠서 study 가 dev-agent-alpha 다. 부모(pytest)는 AA_DEV 없이 돌면 agent-alpha 라
    # 세션 경로·장부 study 가 어긋났다 — 부모도 자식과 같은 이름을 쓰게 맞춘다.
    monkeypatch.setattr(aa, "STUDY", "dev-agent-alpha")
    import subprocess
    import sys
    env = {**os.environ, "AA_ROOT": str(tmp_path), "AA_LEDGER": str(tmp_path / "ledger.jsonl"), "AA_DEV": "1"}
    p = subprocess.Popen([sys.executable, str(aa.HERE / "agent_alpha_mcp.py"), "feedback", "1", "T0",
                          json.dumps({"bt_budget": 1, "py_budget": 2})], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)

    def rpc(i, method, params=None):
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params or {}}) + "\n")
        p.stdin.flush()
        return json.loads(p.stdout.readline())

    try:
        assert rpc(1, "initialize", {"protocolVersion": "2025-06-18"})["result"]["capabilities"] == {"tools": {}}
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        names = [t["name"] for t in rpc(2, "tools/list")["result"]["tools"]]
        assert names == ["python", "backtest", "submit"]
        r = rpc(3, "tools/call", {"name": "python", "arguments": {"code": "X.shape[1]"}})["result"]
        assert not r["isError"] and r["content"][0]["text"].strip() == str(2 + len(aa.FEATURES) - len(aa.KERNEL_DROP))
        good = "def score(X):\n    return -X['beta']\n"
        r = rpc(4, "tools/call", {"name": "backtest", "arguments": {"code": good, "label": "b"}})["result"]
        assert not r["isError"] and "hold" not in r["content"][0]["text"]
        r = rpc(5, "tools/call", {"name": "backtest", "arguments": {"code": good, "label": "b2"}})["result"]
        assert r["isError"] and "budget" in r["content"][0]["text"]
        r = rpc(6, "tools/call", {"name": "submit", "arguments": {"code": good, "rationale": "r"}})["result"]
        assert not r["isError"]
        assert "error" in rpc(7, "nope")
    finally:
        p.stdin.close()
        p.wait(timeout=30)
    st = json.loads((tmp_path / "sessions" / aa.STUDY / "feedback-r1" / "T0" / "state.json").read_text())
    assert st["submitted"] and st["n_backtest"] == 1 and st["n_python"] == 1
    L = registry.load(aa.STUDY, path=tmp_path / "ledger.jsonl")
    assert len(L) == 2 and L["hold_ls_c10_sr"].notna().all()
    # 같은 attempt 로 다시 열면 상태를 이어받는다 (--resume)
    s2 = aa.Session("feedback", 1, aa.Config(), attempt="T0", log=lambda *_: None)
    try:
        assert s2.st["submitted"] and s2.call("python", {"code": "1"})[1]
    finally:
        s2.close()


def test_cc_command_shape(tmp_env):
    sess = aa.Session("explore", 1, aa.Config(), attempt="T1", log=lambda *_: None)
    sess.close()
    cfgp = aa._mcp_config(sess, aa.Config())
    cmd = aa._cc_cmd("task", cfgp, aa.Config(), "00000000-0000-0000-0000-000000000000", resume=False)
    i = cmd.index("--tools")
    assert cmd[i + 1] == "" and "--strict-mcp-config" in cmd and cmd[cmd.index("--setting-sources") + 1] == ""
    assert cmd[cmd.index("--model") + 1] == "claude-opus-5-5" and cmd[cmd.index("--system-prompt") + 1] == aa.SYSTEM
    srv = json.loads(cfgp.read_text())["mcpServers"]["aa"]
    assert srv["args"][1:4] == ["explore", "1", "T1"]
    assert "ANTHROPIC_API_KEY" not in aa._cc_env() and aa._cc_env()["DISABLE_OMC"] == "1"
