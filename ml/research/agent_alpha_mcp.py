#!/usr/bin/env python3
"""agent_alpha 의 MCP 서버 (stdio, JSON-RPC 2.0 한 줄씩) — Claude Code(`claude -p`)가 에이전트일 때의 도구.

실행은 agent_alpha.run_cc_session 이 --mcp-config 로 띄운다:
  python agent_alpha_mcp.py <arm> <rep> <attempt> '<{"bt_budget":40,"py_budget":60}>'

도구 = 그 팔의 ARM_TOOLS (python · backtest · submit). 상태·장부·봉인·격리는 agent_alpha.Session 이 맡는다 —
API 러너와 같은 코드. 🔴 stdout 은 프로토콜 전용이다. 로그는 stderr 로.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from research import agent_alpha as aa  # noqa: E402

PROTOCOL = "2025-06-18"


def _log(*a):
    print(*a, file=sys.stderr, flush=True)


def tool_list(arm: str) -> list[dict]:
    return [{"name": d["name"], "description": d["description"], "inputSchema": d["input_schema"]}
            for d in (aa.TOOL_DEFS[n] for n in aa.ARM_TOOLS[arm])]


def handle(req: dict, sess: aa.Session) -> dict | None:
    """요청 하나 → 응답(알림이면 None)."""
    mid, method, params = req.get("id"), req.get("method"), req.get("params") or {}
    if mid is None:                                    # notifications/*
        return None
    if method == "initialize":
        res = {"protocolVersion": params.get("protocolVersion", PROTOCOL), "capabilities": {"tools": {}},
               "serverInfo": {"name": "agent-alpha", "version": "1"}}
    elif method == "tools/list":
        res = {"tools": tool_list(sess.arm)}
    elif method == "tools/call":
        try:
            text, is_err = sess.call(params.get("name"), params.get("arguments") or {})
        except Exception as e:                          # 서버가 죽으면 세션이 엉킨다 — 오류로 돌려준다
            _log(f"tool error: {type(e).__name__}: {e}")
            text, is_err = f"internal error while running the tool ({type(e).__name__})", True
        res = {"content": [{"type": "text", "text": text}], "isError": bool(is_err)}
    elif method == "ping":
        res = {}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": res}


def main(argv=None):
    argv = argv or sys.argv[1:]
    arm, rep, attempt, cfg = argv[0], int(argv[1]), argv[2], json.loads(argv[3])
    sess = aa.Session(arm, rep, aa.Config(**cfg), attempt=attempt, log=_log)
    out = sys.stdout
    try:
        for line in sys.stdin:
            if not line.strip():
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError:
                out.write(json.dumps({"jsonrpc": "2.0", "id": None,
                                      "error": {"code": -32700, "message": "parse error"}}) + "\n")
                out.flush()
                continue
            resp = handle(req, sess)
            if resp is not None:
                out.write(json.dumps(resp) + "\n")
                out.flush()
    finally:
        sess.close()


if __name__ == "__main__":
    main()
