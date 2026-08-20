# Feature PRD: 실시간 거래소 가격 대시보드

- 기능 ID: ARB-FEAT-001
- 상태: Draft
- 관련 문서: `../PROJECT_PRD.md`

## 1. 배경
여러 거래소를 개별 확인해야 하고, 마지막 체결가와 실제 매수·매도 호가가 달라 정확한 비교가 어렵다.

## 2. 목표
- 거래소별 ask, bid, 거래량, 지연시간을 한 화면에 표시한다.
- 최저 ask와 최고 bid를 강조한다.
- stale·오류·점검 상태를 명확히 표시한다.

성공 기준:
- [ ] 4개 거래소 가격이 평균 1초 이내 반영된다.
- [ ] 3초 초과 데이터가 자동 제외된다.
- [ ] 한 거래소 장애 시 나머지는 계속 갱신된다.

## 3. 대상 사용자
- 일반 사용자: 조회·필터·정렬
- 운영자: 거래소 활성화·stale 기준 변경
- 관리자: 전역 긴급 정지·비공개 설정

## 4. 범위

포함:
- [x] Upbit, Binance, OKX, Bybit
- [x] BTC/USDT, BTC/KRW
- [x] ask, bid, last, 거래량, 지연시간
- [x] 최저·최고 하이라이트
- [x] WebSocket 및 REST 폴백

제외:
- [ ] 실제 주문
- [ ] 실제 출금
- [ ] 고급 차트

## 5. 입력과 출력

입력:
| 항목 | 타입 | 기본값 | 검증 |
|---|---|---|---|
| symbol | string | BTC/USDT | 지원 심볼 |
| trade_amount | decimal string | 1000 | 양수 |
| include_stale | boolean | false | boolean |
| stale_ms | integer | 3000 | 500~30000 |

출력:
- exchange, bid, ask, last, volume_24h
- source_timestamp, received_timestamp, latency_ms
- status, is_lowest_ask, is_highest_bid
- (스냅샷 단위) 적용 USDT/KRW 환율 fx_rate(pair·rate·source·as_of) — KRW↔USDT 교차 비교 검증용

## 6. 사용자 흐름
1. 사용자가 대시보드에 접속한다.
2. 서버가 최신값을 반환한다.
3. WebSocket으로 변경값을 전송한다.
4. 프론트엔드는 변경된 행과 최저·최고 표시를 갱신한다.

예외:
- 연결 실패 → DEGRADED → 재연결 → stale 초과 시 계산 제외
- 비정상 가격 → 이벤트 폐기 → 오류 로그 → 마지막 정상값 stale 표시

## 7. 기능 요구사항
- FR-1 [P0]: 활성 거래소의 ask, bid, last, 거래량을 표시한다.
- FR-2 [P0]: 정상·최신 데이터 중 최저 ask와 최고 bid를 강조한다.
- FR-3 [P0]: HEALTHY, STALE, DEGRADED, RATE_LIMITED, MAINTENANCE, DISCONNECTED, DISABLED 상태를 표시한다.
- FR-4 [P1]: 거래소·지역·상태·가격·거래량·지연시간 필터와 정렬을 제공한다.

## 8. 상태와 오류 처리

오류 코드:
| 코드 | 상황 | 재시도 |
|---|---|---:|
| MARKET_TIMEOUT | 응답시간 초과 | O |
| MARKET_RATE_LIMITED | 호출 제한 | O |
| MARKET_INVALID_DATA | 비정상 데이터 | 조건부 |
| MARKET_DISCONNECTED | 연결 종료 | O |

재시도: 1초부터 최대 60초 지수 백오프와 jitter 적용.

## 9. 비기능 요구사항
- 20개 거래소 × 5개 심볼 지원
- Decimal 사용
- 표 렌더링 100ms 이내 목표
- 키보드 정렬·필터 지원
- 공개 시세 수집기에 비밀키 사용 금지

## 10. API 및 데이터 변경
- `GET /api/v1/markets/latest`
- `GET /api/v1/exchanges`
- `WS /ws/markets`
- Redis: `market:{exchange}:{symbol}` TTL 10초
- DB: `exchanges`, `exchange_symbols`, `market_snapshots`

## 11. UI 명세
- SymbolSelector
- TradeAmountSelector
- BestPriceCards
- ExchangeMarketTable
- ExchangeStatusBadge
- LastUpdatedIndicator

## 12. 수용 기준
- [ ] Given Binance ask가 최저일 때, When 데이터가 갱신되면, Then 최저 매수 배지가 표시된다.
- [ ] Given OKX bid가 최고일 때, Then 최고 매도 배지가 표시된다.
- [ ] Given Upbit 데이터가 3초 초과일 때, Then stale 표시 후 비교에서 제외된다.
- [ ] Given Bybit 연결이 끊겼을 때, Then 나머지 거래소는 정상 갱신된다.

## 13. 검증 계획
- 단위: 심볼 정규화, stale 판정, 최저·최고 선택
- 통합: Mock WebSocket, Redis, FastAPI WebSocket
- 장애: 연결 종료, 429, 빈 호가, 비정상 JSON
- 수동: 실제 거래소 웹 화면과 가격 대조

## 14. 배포 및 롤백
- `MARKET_DASHBOARD_ENABLED=true`
- 거래소별 기능 플래그 제공
- 가격 필드 매핑 오류 또는 5xx 2% 초과 시 해당 어댑터 비활성화

## 15. 리스크와 열린 질문
- 메시지 포맷 변경 → 계약 테스트
- 브라우저 이벤트 과다 → 250~500ms 배치 갱신
- 거래소별 stale 기준 차이 → 개별 설정 지원 검토

## 16. 완료 정의
- [ ] 구현·테스트·README 완료
- [ ] 4개 거래소 실제 데이터 검증
- [ ] 장애 격리와 롤백 검증
