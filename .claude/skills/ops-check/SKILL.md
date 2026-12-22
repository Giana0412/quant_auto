---
name: ops-check
description: 오늘(또는 지정한 날) 아침 체인이 제대로 돌았는지 운영 클론의 로그·산출물·감시견 기록으로 진단한다. "체인 돌았어?", "브리핑 안 왔어", "감시견 알림 왔는데", "오늘 운영 상태" 같은 요청에 쓴다.
argument-hint: "[YYMMDD]"
allowed-tools: Bash(ls:*), Bash(grep:*), Bash(tail:*), Bash(head:*), Bash(cat:*), Bash(launchctl list:*), Bash(pmset -g:*)
---

# 운영 체인 진단

운영 상태를 바꾸지 않는다(`git fetch` 의 ref 갱신, health-check 의 로그 덧붙임 정도만 생긴다). 고칠 것이 나오면 **개발 클론**에서 브랜치를 만들어 고치고, 운영 클론은 `/deploy` 로만 바꾼다.

운영 클론 `R=~/orca/projects/quant_auto`. 날짜: 인자 `$ARGUMENTS`(YYMMDD) 또는 오늘(`TZ=Asia/Seoul date +%y%m%d`).
로그 파일 이름은 `YYYYMMDD.log`(20 + YYMMDD).

## 순서

1. **배포 상태** — 운영 클론이 main 과 같은 커밋인가.
   `git -C $R fetch -q origin && git -C $R log --oneline -1 && git -C $R rev-list --count HEAD..origin/main`
   뒤처져 있으면 "병합했지만 pull 안 함"이 원인일 수 있다. `git -C $R status --short` 에서 `macro-calendar.json` 수정은 정상.
2. **체인 로그** — `$R/.automation/logs/20YYMMDD.log`
   - 단계 줄: `grep -nE '\[저녁체인\]' …` → 단계별 ✅ / 실패 / 소요 시간. 06:00 시작인데 몇 시간씩 걸렸으면 절전(배터리 구동 ⚠️ 줄) 의심.
   - 발송: `grep -n '발송 성공 → 그룹' …` — 없으면 브리핑이 안 나갔다. 07:30 줄 `이미 그룹 발송 완료 — 건너뜀` 은 정상.
   - 문제: `grep -nE '🔴|❌|실패|Traceback|exit [0-9]+|command not found' …`
   - 건너뛰기 표시 `.skip-YYMMDD` 가 있으면 사람이 일부러 건너뛴 날이다.
3. **감시견** — `tail -20 $R/.automation/logs/watchdog.log`. 열린 Jira 인시던트 번호(`KAN-…`)와 이유를 옮긴다.
4. **주간·기타 잡** — 감시견 줄에 "마지막 성공 기록 없음"이 있으면 그 잡의 `*-launchd.err.log` 끝을 본다.
   `launchctl list | grep -i -E 'quant|giana|chain|newsletter|ear_live'` 로 종료코드(두 번째 열 ≠ 0)를 본다.
5. **산출물** — 필요하면 `$R/.automation/health-check.sh <YYMMDD> --dry-run` 결과(보내지 않음)로 파일이 실제 생겼는지 확인.

## 보고 형식 (짧게)

- 한 줄 판정: "정상" / "브리핑은 나갔고 X 가 실패" / "브리핑 안 나감".
- 실패마다: 무엇이 · 언제부터(며칠째) · 로그 근거 한 줄 · 추정 원인 · 고칠 곳(파일).
- 원인이 `docs/OPERATIONS.md` "겪은 함정" 표에 있는 것이면 그 항목을 짚는다. 새 함정이면 표에 넣자고 제안한다.
- 다시 돌릴지(`evening-chain.sh` 는 Slack 으로 **실제 발송**한다)는 사용자에게 묻는다. 스스로 돌리지 않는다.
