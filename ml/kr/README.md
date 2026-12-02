# ml/kr — 한국 시장(KOSPI·KOSDAQ) 데이터 층

한국 소형·중형주 연구의 입력을 만든다. 연구 결과는 [`STUDIES.md`](STUDIES.md) (KR-1: 고전 가격 신호 5개, 통과 0 · KR-2: 잠정실적 PEAD, EAR 통과 · KR-3: 그 절반은 공시 기업 노출 · KR-4: 전진 추적 중). 계산 규칙은 순수 함수로 두고 네트워크 없이 테스트한다.

| 파일 | 내용 |
|---|---|
| `loader.py` | 상장·상장폐지 목록, 월별 point-in-time 유니버스, 소형·중형 규칙, 일봉·시총 근사, 지수, (KRX 로그인 필요) 시총·투자자별 순매수·지수 구성종목 |
| `dart.py` | DART 키 읽기 + OpenDartReader 래퍼. 키가 없으면 `DartKeyMissing` 로 발급 방법을 알려 준다 |
| `coverage.py` | 연도별 커버리지 표 → `COVERAGE.md` |
| `anomalies.py` | KR-1 연구: 고전 가격 신호 5개, 롱온리 상위 5분위 vs EW, 10bp + 거래세 |
| `pead.py` | KR-2 연구: DART 잠정실적 공시 뒤 60세션 drift, SUE·EAR 상위 5분위 롱온리 (`fetch` → `run`) |
| `ear_neutral.py` | KR-3: KR-2 EAR 초과를 크기·업종(KSIC)·모든 이벤트 기준과 비교 (`industry` → `run`) |
| `ear_live.py` | KR-4: EAR 전진 추적(페이퍼). `update` 가 목록·가격·본문을 받아 `ear_live_picks.csv` 에 덧붙이고, `report` 가 성과를 낸다. 최종 판정은 2029-04 이후 `report --final` 한 번 |
| `ear_live_picks.csv` | KR-4 매수 장부(커밋 대상, 덧붙이기만) |
| `test_kr.py` | 순수 함수 20개 (네트워크·키 없음) |

## 경로·환경

| 환경변수 | 기본값 | 내용 |
|---|---|---|
| `QA_KR_RUNS` | `<저장소 본체>/ml/kr/runs` | parquet 캐시 (gitignore). 워크트리 안에서도 본체를 가리킴 |
| `QA_KR_SLEEP` | `0.3` | 요청 간 최소 간격(초) |
| `QA_DART_KEY` | (없음) | DART 인증키. 없으면 `QA_DART_KEY_FILE`(기본 `~/.config/quant_auto/dart_key`) 첫 줄 |
| `KRX_ID` · `KRX_PW` | (없음) | pykrx 의 KRX 데이터사이트 로그인 (아래). 🔴 커밋·출력 금지 |

Python: `ml/headline-sentiment/.venv/bin/python` (pykrx 1.2.10 · finance-datareader 0.9.202 · opendartreader 0.3.3 설치). `ml/` 에서 실행한다.
`pip install` 이 pandas 를 2.3 으로 내리므로(어느 패키지가 `<3` 을 요구) 설치 뒤 `pandas==3.1.0` 을 다시 맞췄다.

```bash
cd ml
../ml/headline-sentiment/.venv/bin/python -m pytest kr/test_kr.py -q
../ml/headline-sentiment/.venv/bin/python -m kr.coverage                 # 표본 2023-01 ~ 2024-12, 첫 실행 ~15분, 이후 캐시
```

## 지금(2026-11-30) 이 기기에서 되는 것 — 프로브 결과

종목 005930, 2024-01-02 ~ 2024-01-31.

| 패키지·기능 | 결과 | 비고 |
|---|---|---|
| FDR `DataReader('005930')` | 됨, 22행 | 네이버 경유, **수정주가**(2018 액면분할 이전 값이 조정됨). 거래정지일은 OHLC 0·volume 0 행 |
| FDR `StockListing('KRX')`/`KOSPI`/`KOSDAQ` | 됨 (KOSPI 935, KOSDAQ 1,836) | 현재 상장 스냅샷: 종가·시총·상장주식수(`Stocks`). 상장일 없음, `*-DESC` 의 `ListingDate` 도 전부 NaT |
| FDR `StockListing('KRX-DELISTING')` | 됨, 4,230행 | 상장일·폐지일·사유·폐지 때 상장주식수. 보통주만 거르면 2015~2026 약 519종목 |
| FDR 상폐 종목 일봉 | 됨 (표본 4종목 모두 폐지 직전까지 가격 있음) | 생존 편향 완화의 핵심 |
| FDR 지수 `KS11`·`KQ11` | 됨, 22행 | 종가·거래대금·시총 포함 |
| pykrx `get_market_ohlcv(…, '005930')` | **됨**, 22행 | 네이버 경유라 로그인 불필요 |
| pykrx 종목 목록·시총(전종목/종목별)·투자자별 거래·지수 OHLCV·지수 목록 | **막힘** | 빈 응답(`Expecting value: line 1 column 1`). 1.2.10 은 KRX 사이트 로그인(`KRX_ID`·`KRX_PW`)을 요구하고 없으면 "KRX 로그인 실패" 를 찍는다. 계정은 만들지 않았다 |
| OpenDartReader | **키 없음** | 생성자가 `api_key` 필수. `dart.py` 가 키 없음을 명확히 알리는 경로를 테스트 |

결론:
- **로그인 없이 되는 것**: 목록(상장+폐지), 종목 일봉(폐지 포함, 수정주가), 지수 일봉.
- **로그인이 있어야 되는 것**: 정확한 일별 시총·상장주식수, 투자자별(외국인·기관·개인) 순매수, 지수 구성종목. 함수(`marcap_krx`·`investor_net_buying`·`index_constituents`)는 있고 로그인 없이는 `KrxLoginRequired` 로 멈춘다. **로그인으로는 한 번도 돌려 보지 못했다 — 첫 실행 때 점검이 필요하다.**
- 소유자가 할 일: (1) DART 키 — opendart.fss.or.kr 에서 회원가입 후 "인증키 신청/관리" 에서 무료 발급(즉시~1영업일), `~/.config/quant_auto/dart_key` 첫 줄에 키만 적고 `chmod 600`. (2) 투자자별 순매수·정확한 시총이 필요하면 data.krx.co.kr 무료 회원을 직접 만들어 `KRX_ID`·`KRX_PW` 를 환경변수로 둔다.

## 설계 결정과 한계

- **point-in-time 유니버스** (`pit_universe`): `list_date <= asof < delist_date` 만 본다. 폐지 종목은 목록에 상장·폐지일이 있다. 현재 상장 종목은 상장일이 없어 가격을 받은 뒤 `fill_list_dates` 가 첫 거래일로 채운다(첫 거래일이 표본 시작 7일 안이면 '표본 전부터 상장' 으로 두고 NaT). 표본 시작보다 오래된 상장일은 모르지만 그 기간 표본 안에서는 정확하다.
- **보통주만**: 코드 끝자리 0, 폐지 목록은 `주권·보통주`. 스팩(이름 `스팩`·`SPAC`·`기업인수목적`)은 기본 제외. 우선주·ETF·ETN·리츠 제외.
- **시장 소속은 현재 값**: KOSDAQ→KOSPI 이전 같은 이력은 못 잡는다(시장 구분이 날짜별이 아님).
- **시총은 근사** (`marcap_proxy`): 수정종가 × 한 시점 상장주식수(현재 상장은 지금, 폐지는 폐지 때). 액면분할은 수정주가가 맞춰 주지만 증자·감자·소각은 못 잡는다. 순위 구간 규칙 정도에는 쓰되 크기 팩터 연구에는 `marcap_krx`(로그인)로 바꿔 검증할 것. 오늘 상장주식수를 쓰므로 엄밀히는 약한 미래 정보다.
- **종목코드 재사용·이름 변경·합병 승계**는 처리하지 않는다. 현재 상장과 폐지 목록에 같은 코드가 있으면 현재 상장만 둔다.
- **거래정지**: volume 0 행은 `traded=False`, 종가는 직전가 이월 값. 연구에서 쓸 때 걸러야 한다.
- **상장폐지 수익**(정리매매·폐지 직전 폭락)은 가격에 남아 있는 만큼만 들어간다. 정리매매 가격이 네이버에 얼마나 있는지는 이 층에서 검증하지 않았다.

## 소형·중형 규칙

`size_band(mcap, lo=101, hi=1000, min_cap=None)` — 한 날짜의 시총 순위(1=최대, 동률은 코드 순) 101~1000위. 대형 100개와 1000위 밖(초소형)을 뺀다.
`small_mid_by_month(marcap, universe)` 는 월말마다 그날 **이하**의 마지막 거래일 시총만 쓴다(테스트로 미래 행을 바꿔도 같음을 확인). 경계 값(101·1000)은 연구 전에 정해 둔 자리표시값이며 연구에서 바꿀 때는 장부에 시도 횟수로 남긴다.

## 쓰는 법

```python
import sys; sys.path.insert(0, "<repo>/ml")
from kr import loader as L
ev = L.listing_events()                                   # 상장+폐지 목록 (하루 한 번 캐시)
codes = L.monthly_universe(ev, "2023-01-01", "2024-12-31")   # {월말: 코드 Index}
px = L.load_universe_prices(ev.code[:50])                 # {code: DataFrame}, 종목별 parquet 캐시
cap = L.marcap_matrix(px, ev)                             # 날짜×코드 시총 근사
sm = L.small_mid_by_month(cap, codes)                     # month_end, code, marcap, rank, small_mid, price_date
idx = L.load_index("KOSDAQ")                              # KQ11 일봉 지수
```

## 커버리지

`COVERAGE.md` — `python -m kr.coverage` 가 만든다 (사전 선언 표본: 2023-01-01 ~ 2024-12-31, 현재 상장 보통주 전부 + 이 기간에 폐지된 보통주).
더 긴 기간은 `--start/--end` 로 돌리되 종목당 한 번 요청이라 2,700종목에 약 15분이 걸린다. 2023 이전 폐지 종목은 표본에 없으므로 긴 기간으로 돌릴 때는 폐지 종목 범위가 `sample_events` 에서 start 이후 폐지로 제한됨에 주의(자동으로 맞춰진다).

### 커버리지 결과 (2026-11-30, 표본 2023~2024)

| 연도 | 상장(보통주·스팩 제외) | 가격 있음 | 그 해 폐지 | 폐지 중 가격 있음 | 결측 비율 | 정지(volume 0) 비율 |
|---|---|---|---|---|---|---|
| 2023 | 2,474 (KOSPI 840 · KOSDAQ 1,634) | 2,444 | 16 | 16 | 2.91% | 2.91% |
| 2024 | 2,554 (KOSPI 849 · KOSDAQ 1,705) | 2,507 | 28 | 25 | 3.65% | 3.65% |

- 가격 요청 실패 0건. 결측은 전부 "행은 있으나 volume 0"(정지·거래 없음)이다 — 행이 아예 없는 날은 없었다.
- 현재 상장인데 가격 0행인 113종목은 표본 끝(2024-12) 뒤 신규상장으로 보고 제외했다(상장일을 모른다).
- 2024 폐지 28종목 중 3종목은 가격 행이 없다 — 폐지 종목도 100% 는 아니다.
- 이 표본은 2년이라 2023 이전 폐지 종목(생존 편향이 큰 부분)은 보지 못했다. 긴 기간은 `--start/--end` 로 돌린다.
