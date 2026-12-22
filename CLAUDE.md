# quant_auto — Claude 작업 안내

매일 아침 뉴스레터·시장 데이터 → **오늘의 결론** → Slack 으로 보내는 파이프라인(`.automation/`)과,
그 위에서 하는 사전등록 연구(`ml/`)를 담은 개인 저장소. 개요는 `README.md`, 운영 전부는 `docs/OPERATIONS.md`,
스크립트별 설계 근거는 `.automation/NOTES.md`. 여기에는 **작업할 때 지킬 것**만 적는다.

> **범위:** 개발 세션용이다. 아침 체인이 운영 클론에서 부르는 `claude -p`(다이제스트·오늘의 결론을 `personal/` 에 쓰는 일)에는
> 해당하지 않는다 — 그때는 프롬프트의 지시를 따른다.

## 클론 두 개 — 헷갈리면 사고

| 클론 | 경로 | |
|---|---|---|
| 개발 | `~/orca/quant_auto` (여기) | 모든 수정. 동시 작업은 `.claude/worktrees/` |
| 운영 | `~/orca/projects/quant_auto` | launchd 가 돈다. **`git pull --ff-only` 말고는 손대지 않는다** |

배포 = PR 을 `main` 에 병합 → 운영 클론에서 `git pull --ff-only` (`/deploy`). 운영 클론의 `macro-calendar.json`
로컬 수정은 정상이다. 머지만 하고 pull 을 빠뜨리면 체인은 옛 코드로 돈다.

## 건드리지 않는 것

- `personal/` — 운영 클론의 것은 자체 git 을 가진 별도 저장소(브리핑·뉴스레터·페이퍼·체결 기록). 이 레포에 넣지 않는다. 읽기는 된다. 개발 클론·worktree 의 `personal/` 은 git 없는 시험용 사본이라 시험 실행이 써도 된다(끝나면 지운다).
- `wiki/advice/`, `.automation/senders.json` — 실명·연락처가 있는 비공개 자료(gitignore). 내용을 커밋·PR·외부로 옮기지 않는다.
- 비밀값: `.automation/*.env`, 키체인 항목, `~/.config/quant_auto/`(DART 키·SEC UA). 값을 읽어 출력하지 않는다.
- 이 저장소는 **공개**다. 커밋에 맥 사용자 이름이 박힌 절대 경로를 넣지 않는다(`$HOME`·상대 경로).

## 파이썬은 영역마다 다르다

| 영역 | 인터프리터 | 검증 |
|---|---|---|
| `.automation/` | `.automation/.venv/bin/python` | `python3 .automation/check_prompts.py` · `bash -n <sh>` · `bash .automation/lib/test_claude_sandbox.sh` |
| `ml/` (research·kr·pead) | `ml/headline-sentiment/.venv/bin/python` (torch·lightgbm·arch) | `cd ml && headline-sentiment/.venv/bin/python -m pytest -q research/test_research.py kr/test_kr.py` (에이전트 알파는 `research/test_agent_alpha.py`, ~2분) |
| `tools/api/` | `uv` | `cd tools/api && uv run ruff check . && uv run pytest` (Postgres 필요, CI 가 돈다) |

`ml/` 모듈은 `ml/` 에서 `-m research.xxx`·`-m kr.xxx` 로 실행한다. 캐시(`runs/`)는 worktree 안에서도 저장소 본체를 가리킨다.

## 셸 스크립트 — 실제로 밟은 함정

- `PROMPT="…"` 안의 `"` 는 문자열을 끊는다. `bash -n` 은 못 잡는다 → **고친 뒤 반드시 `check_prompts.py`**.
- `set -euo pipefail` 아래 `grep`·`ls` 0건은 스크립트를 죽인다 → `{ … || true; }`.
- 발송 로그 문구 `발송 성공 → 그룹` 은 07:30 백업의 "오늘 나갔나" 판단에 쓰인다. 알림은 `send_slack.sh --alert`(`→ 알림`).
- 점검 스크립트 자기 출력에 `🔴` 를 쓰지 않는다(자기가 다시 센다) → `문제:`.
- launchd 는 실패해도 성공이라 한다. "돌았다"의 증거는 산출물과 완주 표시뿐이다.
- 나머지는 `docs/OPERATIONS.md` 의 "겪은 함정" 표.

## 연구 규칙 (`ml/`) — 이게 이 저장소의 신용이다

1. **설계를 먼저 고정한다.** 모듈 머리말 docstring 에 질문·설정·신호·판정 규칙·사전 기대를 쓰고, 결과를 보기 전에 커밋한다.
   커밋 메시지 끝에 `(결과 보기 전)`. 예: `ml/kr/pead.py`, 커밋 `76a0b7d`. 결과 전 버그 수정도 같은 표시로 따로 커밋.
2. 판정은 사전 규칙 그대로: 보통 **Holm p < 0.05 ∧ 두 하위 구간 모두 양수 ∧ 비용 뒤**. 경계(p 0.0504)도 탈락이다.
3. 평가할 때마다 `research.registry.log(study, name, params, metrics)` — 장부 행 수가 다중검정 N 이다. 시도를 숨기지 않는다.
4. 결과를 본 표본에서 같은 가설을 다시 시험하지 않는다. 후속은 **새 자료**(전진 추적·봉인 구간)로만.
5. 배관 점검: 심은 신호(미래 수익 자체)가 크게 이기는지, 미래 차단 테스트가 있는지.
6. 음성 결과도 같은 무게로 `STUDIES.md` 에 적는다(표 + 결론 + 한계). 출력은 `runs/`(gitignore).
7. 기준선은 동일가중(EW) — SPY 가 아니다. 비용(10bp·거래세·차입)을 뺀 숫자가 1차.

새 연구는 `/study` 로 시작한다.

## Git·작업 흐름

- 브랜치: `feat/…`·`fix/…`·`docs/…`·`chore/…`. Jira 티켓이 있으면 키를 넣는다(`fix/KAN-19-…`). 에픽: KAN-13 PEAD · 14 헤드라인 · 15 risk-lab · 16 운영.
- 커밋: `type(scope): 한국어 요약 — 결과·숫자까지` (예: `feat(ml): KR-2 결과 — 잠정실적 EAR 통과(월 +0.72%, Holm p 0.016), SUE 탈락`).
- `main` 에 직접 커밋하지 않는다. PR → 병합 → `/deploy`.
- `ml/kr/ear_live_picks.csv` 장부의 주기적 커밋은 사용자 몫이다.

## 글쓰기

- 사용자에게는 한국어, 짧고 평이하게. 숫자는 단위·기간·비교 대상과 함께("EW 대비 연 −3.4%p, t −2.5").
- 사람에게 보여 줄 화면은 계산기형: 입력 → 큰 답 하나 → 짧은 이유, 전문 내용은 접기. 카드·이모지 대시보드, 보고서식 그림 번호는 쓰지 않는다.

## 훅 (`.claude/hooks/qa_hooks.py`)

운영 클론 쓰기·`main` 직접 커밋/push/merge·자체 git 이 있는 `personal/`·비밀값 파일 쓰기를 막고, 커밋 안 된 `ml/` 수정으로 연구를 돌리면 경고한다.
셸·파이썬을 고치면 문법·`check_prompts` 를 자동으로 돌린다. 오탐이면 명령 앞에 `QA_HOOKS_ALLOW=1` — 쓴 이유를 사용자에게 말한다.

## 자주 쓰는 명령

`/ops-check` 오늘 체인 진단 · `/study` 새 사전등록 연구 · `/deploy` 운영 클론 반영
