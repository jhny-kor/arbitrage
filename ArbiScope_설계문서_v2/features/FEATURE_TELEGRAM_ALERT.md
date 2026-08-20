# Feature PRD: 텔레그램 알림

- 기능 ID: ARB-FEAT-003
- 상태: Draft

## 1. 배경
기회가 짧게 발생하므로 대시보드를 계속 보고 있기 어렵고, 기준이 낮으면 중복 알림이 과도하게 발생한다.

## 2. 목표
- 순수익률·지속시간 기준으로 알린다.
- 같은 기회는 쿨다운 동안 억제한다.
- 수익률이 크게 개선되면 재알림한다.

성공 기준:
- [ ] 탐지 후 3초 이내 전송
- [ ] 중복 알림률 1% 미만
- [ ] 텔레그램 장애가 시장 수집에 영향 없음

## 3. 대상 사용자
- 사용자: 규칙 조회
- 운영자: 규칙 생성·수정
- 관리자: 봇 토큰과 채팅방 설정

## 4. 범위
포함: 최소 순수익률, 최소 지속시간, 쿨다운, 개선 재알림, 거래소 장애 알림.

제외: 이메일, SMS, 모바일 푸시, 자동 주문 버튼.

## 5. 입력과 출력
입력: symbol, min_profit_pct, min_duration_seconds, cooldown_seconds, improvement_threshold_pct, enabled.

출력: alert_id, 상태, sent_at, 실패 사유.

## 6. 사용자 흐름
규칙 저장 → 기회 이벤트 → 지속시간·중복 검사 → 텔레그램 전송 → 결과 저장.

## 7. 기능 요구사항
- FR-1 [P0]: 심볼별 알림 규칙 CRUD
- FR-2 [P0]: `symbol+buy_exchange+sell_exchange+strategy_type` 중복 키
- FR-3 [P0]: 심볼, 거래소, 거래금액, 스프레드, 순수익률, 네트워크, 지연시간 포함
- FR-4 [P1]: 수집기 반복 실패, 정상 거래소 수 부족, DB·Redis 장애 알림

## 8. 상태와 오류 처리
상태: PENDING, SENT, RETRYING, FAILED, SUPPRESSED.

오류: TELEGRAM_TIMEOUT, TELEGRAM_RATE_LIMITED, INVALID_CHAT_ID, DUPLICATE_SUPPRESSED.

최대 3회 재시도 후 FAILED 처리.

## 9. 비기능 요구사항
- 비동기 전송
- 봇 토큰 로그 마스킹
- Telegram Rate Limit 준수
- 시장 수집 프로세스와 분리

## 10. API 및 데이터 변경
- `GET/POST /api/v1/alert-rules`
- `PATCH /api/v1/alert-rules/{id}`
- DB: `alert_rules`, `alert_history`

## 11. UI 명세
- 알림 설정 폼
- 테스트 메시지 버튼
- 최근 알림과 실패 상태

## 12. 수용 기준
- [ ] 기준 미만이면 전송하지 않는다.
- [ ] 기준을 설정 시간 이상 유지하면 한 번 전송한다.
- [ ] 쿨다운 중이면 SUPPRESSED 처리한다.
- [ ] 개선폭 이상 상승하면 재알림한다.
- [ ] 장애 시 3회 재시도한다.

## 13. 검증 계획
- 규칙 판정·중복 키 단위 테스트
- Telegram Mock
- Rate Limit·민감정보 미포함 테스트

## 14. 배포 및 롤백
- `TELEGRAM_ENABLED=false` 기본값
- 테스트 메시지 성공 후 활성화
- 장애 시 알림 기능만 독립 비활성화

## 15. 리스크와 열린 질문
- 알림 과다 → 지속시간·쿨다운
- 야간 방해 금지 시간과 사용자별 규칙은 후속 검토

## 16. 완료 정의
- [ ] CRUD, 중복 방지, 전송, 테스트, 운영 로그 완료
