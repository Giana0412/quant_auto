#!/bin/bash
# 전략 백테스트 주간 갱신 — "지역·섹터·스타일 로테이션" 규칙이 과거 몇 달 실제로
# 벤치마크를 이겼는지 personal/10-market/_backtest/latest.json 에 남긴다.
#
# 다른 잡들과 달리 Claude 를 부르지 않는다 — 순수 계산(strategy_backtest.py)이라
# 텍스트 생성이 필요 없다. 매일 돌 필요도 없다 — 회당 리밸런스가 21거래일이라
# 결과가 하루 단위로 바뀌지 않는다. market_metrics.py 가 이 캐시를 읽어 매일
# 아침 브리핑에 한 줄로 인용한다 ([백테스트] 절, age_days 로 오래된 캐시는 버림).
#
# launchd가 **매일** 06:30 에 부르고, 캐시가 이번 주(KST ISO 주)에 이미 갱신됐으면 바로 끝난다
# (com.giana.strategy-backtest-weekly.plist, 템플릿만 저장소에 있고 설치는 손으로 한다 — .automation/launchd/ 참고).
# 예전엔 월·화 06:30 두 번이었는데, 둘 다 자고 있으면 그 주를 놓쳤다(2026-12-11 KR-4·주간 리포트에서 같은 구멍 발견).

set -euo pipefail

VAULT_DIR="${VAULT_DIR:-$HOME/orca/projects/quant_auto}"
LOG_DIR="$VAULT_DIR/.automation/logs"
LOG_FILE="$LOG_DIR/$(TZ=Asia/Seoul date +%Y%m%d).log"   # 한국 날짜 — 감시견·발송 확인이 한국 날짜 로그를 본다

mkdir -p "$LOG_DIR"
cd "$VAULT_DIR"

# 이번 주에 이미 갱신했으면 끝. 표시 파일을 따로 두지 않고 캐시의 수정 시각을 본다 —
# strategy_backtest.py 는 성공했을 때만 캐시를 쓰므로 그 자체가 '마지막 성공' 표시다(감시견 ③도 같은 파일을 본다).
CACHE="personal/10-market/_backtest/latest.json"
if [ -f "$CACHE" ] \
   && [ "$(TZ=Asia/Seoul date -r "$(stat -f %m "$CACHE")" +%G-W%V)" = "$(TZ=Asia/Seoul date +%G-W%V)" ]; then
  exit 0
fi

# 네트워크 대기·재시도 — 깨어난 직후 Wi-Fi 가 안 올라온 상태에서 죽는 것을 막는다.
source "$VAULT_DIR/.automation/lib/net.sh"
if ! wait_for_network >> "$LOG_FILE" 2>&1; then
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') [전략백테스트] 네트워크 없음 — 건너뜀 ===" >> "$LOG_FILE"
  exit 0
fi

{
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') [전략백테스트] 실행 시작 ==="
  .automation/.venv/bin/python .automation/strategy_backtest.py
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') [전략백테스트] 실행 종료 ==="
  echo
} >> "$LOG_FILE"
