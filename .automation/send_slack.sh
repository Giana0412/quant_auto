#!/bin/bash
# 결론 브리핑을 개인 Slack(Giana's Workspace) 채널로 보낸다. 2026-11-26 텔레그램 팀 그룹에서 옮겼다.
#
# 사용법: send_slack.sh <메시지파일경로> [--channel 이름] [--alert]
#   --alert  브리핑이 아닌 알림(건강검진·워치독·이벤트 알림). 성공 문구가 달라진다(아래 🔴).
#   채널 기본값은 SLACK_BRIEF_CHANNEL(없으면 quant-brief).
#
# 이름은 Sigma(:sigma:) — personal_wiki tools/hub.py 의 채널별 오버워치 캐릭터 규칙을 따른다.
# 봇은 personal_wiki 의 Talon 앱(dailynews 봇, #daily-news 의 Sombra)을 같이 쓴다.
#   · 토큰은 macOS 키체인 newsbot-slack-bot 에서 읽는다 — 저장소·로그에 남기지 않는다.
#   · 봇에 channels:manage 가 없어서 채널은 사람이 만들고 /invite @dailynews 해야 한다.
#   · chat:write.customize 로 채널마다 이름·아이콘을 바꿔 단다(SLACK_BRIEF_NAME/ICON).
#
# 🔴 성공 문구에 '발송 성공 → 그룹' 을 남긴다. evening-chain.sh 가 이 문구로
#    "오늘 이미 보냈다"를 판단해 07:30 백업 실행의 중복 발송을 막는다.
#    그래서 --alert 는 '발송 성공 → 알림' 을 찍는다. 텔레그램 시절엔 이벤트 알림도
#    '→ 그룹' 을 찍어서, 결론 발송이 실패한 날에도 백업 실행이 건너뛰어졌다.
#
# 🔴 2026-11-29 이 문구만으로는 부족했다. 결론 발송은 daily-conclusion 의 claude -p 가
#    이 스크립트를 부르므로 출력이 체인 로그가 아니라 **LLM 에게** 간다. 로그에는 LLM 이
#    마지막에 요약하며 문구를 옮겨 적어야만 남는다 — 11/29 06:01 실행은 안 옮겨 적었고,
#    07:35 백업이 "아직 안 보냈다"로 보고 브리핑을 **한 번 더** 보냈다.
#    그래서 체인 안(CHAIN_DATE 가 있을 때)의 그룹 발송은 성공 줄을 **체인 로그에 직접** 쓴다.
#    손으로 보낸 시험 발송이 그날 체인을 건너뛰게 하지 않도록 체인 밖에선 안 쓴다.
#
# 채널이 없거나 봇이 초대 안 됐으면 send_telegram.sh 의 미설정과 같이 exit 0 으로
# 건너뛰되, 이유를 stderr 에 남긴다 — 그날 체인 전체를 실패로 만들지 않는다.

set -euo pipefail

MSG_FILE=""
CHANNEL="${SLACK_BRIEF_CHANNEL:-quant-brief}"
KIND="그룹"
while [ $# -gt 0 ]; do
  case "$1" in
    --channel) CHANNEL="${2:?--channel 뒤에 채널 이름}"; shift 2 ;;
    --channel=*) CHANNEL="${1#--channel=}"; shift ;;
    --alert) KIND="알림"; shift ;;
    *) MSG_FILE="$1"; shift ;;
  esac
done
CHANNEL="${CHANNEL#\#}"

: "${MSG_FILE:?사용법: send_slack.sh <메시지파일경로> [--channel 이름]}"
if [ ! -f "$MSG_FILE" ]; then
  echo "메시지 파일 없음: $MSG_FILE" >&2
  exit 1
fi

if ! SLACK_TOKEN=$(security find-generic-password -a "$USER" -s newsbot-slack-bot -w 2>/dev/null) \
   || [ -z "$SLACK_TOKEN" ]; then
  echo "슬랙 미설정 — 키체인에 newsbot-slack-bot 없음. 발송 건너뜀." >&2
  exit 0
fi

export SLACK_TOKEN CHANNEL MSG_FILE KIND
export SLACK_BRIEF_NAME="${SLACK_BRIEF_NAME:-Sigma}"
export SLACK_BRIEF_ICON="${SLACK_BRIEF_ICON:-:sigma:}"
SLACK_CHAIN_LOG=""
if [ -n "${CHAIN_DATE:-}" ] && [ "$KIND" = "그룹" ]; then
  SLACK_CHAIN_LOG="$(cd "$(dirname "$0")" && pwd)/logs/20${CHAIN_DATE}.log"
fi
export SLACK_CHAIN_LOG

# 토큰은 환경변수로만 넘긴다(argv 에 올리면 ps 에 보인다).
exec /usr/bin/python3 -I - <<'PY'
import json, os, re, sys, urllib.parse, urllib.request

tok, want, path = os.environ["SLACK_TOKEN"], os.environ["CHANNEL"], os.environ["MSG_FILE"]


def api(method, params=None, body=None):
    url = f"https://slack.com/api/{method}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={
        "Authorization": f"Bearer {tok}",
        "Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


ch, cursor = None, ""
while True:
    r = api("conversations.list", {"types": "public_channel", "exclude_archived": "true",
                                   "limit": 200, "cursor": cursor})
    if not r.get("ok"):
        sys.exit(f"슬랙 채널 조회 실패: {r.get('error')}")
    ch = next((c for c in r["channels"] if c["name"] == want), None)
    cursor = r.get("response_metadata", {}).get("next_cursor", "")
    if ch or not cursor:
        break

if not ch:
    print(f"슬랙 미설정 — #{want} 채널 없음(공개 채널로 만들 것). 발송 건너뜀.", file=sys.stderr)
    sys.exit(0)
if not ch.get("is_member"):
    print(f"슬랙 미설정 — 봇이 #{want} 에 없음(/invite @dailynews). 발송 건너뜀.", file=sys.stderr)
    sys.exit(0)

text = open(path, encoding="utf-8").read()
# 텔레그램 Markdown → Slack mrkdwn. *bold*·`code` 는 같고 링크만 다르다.
text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"<\2|\1>", text)[:39000]

r = api("chat.postMessage", body={
    "channel": ch["id"], "text": text, "mrkdwn": True,
    "unfurl_links": False, "unfurl_media": False,
    "username": os.environ["SLACK_BRIEF_NAME"], "icon_emoji": os.environ["SLACK_BRIEF_ICON"]})
if r.get("ok"):
    line = f"슬랙 발송 성공 → {os.environ['KIND']}(#{want})"
    print(line)
    log = os.environ.get("SLACK_CHAIN_LOG")
    if log:
        import datetime
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"=== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} [발송] {line} · {os.path.basename(path)} ===\n")
        except OSError as e:
            print(f"체인 로그 기록 실패: {e}", file=sys.stderr)
else:
    sys.exit(f"슬랙 발송 실패: {r.get('error')}")
PY
