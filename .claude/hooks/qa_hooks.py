#!/usr/bin/env python3
"""quant_auto 의 Claude Code 훅 — `.claude/settings.json` 이 부른다.

  pre-edit   Edit/Write 전: 별도 저장소(personal/)·운영 클론·비밀값 파일 쓰기를 막는다.
  pre-bash   Bash 전: 명령을 토큰으로 나누고 `cd`·`git -C` 대상 디렉터리를 따라가며
             · 운영 클론에는 허용 목록(읽기 git + `pull --ff-only`)만, 파일 쓰기 명령은 막는다
             · main 직접 커밋·main 으로 push·main 위 merge 를 막는다
             · 사전등록 연구(ml/)를 커밋 안 된 .py 수정이 있는 채로 실행하면 경고한다
  post-edit  Edit/Write 뒤: 셸은 bash -n (+ .automation 은 check_prompts), 파이썬은 문법 검사.

막을 때는 exit 2 + stderr(Claude 가 이유를 본다). 경고는 exit 0 + additionalContext.
오탐이면 명령 앞에 `QA_HOOKS_ALLOW=1` 을 붙여 그 한 번만 pre-bash 검사를 건너뛴다(이유를 사용자에게 말할 것).
훅 자체가 고장 나면 작업을 막지 않는다(예외는 삼키고 exit 0).
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
PROD = Path.home() / "orca" / "projects" / "quant_auto"
PROD_OK_WRITE = PROD / ".automation" / "logs"   # .skip-YYMMDD 등 운영 문서에 있는 조작


def block(msg: str) -> None:
    print(msg, file=sys.stderr)
    sys.exit(2)


def warn(event: str, msg: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": msg}},
                     ensure_ascii=False))
    sys.exit(0)


def _git(*args: str, cwd: Path = ROOT) -> str:
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return ""


def _inside(p: Path, base: Path) -> bool:
    try:
        p.resolve().relative_to(base.resolve())
        return True
    except (ValueError, OSError):
        return False


def _path(raw: str, cwd: Path) -> Path:
    raw = os.path.expandvars(os.path.expanduser(raw))
    p = Path(raw)
    return p if p.is_absolute() else cwd / p


def _in_prod(p: Path) -> bool:
    return PROD.exists() and _inside(p, PROD)


# ── Edit/Write 전 ───────────────────────────────────────────────────────────
def pre_edit(data: dict) -> None:
    ti = data.get("tool_input") or {}
    raw = ti.get("file_path") or ti.get("notebook_path")
    if not raw:
        return
    cwd = Path(data.get("cwd") or ROOT)
    p = _path(raw, cwd)
    name = p.name

    if _in_prod(p):
        block(f"운영 클론({PROD})은 launchd 가 도는 곳이라 직접 고치지 않는다. 개발 클론에서 고쳐 PR → 병합 → /deploy.")
    for base in {ROOT, cwd}:
        # 진짜 personal/ 은 자체 git 을 가진 저장소다(운영 클론). 개발 클론·worktree 의 personal/ 은 git 없는
        # 시험용 사본이라 막지 않는다 — 시장봇 시험 실행이 여기서 막혔다(2026-12-22).
        if _inside(p, base / "personal") and (base / "personal" / ".git").exists():
            block("personal/ 은 자체 git 을 가진 별도 저장소다(브리핑·체결 기록). 이 작업에서 고치지 않는다. "
                  "정말 필요하면 사용자에게 먼저 묻는다.")
    if name.startswith(".env") or name.endswith(".env") or name == "senders.json" or name.endswith((".key", ".pem")):
        block(f"{name} 는 비밀값·개인정보 파일이다. Claude 가 쓰지 않는다 — 사용자가 직접 고친다.")
    for base in {ROOT, cwd}:
        if _inside(p, base / "wiki" / "advice"):
            warn("PreToolUse", "wiki/advice/ 는 실명·연락처가 든 비공개 자문 노트다(gitignore). 사용자가 요청한 수정인지 확인하고, "
                 "내용을 커밋·PR·외부로 옮기지 않는다.")


# ── Bash 명령 나누기 ────────────────────────────────────────────────────────
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
_SEPS = {"&&", "||", ";", "|", "&", "\n", "(", ")", ";;", "|&"}
_REDIR = {">", ">>", "&>", ">|", "&>>", "1>", "2>"}


def _strip_heredocs(cmd: str) -> str:
    """heredoc 본문은 명령이 아니라 데이터다 — 지운다."""
    out, lines, i = [], cmd.split("\n"), 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        tags = [m.group(2) for m in _HEREDOC.finditer(line)]
        i += 1
        for tag in tags:
            while i < len(lines) and lines[i].strip() != tag:
                i += 1
            i += 1
    return "\n".join(out)


def _segments(cmd: str) -> list[list[str]]:
    cmd = _strip_heredocs(cmd.replace("\\\n", " "))
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=";&|()<>")
    lex.whitespace = " \t\r"          # 줄바꿈은 구분자로 남긴다
    lex.whitespace_split = True
    lex.commenters = "#"
    segs, cur = [], []
    for tok in lex:
        if tok in _SEPS:
            if cur:
                segs.append(cur)
            cur = []
        else:
            cur.append(tok)
    if cur:
        segs.append(cur)
    return segs


_ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_GIT_OPT_ARG = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
_PROD_GIT_OK = {"status", "log", "diff", "show", "fetch", "rev-list", "rev-parse", "remote", "describe",
                "ls-files", "shortlog", "blame", "grep", "reflog", "cat-file", "for-each-ref"}
_WRITE_CMDS = {"cp", "mv", "rm", "tee", "touch", "chmod", "chown", "ln", "rsync", "install", "truncate", "rmdir", "mkdir", "unlink"}


def _parse_git(args: list[str], cwd: Path) -> tuple[Path, str, list[str]]:
    """git 전역 옵션을 넘기고 (대상 디렉터리, 하위 명령, 나머지)."""
    i, where = 0, cwd
    while i < len(args):
        a = args[i]
        if a == "-C" and i + 1 < len(args):
            where = _path(args[i + 1], where)
            i += 2
        elif a in _GIT_OPT_ARG and i + 1 < len(args):
            i += 2
        elif a.startswith("-"):
            i += 1
        else:
            return where, a, args[i + 1:]
    return where, "", []


def pre_bash(data: dict) -> None:
    cmd = (data.get("tool_input") or {}).get("command") or ""
    if re.search(r"(^|[\s;&|])QA_HOOKS_ALLOW=1\b", cmd):
        return
    cwd = Path(data.get("cwd") or ROOT)
    try:
        segs = _segments(cmd)
    except ValueError:      # 따옴표 짝이 안 맞는 등 — 판단 불가, 막지 않는다
        return

    new_branch: dict[str, str] = {}      # 이 명령 안에서 만든 브랜치 (저장소 최상위 → 이름)
    study_runs: list[tuple[Path, str]] = []

    for seg in segs:
        while seg and _ENV_ASSIGN.match(seg[0]):
            seg = seg[1:]
        while seg and seg[0] in {"command", "builtin", "exec", "time", "nohup", "env", "sudo"}:
            seg = seg[1:]
        if not seg:
            continue
        head, args = seg[0], seg[1:]

        if head in {"cd", "pushd"}:
            target = next((a for a in args if not a.startswith("-")), "~")
            cwd = _path(target, cwd)
            continue

        # 리다이렉트로 운영 클론에 쓰기
        for i, t in enumerate(seg[:-1]):
            if t in _REDIR or (t.endswith(">") and t.rstrip(">").isdigit()):
                dst = _path(seg[i + 1], cwd)
                if _in_prod(dst) and not _inside(dst, PROD_OK_WRITE):
                    block(f"운영 클론 파일에 쓰려 한다({dst}). 개발 클론에서 고쳐 PR → /deploy.")

        if head == "git" or head.endswith("/git"):
            where, sub, rest = _parse_git(args, cwd)
            if _in_prod(where):
                ok = sub in _PROD_GIT_OK or (sub == "pull" and "--ff-only" in rest) \
                    or (sub == "branch" and not [r for r in rest if not r.startswith("-")]) \
                    or (sub == "stash" and rest[:1] == ["list"])
                if not ok:
                    block(f"운영 클론에서는 읽기 git 과 `git pull --ff-only` 만 한다(/deploy). `git {sub}` 는 개발 클론에서.")
                continue
            top = _git("rev-parse", "--show-toplevel", cwd=where) if where.exists() else ""
            if sub in {"switch", "checkout"} and any(r in {"-c", "-b", "-C", "-B"} for r in rest):
                name = next((r for r in rest if not r.startswith("-")), "")
                new_branch[top] = name
                continue
            branch = new_branch.get(top) or (_git("rev-parse", "--abbrev-ref", "HEAD", cwd=where) if top else "")
            if sub == "commit" and branch == "main":
                block("main 에 직접 커밋하지 않는다. 먼저 `git switch -c feat/…`(또는 fix/·docs/·chore/) 로 브랜치를 만든다.")
            if sub == "merge" and branch == "main" and "--abort" not in rest:
                block("main 위에서 merge 하지 않는다. 병합은 GitHub PR 로.")
            if sub == "push":
                pos = [r for r in rest if not r.startswith("-")]
                if any(r == "main" or r.endswith(":main") or r.endswith(":refs/heads/main") for r in pos[1:]) \
                        or (len(pos) <= 1 and branch == "main"):
                    block("main 으로 직접 push 하지 않는다. 기능 브랜치를 push 하고 PR 을 연다.")
            continue

        base = Path(head).name
        if base in _WRITE_CMDS or (base == "sed" and any(a == "-i" or a.startswith("-i") for a in args)) \
                or (base == "perl" and any(a.startswith("-i") or a.startswith("-pi") for a in args)):
            paths = [a for a in args if not a.startswith("-")]
            if base in {"cp", "mv", "rsync", "ln", "install"}:
                paths = paths[-1:]
            for a in paths:
                p = _path(a, cwd)
                if _in_prod(p) and not _inside(p, PROD_OK_WRITE):
                    block(f"운영 클론 파일을 바꾸려 한다({p}). 개발 클론에서 고쳐 PR → /deploy.")

        # 사전등록 연구 실행: python … -m kr.xxx / research.xxx / pead.xxx
        if "python" in base:
            for i, a in enumerate(args[:-1]):
                if a == "-m" and re.match(r"^(research|kr|pead)\.[A-Za-z_]\w*$", args[i + 1]):
                    tail = args[i + 2:]
                    if not ({"fetch", "--help", "-h"} & set(tail)) and "pytest" not in args[i + 1] \
                            and not any("dev" in t for t in tail):
                        study_runs.append((cwd, args[i + 1]))

    for where, mod in study_runs:
        top = _git("rev-parse", "--show-toplevel", cwd=where) if where.exists() else ""
        if not top:
            continue
        st = _git("status", "--porcelain", "--", "ml/", cwd=Path(top))
        dirty = [ln[3:] for ln in st.splitlines() if ln[3:].endswith(".py")]
        if dirty:
            shown = ", ".join(dirty[:5]) + (" …" if len(dirty) > 5 else "")
            warn("PreToolUse",
                 f"[사전등록] `-m {mod}` 를 커밋 안 된 ml/ 파이썬 수정({shown})이 있는 채로 실행한다. 판정용(전체 구간·결과를 보는) "
                 "실행이면 멈추고 설계·코드를 먼저 커밋하라(메시지 끝 `(결과 보기 전)`). 개발·배관 점검용이면 결과를 판정에 쓰지 말고 "
                 "장부(registry.log) name 에 dev 를 붙여라.")


# ── Edit/Write 뒤 ───────────────────────────────────────────────────────────
def _run(argv: list[str]) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired:
        return None


def post_edit(data: dict) -> None:
    raw = (data.get("tool_input") or {}).get("file_path")
    if not raw:
        return
    p = _path(raw, Path(data.get("cwd") or ROOT))
    if not p.exists():
        return
    errs: list[str] = []
    if p.suffix == ".sh":
        r = _run(["bash", "-n", str(p)])
        if r is None:
            errs.append("bash -n 시간 초과 — 손으로 확인할 것")
        elif r.returncode:
            errs.append(f"bash -n 실패:\n{r.stderr.strip()}")
        checker = ROOT / ".automation" / "check_prompts.py"
        if ".automation" in p.parts and checker.exists():
            r = _run([sys.executable, str(checker), str(p)])
            if r is None:
                errs.append("check_prompts 시간 초과 — 손으로 돌릴 것")
            elif r.returncode:
                errs.append(f"check_prompts 실패 (PROMPT=\"…\" 안의 큰따옴표가 문자열을 끊는다):\n{(r.stdout + r.stderr).strip()}")
    elif p.suffix == ".py":
        r = _run([sys.executable, "-c",
                  "import ast,sys; ast.parse(open(sys.argv[1], encoding='utf-8').read(), sys.argv[1])", str(p)])
        if r is not None and r.returncode:
            errs.append("파이썬 문법 오류:\n" + "\n".join(r.stderr.strip().splitlines()[-4:]))
    if errs:
        block(f"{p.name} 검사 실패 — 고쳐야 한다.\n" + "\n".join(errs))


def main() -> None:
    # 운영 클론에서 시작된 세션 = 아침 체인의 `claude -p`(브리핑·다이제스트를 personal/ 에 쓴다).
    # 이 훅은 개발 세션용이다 — 거기서는 아무것도 하지 않는다. 체인 쪽 제한은 Seatbelt 샌드박스가 맡는다.
    if PROD.exists() and _inside(ROOT, PROD):
        return
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    fn = {"pre-edit": pre_edit, "pre-bash": pre_bash, "post-edit": post_edit}.get(mode)
    if fn:
        fn(data)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # 훅 고장이 작업을 막지 않게 — 대신 알린다
        print(f"qa_hooks: 내부 오류로 검사를 건너뜀 ({type(e).__name__}: {e}) — main 커밋·운영 클론 보호가 이번엔 꺼져 있다",
              file=sys.stderr)
        sys.exit(0)
