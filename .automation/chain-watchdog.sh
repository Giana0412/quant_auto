#!/bin/bash
# 체인이 **오늘 돌았는지**를 체인 밖에서 확인한다. 독립 launchd 잡이다
# (com.giana.chain-watchdog.plist, 매일 한국 시각 14:00 — §--scheduled).
#
# ── 왜 건강검진으로는 안 되는가 ────────────────────────────────────────────
# health-check.sh 는 evening-chain.sh 의 한 단계다. 그래서 **체인이 통째로 안 돌면
# 건강검진도 같이 침묵한다.** 설계 주석에 적힌 "매일 보내니까 안 오는 것 자체가
# 신호"는 사람이 매일 알림을 세고 있을 때만 성립한다. 2026-10-23 에 체인이
# 6시간 38분 걸려 브리핑이 통째로 날아갔을 때, 알아챈 건 그날 저녁 김규형이
# 직접 물어봤기 때문이었다.
#
# 이 스크립트는 그 **침묵을 양성 신호로 바꾼다.** 체인이 안 돌았으면 체인과
# 무관한 잡이 따로 깨어나서 알린다.
#
# ── 왜 헤드라인을 따로 보는가 ──────────────────────────────────────────────
# 시장데이터·결론은 하루 빠져도 다음 날 다시 만들면 된다. 헤드라인은 아니다 —
# yfinance 가 티커당 최근 ~20건만 줘서 하루 거르면 그날 기사가 영영 사라진다.
# 2026-11-14 학습 마감까지 날짜를 하루도 못 버린다 (§headline_status.py).
#
# ── 🔴 깨어날 때의 경쟁 조건 ───────────────────────────────────────────────
# 노트북이 꺼져 있다 20:00 에 깨면 launchd 가 밀린 잡을 **한꺼번에** 띄운다 —
# 체인(06:00·07:30)과 이 감시(14:00)가 같은 순간에 뜬다. 그대로 검사하면
# 체인이 아직 시작도 안 했는데 "안 돌았다"고 오보를 낸다.
# 그래서 ① 락이 살아 있으면 물러나고 ② 아니면 10분 간격으로 3번까지 다시 본다.
# 오탐 한 번이면 사람이 다음부터 알림을 안 본다 — 그게 제일 비싼 고장이다.
#
# 알림은 **문제가 있을 때만** 보낸다. 정상일 때의 하트비트는 건강검진이 이미
# 매일 보내고 있어서, 둘 다 보내면 하루 두 통이 되고 사람이 둘 다 안 보게 된다.
# 대신 자기가 살아 있다는 표시를 파일로 남기고(.watchdog-last), 건강검진이
# 그 파일이 오래됐는지 본다 — **서로 감시한다.**
#
# 사용법:
#   chain-watchdog.sh --scheduled    # 평소 (launchd, 매시 00·30분 → 한국 14:00 에 하루 한 번)
#   chain-watchdog.sh --dry-run      # 발송 없이 메시지만
#   chain-watchdog.sh --now          # 재시도 없이 즉시 1회 (수동 확인용)
#   chain-watchdog.sh 261023         # 특정 날짜를 소급 점검

set -uo pipefail   # -e 는 쓰지 않는다 — 검사 하나가 실패해도 나머지는 봐야 한다

VAULT_DIR="${VAULT_DIR:-$HOME/orca/projects/quant_auto}"
LOG_DIR="$VAULT_DIR/.automation/logs"
LOCK="$LOG_DIR/.evening-chain.lock"
BEAT="$LOG_DIR/.watchdog-last"
WLOG="$LOG_DIR/watchdog.log"

mkdir -p "$LOG_DIR"
cd "$VAULT_DIR" || exit 0

DRY=0; NOW=0; TARGET=""; SCHED=0
for a in "$@"; do
  case "$a" in
    --scheduled) SCHED=1 ;;
    --dry-run) DRY=1 ;;
    --now)     NOW=1 ;;
    [0-9][0-9][0-9][0-9][0-9][0-9]) TARGET="$a"; NOW=1 ;;
  esac
done

TODAY="${TARGET:-$(TZ=Asia/Seoul date +%y%m%d)}"
MD=$(TZ=Asia/Seoul date -j -f %y%m%d "$TODAY" +%-m/%-d 2>/dev/null || echo "$TODAY")

# 한국 시각 14:00 에 하루 한 번(맥 시간대와 무관). plist 가 매시 00·30분에 `--scheduled` 로 부른다 —
# launchd 는 현지 시각만 알아서, 시간대가 Asia/Dubai 로 바뀐 2026-12 하순부터 14:00 이 한국 19:00 이 됐다(§evening-chain.sh 한국 시각).
if [ "$SCHED" = 1 ] && [ "$NOW" = 0 ]; then
  [ "$((10#$(TZ=Asia/Seoul date +%H%M)))" -lt 1400 ] && exit 0
  RAN_MARK="$LOG_DIR/.watchdog-ran-$TODAY"
  [ -f "$RAN_MARK" ] && exit 0
  touch "$RAN_MARK"
  find "$LOG_DIR" -maxdepth 1 -name '.watchdog-ran-*' -mtime +7 -delete 2>/dev/null || true
fi

# 그날 체인이 끝까지 갔는지. **로그가 아니라 완주 표시를 본다** — "시작"은
# 성공을 뜻하지 않는다(건강검진 설계 1번 규칙).
chain_done() {
  grep -q '\[저녁체인\] 종료' "$LOG_DIR/20${1}.log" 2>/dev/null
}
# 손으로 건너뛴 날은 고장이 아니다.
chain_skipped() {
  [ -f "$LOG_DIR/.skip-${1}" ]
}
# 락을 살아있는 프로세스가 쥐고 있으면 지금 도는 중이다.
chain_running() {
  local pid
  pid=$(cat "$LOCK/pid" 2>/dev/null || echo "")
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null
}
# 완주한 체인이 **몇 분** 걸렸나. 분 단위로 찍고, 못 재면 아무것도 안 찍는다.
#
# 🔴 이게 없어서 구멍이 있었다. 아래 ①의 "느린 체인" 검사는 **검사 시점에
# 아직 돌고 있을 때만** 작동했다. 그런데 실제 사고는 둘 다 14:00 전에 끝나 있었다 —
#   10/23  06:13 → 12:33 (6시간 20분)  브리핑 통째로 날아감
#   10/25  06:00 → 10:52 (4시간 52분)  시장데이터·결론 안 생김
# 둘 다 chain_done=true 라서 감시견이 "정상" 을 적었다. 이 감시견을 만든
# 동기가 10/23 인데 **그 사건을 못 잡고 있었다.**
# 체인이 통째로 안 돈 것과 4시간 걸려 반만 나간 것은 둘 다 실패다.
chain_minutes() {
  local f="$LOG_DIR/20${1}.log" s e
  s=$(grep -m1 '\[저녁체인\] 시작' "$f" 2>/dev/null | sed -n 's/^=== \([0-9-]* [0-9:]*\).*/\1/p')
  e=$(grep -m1 '\[저녁체인\] 종료' "$f" 2>/dev/null | sed -n 's/^=== \([0-9-]* [0-9:]*\).*/\1/p')
  [ -n "$s" ] && [ -n "$e" ] || return 1
  s=$(date -j -f '%Y-%m-%d %H:%M:%S' "$s" +%s 2>/dev/null) || return 1
  e=$(date -j -f '%Y-%m-%d %H:%M:%S' "$e" +%s 2>/dev/null) || return 1
  echo $(( (e - s) / 60 ))
}
# 그날 로그에서 한 단계의 **마지막** 판정 → fail | ok | none.
# 06:00 이 실패하고 07:30 백업이 성공했으면 그날은 성공이다(마지막 줄을 본다).
# ⚪(재료 없음)는 앞 단계 탓이라 그 단계의 실패로도 성공으로도 세지 않는다(none).
step_status() {   # 날짜 단계
  local line
  line=$(grep "\[저녁체인\] ${2} " "$LOG_DIR/20${1}.log" 2>/dev/null | tail -1)
  case "$line" in
    "")      echo none ;;
    *🔴*)    echo fail ;;
    *⚪*)    echo none ;;
    *)       echo ok ;;
  esac
}
# 한 단계가 대상일까지 **몇 회 연속** 실패했나 → "회수|첫 실패일(YYMMDD)".
# 단위는 '체인이 돈 날' 수다(N회째) — 체인이 안 돈 날은 빠지므로 달력 날수와 다를 수 있어 (MM/DD부터)를 같이 적는다.
# 🔴 2026-12-22: 시장봇이 12/11~12/22 매일 실패했는데 감시견은 매일 똑같이
# "체인 단계 2개 실패" 한 줄만 보냈다 — 1일째와 12일째가 같은 강도로 들렸다.
# 체인이 안 돈 날(그 단계 줄이 없는 날)·건너뛴 날은 세지도 끊지도 않는다 —
# 그날은 단계가 실패했는지 모른다. 체인이 안 돈 것 자체는 ① 이 따로 센다.
STREAK_LOOKBACK=30
step_streak() {   # 날짜 단계
  local n=0 first="$1" i d
  for ((i = 0; i < STREAK_LOOKBACK; i++)); do
    d=$(TZ=Asia/Seoul date -j -v-"${i}"d -f %y%m%d "$1" +%y%m%d 2>/dev/null) || break
    chain_skipped "$d" && continue
    case $(step_status "$d" "$2") in
      fail) n=$((n + 1)); first="$d" ;;
      ok)   break ;;
    esac
  done
  echo "${n}|${first}"
}
# 그날 마지막 판정이 실패인 단계 이름들 (로그에 찍힌 순서).
failed_steps() {   # 날짜
  local s
  for s in $(sed -n 's/^=== .* \[저녁체인\] \([a-z][a-z-]*\) .*/\1/p' "$LOG_DIR/20${1}.log" 2>/dev/null | awk '!seen[$0]++'); do
    [ "$(step_status "$1" "$s")" = fail ] && echo "$s"
  done
}
# 실패 사유를 로그 줄에서 꺼낸다 — 🔴 는 뺀다(감시견 출력에 🔴 를 쓰지 않는다, 되먹임).
step_reason() {   # 날짜 단계
  grep "\[저녁체인\] ${2} " "$LOG_DIR/20${1}.log" 2>/dev/null | tail -1 \
    | sed -e "s/^=== .* \[저녁체인\] ${2} //" -e 's/ ===$//' \
          -e 's/ ([0-9]*초, [0-9:]* 시작)$//' -e 's/🔴 *//g' -e 's/✅ *//g'
}
md_of() { TZ=Asia/Seoul date -j -f %y%m%d "$1" +%-m/%-d 2>/dev/null || echo "$1"; }

# ── 재시도 ────────────────────────────────────────────────────────────────
# 깨어날 때 체인과 같이 떴을 수 있으니 바로 단정하지 않는다.
TRIES=3; [ "$NOW" -eq 1 ] && TRIES=1
for ((i = 1; i <= TRIES; i++)); do
  if chain_done "$TODAY" || chain_skipped "$TODAY"; then break; fi
  if [ "$i" -lt "$TRIES" ]; then
    chain_running && [ "$DRY" -eq 0 ] \
      && echo "$(date '+%F %T') 체인 실행 중 — ${i}/${TRIES} 대기" >> "$WLOG"
    sleep 600
  fi
done

# 체인이 SIGKILL 등으로 죽어 절전 잠금(disablesleep 1)이 남았으면 푼다
# (§evening-chain.sh 절전 잠금). 체인이 돌고 있으면 건드리지 않는다.
if [ "$DRY" -eq 0 ] && ! chain_running \
   && pmset -g 2>/dev/null | grep -Eq '^ *SleepDisabled[[:space:]]+1'; then
  if sudo -n /usr/bin/pmset -a disablesleep 0 >/dev/null 2>&1; then
    echo "$(date '+%F %T') 남은 절전 잠금 해제" >> "$WLOG"
  fi
fi

# 🔴 살아있다는 표시. 건강검진이 이걸 본다.
# dry-run 은 쓰지 않는다 — 사람이 손으로 테스트한 게 "감시견이 돌았다"로
# 둔갑하면, 정작 잡이 죽었을 때 건강검진이 그걸 못 잡는다.
[ "$DRY" -eq 1 ] || date '+%F %T' > "$BEAT"

PROBLEMS=()
MAX_UNIT="회"  # 단계 연속은 '체인이 돈 날' 수(회), 체인 미완주는 달력 날수(일)
MAX_STREAK=0   # 가장 오래 이어진 실패의 일수 — 3 이상이면 제목을 키운다(아래 발송)

# ① 체인 완주 여부 + 며칠째인지.
#    "오늘 안 돌았다"보다 "3일째 안 돌았다"가 훨씬 크게 들린다(건강검진 설계 3번).
if chain_skipped "$TODAY"; then
  :
elif chain_done "$TODAY"; then
  # 완주했다. 그래도 **어떻게** 완주했는지 본다 (§chain_minutes).
  MINS=$(chain_minutes "$TODAY") || MINS=""
  if [ -n "$MINS" ] && [ "$MINS" -gt 180 ] 2>/dev/null; then
    PROBLEMS+=("체인이 완주는 했지만 ${MINS}분 걸렸다 (평소 10분) — 절전 의심, 산출물 확인 필요")
  fi
  # 체인이 스스로 적어둔 실패 표시를 읽는다. 2026-10-25 부터 체인은 종료코드가
  # 0 이어도 산출물이 없거나 상한의 2배를 넘기면 🔴 를 찍는다 (§evening-chain.sh).
  # 여기서 그걸 주워 올리면 **감시견이 체인의 자기 신고를 전달**하는 셈이 된다 —
  # 같은 판정을 두 군데서 따로 구현하면 반드시 갈라진다.
  # 단계마다 **며칠째**인지 붙이고, 오래된 실패부터 적는다(§step_streak).
  STEP_LINES=$(
    for s in $(failed_steps "$TODAY"); do
      r=$(step_streak "$TODAY" "$s"); n="${r%%|*}"; first="${r##*|}"
      [ "$n" -ge "$STREAK_LOOKBACK" ] && nd="${n}+" || nd="$n"
      since=""; [ "$n" -gt 1 ] && since=" ($(md_of "$first")부터)"
      printf '%s\t%s %s회째 실패 — %s%s\n' "$n" "$s" "$nd" "$(step_reason "$TODAY" "$s")" "$since"
    done | sort -s -t"$(printf '\t')" -k1,1nr
  )
  while IFS="$(printf '\t')" read -r n line; do
    [ -n "$line" ] || continue
    PROBLEMS+=("$line")
    [ "$n" -gt "$MAX_STREAK" ] && MAX_STREAK=$n
  done <<< "$STEP_LINES"
  # 배터리로 돌았는데 **절전 잠금도 못 걸었으면** 알린다 — 그때는 다음 날 또 기어간다.
  # 🔴 2026-11-29 잠금이 걸린 날까지 알리던 걸 바꿨다. 11/28 은 배터리로 23분에 정상
  # 완주했는데(평소와 같다) 🚨 가 나가 KAN-19 가 하루 더 열려 있었다. 잠금이 걸려도
  # 느렸다면 위의 "느린 체인" 검사가 따로 잡는다.
  if grep -q '배터리 구동' "$LOG_DIR/20${TODAY}.log" 2>/dev/null \
     && ! grep -q '절전 잠금 (disablesleep 1)' "$LOG_DIR/20${TODAY}.log" 2>/dev/null; then
    PROBLEMS+=("체인이 배터리로 돌았고 절전 잠금도 실패했다 — sudoers(/etc/sudoers.d/quant-auto-pmset) 확인, 또는 전원을 꽂을 것")
  fi
elif chain_running; then
  START=$(grep -m1 '\[저녁체인\] 시작' "$LOG_DIR/20${TODAY}.log" 2>/dev/null \
          | sed -n 's/^=== \([0-9-]* [0-9:]*\) .*/\1/p')
  if [ -n "$START" ]; then
    MINS=$(( ( $(date +%s) - $(date -j -f '%Y-%m-%d %H:%M:%S' "$START" +%s 2>/dev/null || date +%s) ) / 60 ))
    # 평소 10분이다. 3시간을 넘겼으면 자다 깨다 하는 중이라 사실상 실패다
    # (10/23 에 6시간 38분이 걸렸고 브리핑은 못 나갔다).
    [ "$MINS" -gt 180 ] && PROBLEMS+=("체인이 ${MINS}분째 안 끝남 (${START} 시작) — 절전 의심")
  fi
else
  STREAK=0
  for i in $(seq 0 13); do
    d=$(TZ=Asia/Seoul date -j -v-"${i}"d -f %y%m%d "$TODAY" +%y%m%d 2>/dev/null) || break
    chain_skipped "$d" && continue
    chain_done "$d" && break
    STREAK=$((STREAK + 1))
  done
  PROBLEMS+=("체인 ${STREAK}일째 완주 못 함 — 브리핑이 안 나갔다")
  MAX_STREAK=$STREAK; MAX_UNIT="일"
fi

# ② 헤드라인 수집. 하루 거르면 복구가 안 되므로 따로 본다.
# 🔴 2026-11-26 KAN-28: 수집을 멈췄다(§evening-chain.sh STEPS). 끄지 않으면 사흘 뒤부터
# "헤드라인 N일째 안 늘어남" 오보가 매일 나가고, 오보 하나면 알림 전체가 무시된다.
HEADLINE_COLLECT="${HEADLINE_COLLECT:-0}"
if [ "$HEADLINE_COLLECT" = 1 ]; then
eval "$(python3 "$VAULT_DIR/.automation/headline_status.py" 2>/dev/null \
        | grep -E '^[A-Z_]+=' || true)"
LAST_DATE="${LAST_DATE:--}"; DAYS_STALE="${DAYS_STALE:-999}"
ROWS_LAST="${ROWS_LAST:-0}"; DATES_LABELED="${DATES_LABELED:-0}"
NEED="${NEED:-20}"; READY="${READY:-0}"
STATUS="${STATUS:-missing}"   # STATUS 줄이 없으면 스크립트 자체가 안 돈 것

# 체인은 06:00 KST(=전날 17:00 ET)에 도니 **1일 뒤처진 게 정상**이다.
# 🔴 조회 실패를 정체로 보고하면 오보가 된다 — 둘은 다른 고장이다.
if [ "$STATUS" = "missing" ]; then
  PROBLEMS+=("헤드라인 상태 조회 실패 — .automation/headline_status.py 확인")
elif [ "$DAYS_STALE" -gt 2 ] 2>/dev/null; then
  PROBLEMS+=("헤드라인 ${DAYS_STALE}일째 안 늘어남 (마지막 ${LAST_DATE}) — 날짜는 소급 복구 불가")
elif [ "$ROWS_LAST" -lt 50 ] 2>/dev/null && [ "$DAYS_STALE" -le 2 ] 2>/dev/null; then
  # 평일은 400~900건, 주말은 10~30건이다. 50건 미만이 평일이면 반쪽 수집이다.
  DOW=$(TZ=Asia/Seoul date -j -f %Y-%m-%d "$LAST_DATE" +%u 2>/dev/null || echo 6)
  [ "$DOW" -le 5 ] 2>/dev/null \
    && PROBLEMS+=("헤드라인 ${LAST_DATE} 가 ${ROWS_LAST}건뿐 — 반쪽 수집 의심") || true
fi
fi   # HEADLINE_COLLECT

# ③ 주간 잡과 뉴스레터 수집. 체인 밖에서 따로 도는 것들이라 체인 완주로는 안 보인다.
# 🔴 2026-12-11 발견: 월 09:00 한 번만 걸린 잡은 그 시각에 로그인·전원이 없으면 그 주를
# 통째로 건너뛴다 — KR-4 EAR update 는 등록 뒤 한 번도 안 돌았고(runs 0), 주간 뉴스레터
# 리포트는 12-07 분이 없다. 또 뉴스레터 수집은 10-22 ~ 11월 말 Gmail 자격증명 파일이 없어
# 한 달 넘게 0건이었는데 체인은 archive-newsletters 를 ✅ 로 적었다(수집 실패여도 다이제스트로 넘어감).
# 그래서 '마지막 성공 표시'의 나이만 본다. 표시는 각 잡이 성공했을 때 스스로 남긴다.
age_days() {   # 파일 → 마지막 수정 뒤 지난 날수. 없으면 999
  [ -n "$1" ] && [ -e "$1" ] || { echo 999; return; }
  echo $(( ( $(date +%s) - $(stat -f %m "$1") ) / 86400 ))
}
check_age() {  # 이름 파일 최대일수 손으로돌리기 [덧붙임]
  local a; a=$(age_days "$2")
  if [ "$a" -gt "$3" ] 2>/dev/null; then
    [ "$a" = 999 ] && a="기록 없음" || a="${a}일 전"
    PROBLEMS+=("${1}: 마지막 성공 ${a} (기준 ${3}일) — \`${4}\`${5:+ · $5}")
  fi
}
# 뉴스레터는 파일 수정 시각이 아니라 **파일명 날짜(YYMMDD-)** 로 본다 — 편집·체크아웃이 옛 파일의
# 수정 시각을 새로 바꾸면 수집이 멈춰도 '1일 전'으로 보인다. 가장 새 날짜로 표시 파일을 흉내 낸다.
newsletter_age_file() {
  local d f
  d=$(ls "$VAULT_DIR"/personal/09-newsletters/{newneek,uppity,bloomberg}/ 2>/dev/null \
      | sed -n 's/^\([0-9]\{6\}\)-.*/\1/p' | sort | tail -1)
  [ -n "$d" ] || return 0
  f=$(mktemp -t nlage) && touch -t "20${d}0000" "$f" && echo "$f"
}
# 날짜를 지정한 소급 점검(chain-watchdog.sh 261023)에는 '지금' 기준인 이 검사를 섞지 않는다.
if [ -z "$TARGET" ]; then
CHAIN_PROBLEMS=${#PROBLEMS[@]}   # ①② 에서 나온 수 — 맺음말 '체인 손으로 돌리기'는 이때만
check_age "주간 전략 백테스트" "$VAULT_DIR/personal/10-market/_backtest/latest.json" 8 \
  "bash .automation/strategy-backtest-weekly.sh"
check_age "주간 뉴스레터 리포트" "$LOG_DIR/.weekly-report-ok" 8 \
  "bash .automation/weekly-newsletter-report.sh"
# KR-4 는 개발 클론에서 돈다(docs/OPERATIONS.md). 표시는 ~/.config/quant_auto/ear_live_weekly.sh 가 남긴다.
check_age "KR-4 EAR 전진 추적" "${EAR_STAMP:-$HOME/orca/quant_auto/ml/kr/runs/.ear_live_ok}" 8 \
  "zsh ~/.config/quant_auto/ear_live_weekly.sh"
# 뉴스레터는 평일마다 온다. 연휴를 넉넉히 봐 4일.
NL_AGE=$(newsletter_age_file)
check_age "뉴스레터 수집" "$NL_AGE" 4 "bash .automation/archive-newsletters.sh" "Gmail 자격증명(.automation/.gmail.env) 확인"
[ -n "$NL_AGE" ] && rm -f "$NL_AGE"
fi   # TARGET

# ── 발송 ──────────────────────────────────────────────────────────────────
# 🔴 2026-11-28 (KAN-19). 감시견은 대개 절전에서 막 깨어난 순간에 돈다
# (14:00 에 자고 있었으면 깰 때 뒤늦게 뜬다). 그때는 네트워크가 아직 안 붙어
#   11/26 14:00  Jira "read operation timed out" → KAN-19 자동 해결 실패
#   11/27 15:51  DNS 실패 → Slack 경보·Jira 기록 둘 다 유실
# 그래서 보내기 전에 최대 2분 네트워크를 기다린다. 끝내 안 붙어도 보내기는 시도한다.
wait_net() {
  local i
  for ((i = 0; i < 12; i++)); do
    /usr/bin/curl -sS -o /dev/null --max-time 8 https://slack.com/api/api.test 2>/dev/null && return 0
    sleep 10
  done
  echo "$(date '+%F %T') 네트워크 2분 기다려도 안 붙음 — 그래도 발송 시도" >> "$WLOG"
  return 1
}
[ "$DRY" -eq 1 ] || wait_net || true

if [ ${#PROBLEMS[@]} -eq 0 ]; then
  if [ "$HEADLINE_COLLECT" = 1 ]; then
    LINE="정상 · 헤드라인 ${LAST_DATE} ${ROWS_LAST}건 · 라벨날짜 ${DATES_LABELED}일"
    [ "$READY" -eq 1 ] && LINE="$LINE · 🎓 학습 가능" || LINE="$LINE (학습까지 D-${NEED})"
  else
    LINE="정상 · 체인 완주"
  fi
  if [ "$DRY" -eq 1 ]; then
    echo "── dry-run (${TODAY}) — 문제 없음, 발송 안 함 ──"; echo "$LINE"
  else
    echo "$(date '+%F %T') $LINE" >> "$WLOG"
    # 열린 워치독 인시던트가 있으면 복구로 닫는다(없으면 아무 일 없음). §jira_incident.py
    /usr/bin/python3 "$VAULT_DIR/.automation/jira_incident.py" resolve "$LINE" >> "$WLOG" 2>&1 || true
  fi
  exit 0
fi

MSG_FILE=$(mktemp -t chainwatchdog)
trap 'rm -f "$MSG_FILE"' EXIT INT TERM
# 같은 실패가 3일 넘게 이어지면 제목부터 다르게 한다. 🔴 2026-12-11~22 KAN-40 에 매일
# 똑같은 강도의 댓글이 12번 달렸다 — 1일째와 12일째가 같아 보이면 사람이 안 읽는다.
# (🔴 는 쓰지 않는다 — 점검 스크립트 자기 출력에 🔴 를 쓰면 되먹임이 생긴다.)
STRONG=0; [ "$MAX_STREAK" -ge 3 ] && STRONG=1
{
  if [ "$STRONG" -eq 1 ]; then
    printf '🚨🚨 *연속 %s%s 실패 — %s 체인 감시*\n' "$MAX_STREAK" "$MAX_UNIT" "$MD"
    printf '같은 고장이 %s%s째 이어진다(체인 실행일 기준). 오늘 손보지 않으면 내일도 같다.\n' "$MAX_STREAK" "$MAX_UNIT"
  else
    printf '🚨 *%s 체인 감시*\n' "$MD"
  fi
  for p in "${PROBLEMS[@]}"; do printf -- '- %s\n' "$p"; done
  if [ "$HEADLINE_COLLECT" = 1 ]; then
    printf '\n헤드라인 마지막 %s (%s건) · 라벨날짜 %s일' "$LAST_DATE" "$ROWS_LAST" "$DATES_LABELED"
    [ "$READY" -eq 1 ] && printf ' · 학습 가능\n' || printf ' · 학습까지 D-%s\n' "$NEED"
  fi
  [ "${CHAIN_PROBLEMS:-1}" -gt 0 ] && printf '\n손으로 돌리기: `bash .automation/evening-chain.sh`\n'
} > "$MSG_FILE"

if [ "$DRY" -eq 1 ]; then
  echo "── dry-run (${TODAY}) — 발송하지 않음 ──"
  cat "$MSG_FILE"
  exit 0
fi

{
  echo "$(date '+%F %T') 🚨$([ "$STRONG" -eq 1 ] && echo " 연속 ${MAX_STREAK}${MAX_UNIT}") ${PROBLEMS[*]}"
  "$VAULT_DIR/.automation/send_slack.sh" "$MSG_FILE" --alert 2>&1 || echo "발송 실패"
  # 장애 하나 = Jira 인시던트 하나. 이어지는 날은 댓글로 붙는다. §jira_incident.py
  /usr/bin/python3 "$VAULT_DIR/.automation/jira_incident.py" open "$MSG_FILE" 2>&1 || true
} >> "$WLOG"
