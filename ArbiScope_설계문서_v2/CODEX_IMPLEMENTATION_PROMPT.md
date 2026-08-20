# Codex 구현 지시서: ArbiScope

## 문서 읽기 순서
1. `PROJECT_PRD.md`
2. `features/FEATURE_MARKET_DASHBOARD.md`
3. `features/FEATURE_ARBITRAGE_ENGINE.md`
4. `features/FEATURE_TELEGRAM_ALERT.md`
5. `TECH_SPEC.md`
6. `API_SPEC.md`

`FEATURE_APPROVED_WITHDRAWAL.md`는 후속 참고용이며 MVP에서는 구현하지 않는다.

## 1차 구현 범위
- Phase 0과 Phase 1
- Upbit, Binance, OKX, Bybit
- BTC/USDT, Upbit BTC/KRW
- FastAPI, Next.js, Redis, PostgreSQL, Docker Compose
- 공통 거래소 어댑터
- WebSocket 우선, REST 폴백
- ask, bid, last, 거래량, 지연시간, 상태
- 최저 ask·최고 bid 하이라이트
- stale 제외
- REST·WebSocket API
- pytest, README, env.example

## 절대 제약
- 모든 금액은 Decimal
- 실제 주문·출금 호출 금지
- `TRADING_ENABLED=false`
- `WITHDRAWAL_ENABLED=false`
- `EMERGENCY_STOP=true`
- 비밀키를 코드·로그·프론트엔드에 노출 금지
- 거래소 장애가 전체 프로세스를 종료시키면 안 됨
- 인증/로그인 시스템 구현 금지 — MVP는 VPN/터널 뒤 단일 사용자(`AUTH_MODE=none`), 공인망 미노출 전제(`references/AUTH_AND_ACCESS.md`)
- 요구사항을 임의 확장하지 말고 미확정 사항은 TODO로 기록

## 작업 방식
1. 저장소 구조와 구현 계획을 먼저 제시한다.
2. 작은 단위로 구현한다.
3. 단계별 테스트를 실행한다.
4. 실패를 수정한 뒤 다음 단계로 진행한다.
5. 완료 시 파일 목록, 실행 명령, 테스트 결과, 남은 TODO를 정리한다.

## 완료 조건
- `docker compose up -d`
- `/api/v1/health`
- `/api/v1/exchanges`
- `/api/v1/markets/latest?symbol=BTC/USDT`
- `/ws/markets`
- 실시간 가격 표
- 최저 ask·최고 bid 강조
- stale·오류 표시
- 한 거래소 실패 시 나머지 정상
- 테스트 통과
- 주문·출금 기능 미구현 또는 완전 비활성
