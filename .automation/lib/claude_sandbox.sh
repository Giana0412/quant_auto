# claude_sandboxed <명령...> — 명령을 macOS Seatbelt(lib/claude.sb) 안에서 돌린다.
#   claude -p 앞에 붙여 쓴다: retry 3 60 claude_sandboxed "$CLAUDE_BIN" -p ...
#   저장소는 현재 디렉터리($PWD, 각 스크립트가 cd "$VAULT_DIR" 한 뒤). CLAUDE_SANDBOX=0 이거나 sandbox-exec 가 없으면 그대로 실행.
#   npm·matplotlib 캐시는 봇 전용 폴더로(사람이 쓰는 ~/.npm 을 오염시키지 못하게).
_CLAUDE_SB="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/claude.sb"

claude_sandboxed() {
    if [ "${CLAUDE_SANDBOX:-1}" = 0 ] || ! command -v sandbox-exec >/dev/null 2>&1 || [ ! -f "$_CLAUDE_SB" ]; then
        "$@"
        return
    fi
    mkdir -p "$HOME/.cache/bot-sandbox/npm" "$HOME/.cache/bot-sandbox/matplotlib"
    sandbox-exec -f "$_CLAUDE_SB" -D "HOME=$HOME" -D "REPO=$(pwd -P)" \
        env "npm_config_cache=$HOME/.cache/bot-sandbox/npm" "MPLCONFIGDIR=$HOME/.cache/bot-sandbox/matplotlib" "$@"
}
