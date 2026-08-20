# Feature PRD: 승인형 자산 출금·전송

- 기능 ID: ARB-FEAT-004
- 상태: Future / MVP 제외

## 1. 배경
자동 출금은 주소 오입력, 네트워크 불일치, 키 유출, 트래블룰, 출금 지연 위험이 크다.

## 2. 목표
- 화이트리스트 주소만 사용한다.
- 관리자 2차 승인 없이는 실행하지 않는다.
- 출금용 키를 웹 서버와 분리한다.
- 모든 상태와 TXID를 감사 로그로 남긴다.

성공 기준:
- [ ] 승인 없는 출금 0건
- [ ] 화이트리스트 외 출금 0건
- [ ] 출금 키 노출 0건
- [ ] 긴급 정지 중 실행 0건

## 3. 대상 사용자
- 일반 사용자: 접근 불가
- 운영자: 상태 조회
- 관리자: 준비·승인·취소
- 내부 출금 서비스: 실행만 가능

## 4. 범위
포함: 준비, 화이트리스트, 네트워크·수수료 검증, 2차 승인, 별도 실행 서비스, TXID·입금 추적, 한도, 긴급 정지.

제외: 임의 주소, 무제한 출금, 승인 없는 자동 출금, 규정 우회.

## 5. 입력과 출력
입력: source/destination exchange, asset, network, amount, whitelist_id, opportunity_id, approval token.

출력: withdrawal_id, status, fee, net_amount, txid, timestamps, failure reason.

## 6. 사용자 흐름
후보 준비 → 입출금·네트워크 검사 → 화이트리스트 조회 → 관리자 확인 → 2차 승인 → 내부 큐 → 출금 서비스 재검증 → API 호출 → TXID·입금 추적.

## 7. 기능 요구사항
- FR-1 [P0]: 거래소+자산+네트워크+주소+메모가 모두 일치해야 한다.
- FR-2 [P0]: 관리자 2차 인증, 승인 유효시간 5분, 승인 후 값 변경 금지.
- FR-3 [P0]: 건당·일일·자산별·거래소별 한도.
- FR-4 [P0]: 입출금 활성, 최소 출금량, 수수료, 예상 수익, 긴급 정지 재검증.
- FR-5 [P0]: 상태 타임라인과 감사 로그.

## 8. 상태와 오류 처리
상태: REQUESTED, VALIDATING, WAITING_APPROVAL, APPROVED, PROCESSING, TXID_ISSUED, BLOCKCHAIN_CONFIRMING, DEPOSIT_DETECTED, COMPLETED, REJECTED, FAILED, DELAYED, MANUAL_REVIEW.

오류: WHITELIST_MISMATCH, NETWORK_MISMATCH, LIMIT_EXCEEDED, APPROVAL_EXPIRED, EMERGENCY_STOP_ACTIVE, EXCHANGE_REJECTED.

출금 실행 응답이 불확실하면 자동 재출금하지 않고 MANUAL_REVIEW로 전환한다.

## 9. 비기능 요구사항
- 별도 컨테이너·고정 IP·외부 접근 차단
- 출금 키 최소 권한
- 민감정보 암호화와 로그 마스킹
- Idempotency-Key 필수

## 10. API 및 데이터 변경
- `POST /api/v1/withdrawals/prepare`
- `POST /api/v1/withdrawals/{id}/approve`
- `POST /internal/v1/withdrawals/{id}/execute`
- `GET /api/v1/withdrawals/{id}`
- DB: `withdrawal_whitelist`, `withdrawal_requests`, `withdrawal_events`, `audit_logs`

## 11. UI 명세
- 주소·네트워크·메모 강조
- 수수료·도착수량·위험 경고
- 2차 인증과 상태 타임라인

## 12. 수용 기준
- [ ] 화이트리스트 외 주소는 실행 거부된다.
- [ ] 긴급 정지 중 실행 요청은 거부된다.
- [ ] 승인 후 값이 변경되면 승인이 무효화된다.
- [ ] 응답 불확실 시 자동 중복 요청하지 않는다.
- [ ] TXID가 감사 로그에 저장된다.

## 13. 검증 계획
Mock 출금, 승인 만료, 한도 초과, 중복 실행, 네트워크 불일치, 긴급 정지, 감사 로그 테스트.

## 14. 배포 및 롤백
- `WITHDRAWAL_ENABLED=false` 기본값
- Mock → 소액 수동 → 거래소별 순차 활성화
- 장애 시 서비스 중지, 키 폐기, 한도 0 처리

## 15. 리스크와 열린 질문
- 주소·네트워크 오류와 키 유출은 치명적이므로 승인형 이상으로 자동화하지 않는 선택도 유지한다.
- 승인 수단과 거래소별 컨테이너 분리 수준은 보안 검토 후 결정한다.

## 16. 완료 정의
- [ ] 보안 검토, Mock, 2차 인증, 화이트리스트, 긴급 정지, 소액 검증 완료
