# Bruno — quant_auto 가 부르는 외부 API 모음 (KAN-35)

파이프라인이 실제로 부르는 API 세 곳을 [Bruno](https://www.usebruno.com/) 요청으로 옮겨 둔 것이다.
스크립트가 이상할 때 **같은 요청을 손으로 한 번 쏴 보는** 용도이고, 도구 연습 겸이다.

| 폴더 | 요청 | 스크립트에서 같은 일을 하는 곳 |
|---|---|---|
| FXMacroData | 미국 경제지표 일정 | `econ_calendar.py` `collect_fxmacro()` |
| Slack | 토큰 확인 → 채널 찾기 → 최근 메시지 | `send_slack.sh` |
| Jira | 토큰 확인 → 열린 워치독 인시던트 → 이슈 하나 | `jira_incident.py` |

## 처음 열기

1. Bruno 앱 → **Open Collection** → 이 폴더(`tools/bruno`)
2. 오른쪽 위 환경을 **local** 로
3. 환경 설정에서 비밀값 셋을 넣는다 — `slackToken` · `jiraEmail` · `jiraToken`
   - 🔒 `vars:secret` 이라 값은 **파일에 안 쓰이고** Bruno 앱 안에 암호화돼 저장된다.
     그래서 이 폴더는 그대로 커밋해도 된다. 값을 `vars {}` 쪽에 넣으면 커밋된다 — 하지 말 것.
   - 값은 키체인에 이미 있다: `security find-generic-password -s newsbot-slack-bot -w` 처럼 꺼내 붙여 넣는다.
4. 요청을 하나 열고 `⌘ + Enter`

## 터미널에서 (Bruno CLI)

```bash
cd tools/bruno
bru run --env local \
  --env-var "slackToken=$(security find-generic-password -a "$USER" -s newsbot-slack-bot -w)" \
  --env-var "jiraEmail=$(security find-generic-password -s quant-auto-jira | sed -n 's/.*"acct"<blob>="\([^"]*\)".*/\1/p')" \
  --env-var "jiraToken=$(security find-generic-password -s quant-auto-jira -w)"

bru run FXMacroData --env local     # 폴더 하나만 (키가 필요 없다)
```

설치: `brew install --cask bruno` · `npm install -g @usebruno/cli`

## 이 모음에 들어 있는 Bruno 개념

| 개념 | 어디서 보나 |
|---|---|
| **환경 · 비밀 변수** | `environments/local.bru` — 일반 값은 `vars`, 토큰은 `vars:secret` |
| **폴더 단위 인증 상속** | `Slack/folder.bru`(Bearer) · `Jira/folder.bru`(Basic). 요청은 `auth: inherit` |
| **선언형 검사** | 각 요청의 `assert {}` — `res.body.ok: eq true` |
| **테스트 스크립트** | `tests {}` — chai `expect`. FXMacroData 의 data_quality 검사 |
| **요청 체이닝** | `script:post-response` 에서 `bru.setVar()` → 다음 요청이 `{{channelId}}` 로 쓴다 |
| **문서** | `docs {}` — 앱의 Docs 탭에 보인다 |

🔴 **Slack 은 실패해도 HTTP 200 을 준다.** `res.status: eq 200` 만 보면 토큰이 틀려도 통과한다.
그래서 Slack 요청은 전부 `res.body.ok` 를 본다. 이런 API 가 의외로 많다.

## 연습 과제

쉬운 것부터. 해 보고 나면 커밋해도 된다(비밀값만 조심).

1. **변수 바꾸기** — 환경의 `slackChannel` 을 `daily-news` 로 바꾸고 Slack 2→3 을 다시 돌린다.
2. **JQL 고치기** — Jira 2번의 `jql` 을 `project = KAN AND parent = KAN-34` 로 바꿔 이 에픽의 티켓을 본다.
3. **실패 읽기** — Jira 폴더 인증의 `jiraToken` 에 일부러 아무 글자나 붙여 401 을 본다.
   Timeline 탭에서 실제로 나간 `Authorization` 헤더가 어떻게 생겼는지 확인한다(Basic = base64).
4. **테스트 추가** — FXMacroData 에 "다음 CPI 발표가 30일 안에 있다" 테스트를 쓴다.
   힌트: `release === "inflation"`, `announcement_datetime` 은 유닉스 초다.
5. **체이닝 하나 더** — Jira 2번 결과의 첫 이슈에 댓글을 다는 POST 요청을 만든다
   (`/rest/api/2/issue/{{issueKey}}/comment`, 본문 `{"body": "..."}`). 🔴 진짜로 달리니 시험용 이슈에서.
6. **쓰기 요청을 막아 두기** — Slack `chat.postMessage` 요청을 만들되 채널을 시험용으로.
   `#quant-brief` 로 쏘면 07:30 백업 판단과는 무관하지만 사람이 보는 채널이다.

## 지금 알려진 실패

`Slack/3` 의 "오늘 아침 브리핑이 한 번만 나갔다" 는 **2026-11-29 에 실패한다** — 그날 실제로
두 번 나갔다(KAN-33, PR #21 에서 고침). 다음 날부터 통과해야 정상이다.
