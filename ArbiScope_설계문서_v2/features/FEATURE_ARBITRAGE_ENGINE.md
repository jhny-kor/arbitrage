# Feature PRD: 아비트라지 기회 계산 엔진

- 기능 ID: ARB-FEAT-002
- 상태: Draft
- 전략 카탈로그(전송/재고/김치프리미엄/삼각/펀딩): `../references/ARBITRAGE_STRATEGIES.md`

## 1. 배경
단순 최저가·최고가 비교는 호가 깊이, 수수료, 환율, 출금비를 반영하지 않아 거짓 기회를 만든다.

## 2. 목표
- 기준 거래금액별 VWAP를 계산한다.
- 표면 스프레드와 예상 순수익을 분리한다.
- 무효 사유와 추정 비용 항목을 표시한다.

성공 기준:
- [ ] VWAP 오차 0.01% 이내
- [ ] 20개 거래소 전체 조합 계산 500ms 이내
- [ ] stale·유동성 부족·네트워크 불일치 조합 제외

## 3. 대상 사용자
- 사용자: 결과 조회
- 운영자: 수수료·실행 버퍼·안전마진 설정
- 관리자: 엔진 전역 활성화

## 4. 범위
포함:
- [x] 모든 매수·매도 거래소 조합
- [x] VWAP, 수수료, 실행 버퍼, 환산, 안전마진 (호가 깊이 슬리피지는 VWAP에 포함)
- [x] TRANSFER·INVENTORY 전략 구분
- [x] 순수익 랭킹

제외:
- [ ] 실제 주문·출금
- [ ] 선물 헤지 실행
- [ ] 세금 계산

## 5. 입력과 출력
입력: symbol, trade_amount, order books, fee profile, fx rate, safety margin, strategy type.

출력: buy/sell exchange, buy/sell VWAP, gross spread, 비용 상세, estimated profit, common networks, applied fx rate(pair·rate·source·as_of), valid, invalid reason, calculation version.

## 6. 사용자 흐름
시장 데이터 갱신 → 유효 거래소 필터 → 모든 조합 생성 → 양쪽 VWAP 계산 → 비용 차감 → 네트워크 검사 → 순수익률 정렬 → Redis·DB 저장.

## 7. 기능 요구사항
- FR-1 [P0]: trade_amount(quote/USDT 기준)만큼 매수 거래소 ask를 순차 소진해 체결 수량 Q와 매수 VWAP를 구하고, 동일 수량 Q를 매도 거래소 bid에 소진해 매도 VWAP를 구한다(매수 수량 = 매도 수량).
- FR-2 [P0]: 동일 거래소, stale, 비활성, 최소금액 미달 조합을 제외한다.
- FR-3 [P0]: 통화가 다른 마켓(KRW↔USDT)은 실시간 USDT/KRW로 USDT 환산가로 정규화한 뒤 비교한다.
- FR-4 [P0]: 매수·매도 수수료, 출금비, 환율, 실행 안전버퍼, 안전마진을 차감한다. 호가 깊이 슬리피지는 VWAP에 이미 포함되므로 중복 차감하지 않는다.
- FR-5 [P0]: TRANSFER는 공통 입출금 네트워크가 필수다.
- FR-6 [P1]: 순수익률, 순수익금액, 지연시간 순으로 랭킹한다.

## 8. 상태와 오류 처리
상태: DETECTED, VALIDATING, VALID, INVALID, EXPIRED.

무효 사유:
- STALE_DATA
- INSUFFICIENT_LIQUIDITY
- NO_COMMON_NETWORK
- DEPOSIT_DISABLED
- WITHDRAW_DISABLED
- MISSING_FEE_DATA
- MISSING_FX_RATE
- MIN_ORDER_NOT_MET
- NEGATIVE_PROFIT

## 9. 비기능 요구사항
- Decimal 기반 순수 함수 중심 설계
- 입력 데이터 버전과 계산식 버전 저장
- 단위 테스트 커버리지 90% 목표
- 동일 입력은 동일 결과 반환

## 10. API 및 데이터 변경
- `GET /api/v1/opportunities`
- `WS /ws/opportunities`
- DB: `arbitrage_opportunities`, `fee_profiles`, `asset_networks`
- Redis: `opportunity:{symbol}:{amount}` TTL 10초

## 11. UI 명세
- 최적 조합 카드
- 비용 상세 팝오버
- 무효 사유·전략·estimated 배지
- 거래금액별 탭

## 12. 수용 기준
- [ ] 1호가 잔량이 부족하면 여러 호가로 VWAP를 계산한다.
- [ ] 전체 잔량 부족 시 INSUFFICIENT_LIQUIDITY를 반환한다.
- [ ] stale 데이터는 조합에서 제외한다.
- [ ] 공통 네트워크가 없으면 TRANSFER를 무효 처리한다.
- [ ] 비용 차감 후 음수이면 NEGATIVE_PROFIT로 처리한다.

## 13. 검증 계획
- 단위: VWAP, 수수료, 환산, 네트워크 매칭, 랭킹
- 통합: Redis 입력 → 계산 → API·DB 출력
- 장애: 누락 환율, 0 가격, 큰 숫자, 동시 갱신
- 수동: 스프레드시트 계산과 대조

## 14. 배포 및 롤백
- `ARBITRAGE_ENGINE_ENABLED=true`
- 주문 전달 플래그는 별도 false
- 계산식 버전을 저장하고 오류 시 이전 버전으로 전환

## 15. 리스크와 열린 질문
- 수수료 부정확 → API 조회와 estimated 표시
- 전송시간 위험 → 안전마진과 재고형 우선
- 환율 왜곡 → 다중 출처 검토

## 16. 완료 정의
- [ ] 엔진·테스트·API·UI 연동 완료
- [ ] 비용 상세와 무효 사유 표시
