# 거래소 어댑터 계약 테스트(Contract Test) 명세

- 문서 버전: v0.1 (Draft)
- 작성일: 2026-06-13
- 분류: Reference (테스트 명세)
- 관련 문서: `../TECH_SPEC.md` §6(BaseExchangeAdapter)·§7(데이터 모델)·§16(테스트 전략), `../API_SPEC.md` §13(계약 테스트), `./EXCHANGE_TRANSFER_GUIDE.md`

> 목적: 각 거래소 어댑터가 **원시 응답 → 표준 모델**로 동일하게 매핑하는지 고정(lock)한다. 거래소 API 포맷이 바뀌면 **운영 전에 테스트가 먼저 깨지게** 해서 잘못된 시세·계산을 막는다. 네트워크 없이 **저장된 fixture**로 돌리는 결정적(deterministic) 테스트다.

---

## 1. 계약의 정의

계약 = `BaseExchangeAdapter`(TECH_SPEC §6)의 입력/출력 규약. 각 메서드의 **원시 응답 샘플**과 **기대 표준 출력**을 짝지어 검증한다.

| 메서드 | 원시 입력(fixture) | 표준 출력 | 핵심 불변식 |
|---|---|---|---|
| `stream_order_book` | WS 메시지 시퀀스 | `OrderBookEvent` | 시퀀스 단조 증가, bids/asks 정렬 |
| `fetch_order_book` | REST 응답 | `OrderBook` | bids 내림차순, asks 오름차순 |
| `fetch_ticker` | REST 응답 | `Ticker`/`MarketQuote` | ask·bid 존재, last≠가격기준 |
| `fetch_asset_networks` | REST 응답 | `list[AssetNetwork]` | 네트워크 코드·메모필요·확인수 |

---

## 2. Fixture 디렉터리 레이아웃

```text
backend/tests/fixtures/exchanges/
├── upbit/
│   ├── fetch_order_book.btc_krw.raw.json        # 거래소 원시 응답
│   ├── fetch_order_book.btc_krw.expected.json   # 기대 표준 출력
│   ├── stream_order_book.btc_krw.raw.jsonl      # WS 메시지 시퀀스(줄단위)
│   ├── fetch_ticker.btc_krw.raw.json
│   ├── fetch_asset_networks.btc.raw.json
│   └── _edge/                                    # 엣지·오류 케이스
│       ├── empty_book.raw.json
│       ├── crossed_book.raw.json
│       └── malformed.raw.json
├── binance/ ...
├── okx/ ...
└── bybit/ ...
```

규칙:
- `*.raw.*` = 거래소에서 **실제 캡처**한 응답(키·민감정보 제거). `*.expected.json` = 표준 모델 직렬화.
- 숫자는 **문자열**로 보관(부동소수 금지). 시각은 ISO8601 UTC.
- 캡처 메타(거래소 API 버전·캡처일·엔드포인트)를 파일 상단 주석 또는 `_meta` 필드에 기록.

---

## 3. 메서드별 계약 단언(assertions)

### 3.1 order book (REST·WS 공통)
- [ ] `bids`는 가격 **내림차순**, `asks`는 **오름차순** 정렬
- [ ] bids 최고가 < asks 최저가 (정상). crossed면 엣지 처리로 분기
- [ ] 모든 가격·수량이 Decimal 문자열로 무손실 파싱(예: `1e-8`·`0.000010` 보존)
- [ ] `source_timestamp`(거래소 제공)와 `received_timestamp`(수신) **분리**
- [ ] WS: `sequence_id` 단조 증가, gap 시 재동기 신호
- [ ] 깊이 limit 준수(기본 20)

### 3.2 ticker / quote
- [ ] `ask`·`bid`·`ask_qty`·`bid_qty` 존재(가격 기준은 last 아님)
- [ ] `volume_24h` 매핑
- [ ] `last`는 표시용으로만 유지

### 3.3 심볼 정규화
- [ ] 거래소 심볼 ↔ 표준 심볼 양방향 매핑
  - Upbit `KRW-BTC` ↔ `BTC/KRW`, `USDT-BTC` ↔ `BTC/USDT`
  - Binance `BTCUSDT` ↔ `BTC/USDT`
  - OKX `BTC-USDT` ↔ `BTC/USDT`
  - Bybit `BTCUSDT`(category=spot) ↔ `BTC/USDT`
- [ ] 미지원 심볼은 `ExchangeUnsupportedFeatureError`/명시적 제외

### 3.4 상태 매핑
- [ ] 거래소 응답·예외를 표준 상태로: HEALTHY/STALE/RATE_LIMITED/MAINTENANCE/DISCONNECTED/DISABLED (PROJECT_PRD §10)
- [ ] 오래된 `source_timestamp` → STALE 판정(기본 3초)

### 3.5 asset_networks (전송 설계 입력)
- [ ] 네트워크 코드 표준화(예: `USDT-TRC20`), 메모/태그 필요 여부
- [ ] 입금/출금 활성 플래그, 최소 출금량, 확인 수, 컨트랙트 주소
- [ ] 값은 `EXCHANGE_TRANSFER_GUIDE.md` §9 데이터 모델(`asset_networks`)로 흡수, 하드코딩 금지

---

## 4. 거래소별 캡처 포인트(quirks)

각 어댑터 fixture가 **반드시 포함**해야 할 거래소 특이사항.

| 거래소 | 캡처해야 할 특이사항 |
|---|---|
| **Upbit** | `KRW-BTC` 심볼, ms epoch 타임스탬프, orderbook `units`(호가 묶음) 구조, WS SIMPLE/DEFAULT 포맷, KRW 마켓(환산 대상) |
| **Binance** | `BTCUSDT` 심볼, depth diff 스트림과 snapshot 동기화, `bookTicker`, `config/getall`의 `networkList` |
| **OKX** | `BTC-USDT` instId, `books` 채널, ts가 **ms 문자열**, `ccy`별 체인 목록 |
| **Bybit** | `category=spot`, `orderbook.50` 토픽, ts 단위, retCode 오류 코드 |

> 신규 거래소 추가 시 본 표에 한 행을 채우고, 최소 `fetch_order_book`·`fetch_ticker` fixture 한 쌍을 등록해야 머지 가능.

---

## 5. 엣지·오류 fixture (필수)

`_edge/` 아래에 거래소별로 캡처/합성한다.

- [ ] 빈 호가(bids/asks 비어있음) → INSUFFICIENT_LIQUIDITY 연결
- [ ] crossed book(bid ≥ ask) → 폐기 + `ExchangeInvalidDataError`
- [ ] stale(오래된 ts) → STALE
- [ ] rate limit 응답(429/거래소 코드) → `ExchangeRateLimitError`, 재시도 가능
- [ ] maintenance/점검 → `ExchangeMaintenanceError`
- [ ] malformed JSON·필드 누락 → 폐기 + 오류 ID 로그(프로세스 미중단)
- [ ] 과학표기/0/음수/초대형 수 → Decimal 무손실·검증
- [ ] 메모 필요 자산인데 메모 누락 → 검증 실패

---

## 6. 테스트 구조(pytest 예시)

```python
@pytest.mark.parametrize("exchange", ["upbit", "binance", "okx", "bybit"])
def test_fetch_order_book_contract(exchange):
    raw = load_fixture(exchange, "fetch_order_book.btc_usdt.raw.json")
    expected = load_fixture(exchange, "fetch_order_book.btc_usdt.expected.json")
    book = adapters[exchange].parse_order_book(raw)         # 순수 파싱(네트워크 없음)
    assert serialize(book) == expected                     # 표준 출력 일치
    assert is_sorted_desc(book.bids) and is_sorted_asc(book.asks)
    assert all(isinstance(x.price, Decimal) for x in book.bids + book.asks)
```

- 어댑터는 **파싱(순수 함수)** 과 **I/O(네트워크)** 를 분리해야 fixture로 파싱만 검증 가능.
- 통합 테스트는 Mock 서버(WS/REST)로 별도(`TECH_SPEC.md` §16).

---

## 7. Fixture 갱신·버전 정책

- 거래소 API 변경 의심 시: 최신 응답 재캡처 → `*.raw.*` 갱신 → 기대 출력 재생성 → diff 리뷰.
- **`expected.json` 변경은 반드시 코드리뷰**(무심코 깨진 매핑을 정답으로 굳히는 것 방지).
- fixture에 캡처일·API 버전 기록. 정기적으로 라이브 응답과 대조하는 스모크 테스트 별도 운영(선택).
- 계약 테스트 실패 = 해당 어댑터 **롤백/비활성** 트리거(PROJECT_PRD §14, FEATURE_MARKET_DASHBOARD §14).

---

## 8. 수용 기준

- [ ] MVP 4개 거래소 각각 `fetch_order_book`·`fetch_ticker`·`stream_order_book`·`fetch_asset_networks` fixture 쌍 보유
- [ ] §3 단언 전부 통과(정렬·Decimal·타임스탬프 분리·심볼·상태)
- [ ] §5 엣지 케이스가 프로세스를 중단시키지 않고 표준 오류로 매핑
- [ ] `expected.json`이 API 응답 스키마(Decimal 문자열·UTC)와 일치
- [ ] 신규 거래소는 본 명세의 fixture 등록 없이 머지 불가(CI 게이트)

## 9. 열린 질문

- [ ] WS 재동기(snapshot+diff) 시나리오를 fixture로 어디까지 재현할 것인가?
- [ ] 라이브 스모크 테스트 주기와 알림 임계는?
- [ ] CCXT 경유 어댑터와 공식 WS 직접 어댑터의 계약을 동일 fixture로 검증할 것인가?
