# quant_auto — Daily Market-Research Pipeline

A personal research system I have run every trading morning since August 2026. A scheduled chain collects newsletters and market data, builds screens and a model book, writes **today's conclusion**, and sends it to Slack before the market opens — then checks that every step actually ran.

> **Latest write-up — [What didn't work, and why](docs/2026-11-signal-validation.md)** ([한국어](docs/2026-11-signal-validation.ko.md)): nine return signals tested on S&P 500 stocks and ETFs; eight were negative, and the briefing's own rankings trailed equal weight, so they were demoted to informational.

- **Daily chain** (launchd, 06:00 + 07:30 backup): newsletters → market snapshot → LLM second opinion → daily conclusion → dashboard → event alerts → health check
- **Observability:** lock files, per-step timeouts, a 14:00 watchdog that opens and closes Jira incidents; the pipeline also records what it said each day and grades itself (paper tracking)
- **Research (`ml/`):** pre-registered studies with cost-aware evaluation and an experiment ledger — US signals, volatility, and Korean small/mid caps (DART filings). Negative results are reported too
- **Tooling:** local PostgreSQL + FastAPI read layer with CI, Bruno collections, an LLM-maintained research wiki

**Stack:** Python · Shell · launchd · yfinance · gs-quant · PyTorch · PostgreSQL · FastAPI · GitHub Actions · Slack / Jira APIs · See also [risk-lab](https://github.com/Giana0412/risk-lab).

---

## 한국어 요약

매일 아침 뉴스레터·시장 데이터를 모아 **오늘의 결론**을 Slack `#quant-brief` 로 보내는 파이프라인과, 그 위에서 하는 연구를 담은 개인 저장소다.

### 매일 도는 것

launchd 잡 `evening-chain` 이 **06:00** 에 아래 단계를 순서대로 돌린다. **07:30** 에 한 번 더 뜨지만 이미 나갔으면 바로 끝난다.

| 단계 | 하는 일 |
|---|---|
| `archive-newsletters` | Gmail 뉴스레터 수집 → 일일 다이제스트 |
| `market-snapshot` | 지수·로테이션·스크리닝·모델 북·매크로 일정 |
| `agent-review` | 모델 북 종목에 TradingAgents 세컨드 오피니언 |
| `daily-conclusion` | **오늘의 결론** 작성 → Slack |
| `dashboard-push` | 팀 대시보드(구글 시트 경유) |
| `event-alerts` | 새로 들어온 이벤트(FOMC·CPI 등) 알림 |
| `health-check` | 산출물이 다 생겼는지 점검 |

14:00 감시견(`chain-watchdog`)이 완주를 확인하고, 문제면 Slack + Jira 인시던트를 연다.

```bash
.automation/evening-chain.sh                                  # 손으로 체인 전부
touch .automation/logs/.skip-$(TZ=Asia/Seoul date +%y%m%d)     # 오늘 하루 건너뛰기
```

### 연구 (`ml/`)

| 폴더 | 무엇 |
|---|---|
| [`ml/research/`](ml/research/README.md) | 연구 하네스(누수 없는 패널·시간순 CV·비용 포함 평가·실험 장부)와 연구 기록 |
| [`ml/kr/`](ml/kr/README.md) | 한국 중소형주 — 가격 신호, DART 잠정실적 PEAD, EAR 전진 추적 ([기록](ml/kr/STUDIES.md)) |
| `ml/pead/` | 미국 실적 발표 후 drift |
| [`ml/headline-sentiment/`](ml/headline-sentiment/README.md) | 헤드라인 감성 모델 |

### 문서

| 문서 | 무엇 |
|---|---|
| [`docs/OPERATIONS.md`](docs/OPERATIONS.md) | 운영 전부 — 그 밖의 잡, 손으로 돌리기, 스크립트 지도, 설치·비밀값·작업 흐름, 데이터 위치, **겪은 함정** |
| [`.automation/NOTES.md`](.automation/NOTES.md) | 스크립트마다 왜 이렇게 만들었나 |
| [`wiki/`](wiki/index.md) | 대회 규정·자문·결정 로그·실측 결과 |
| [`tools/db/`](tools/db/README.md) · [`tools/api/`](tools/api/README.md) · [`tools/bruno/`](tools/bruno/README.md) | 로컬 PostgreSQL·DuckDB, FastAPI + CI, 외부 API 요청 모음 |
