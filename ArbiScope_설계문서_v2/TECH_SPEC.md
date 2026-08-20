# Technical Specification: ArbiScope

- 문서 버전: v2.0
- 작성일: 2026-06-13
- 관련 PRD: `PROJECT_PRD.md`
- 상태: Draft

## 1. 목적
20개 거래소의 시장 데이터를 수집·표준화하고, 실시간 대시보드와 아비트라지 계산 결과를 제공하는 기술 구조를 정의한다.

MVP 포함: 시장 데이터, 대시보드, VWAP·순수익, 텔레그램.

MVP 제외: 실제 주문, 실제 출금, 선물 헤지.

## 2. 현재 구조
신규 프로젝트다. 기존 업비트·OKX 자동매매 코드는 공통 어댑터 규격에 맞는 부분만 재사용한다.

주요 난점:
- 거래소별 API·심볼 차이
- WebSocket 재연결과 Rate Limit
- ARM64 호환성
- 네트워크 명칭과 컨트랙트 차이
- 실시간 데이터와 DB 저장 부하

## 3. 목표 구조

```text
Exchange WS/REST
      ↓
Collector Manager + Exchange Adapters
      ↓ normalized event
Redis Latest Cache / Stream
      ├──────────────┐
      ↓              ↓
Arbitrage Engine   History Writer
      ↓              ↓
Opportunity Cache  PostgreSQL
      ↓
FastAPI REST/WS
      ↓
Next.js Dashboard
```

후속:

```text
Arbitrage Engine
 ├─ Trade Executor (거래 키)
 └─ Withdrawal Queue → Isolated Withdrawal Executor (출금 키)
```

## 4. 기술 스택

- Frontend: Next.js, TypeScript, Tailwind CSS, TanStack Table, React Query, WebSocket
- Backend: Python 3.12, FastAPI, asyncio, Pydantic, SQLAlchemy 2, Alembic
- Exchange: CCXT + 핵심 거래소 공식 WebSocket
- Data: PostgreSQL 16, Redis 7
- Deploy: Docker Compose, Nginx/Caddy, Oracle Cloud ARM64
- Observability: JSON 로그, Prometheus, Grafana 선택

## 5. 모듈 설계

```text
arbiscope/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── collectors/adapters/
│   │   ├── arbitrage/
│   │   ├── alerts/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── repositories/
│   │   └── observability/
│   ├── tests/
│   └── alembic/
├── frontend/
│   ├── app/
│   ├── components/
│   ├── lib/
│   └── types/
├── deploy/
└── docs/
```

주요 책임:
- Collector Manager: 수집기 시작·중지·재연결·상태
- Exchange Adapter: 거래소 API 차이 격리
- Market Cache: 최신 호가·상태
- History Writer: 시세·기회 이력 비동기 저장
- Arbitrage Engine: VWAP·비용·네트워크·랭킹
- API Server: REST·WebSocket·인증
- Alert Worker: 텔레그램과 중복 방지

## 6. 인터페이스 설계

```python
from abc import ABC, abstractmethod
from typing import AsyncIterator

class BaseExchangeAdapter(ABC):
    code: str

    @abstractmethod
    async def connect(self) -> None: ...

    @abstractmethod
    async def stream_order_book(self, symbols: list[str]) -> AsyncIterator["OrderBookEvent"]: ...

    @abstractmethod
    async def fetch_order_book(self, symbol: str, limit: int = 20) -> "OrderBook": ...

    @abstractmethod
    async def fetch_ticker(self, symbol: str) -> "Ticker": ...

    @abstractmethod
    async def fetch_asset_networks(self, asset: str) -> list["AssetNetwork"]: ...

    @abstractmethod
    async def close(self) -> None: ...
```

공통 예외:
- ExchangeConnectionError
- ExchangeRateLimitError
- ExchangeAuthenticationError
- ExchangeMaintenanceError
- ExchangeInvalidDataError
- ExchangeUnsupportedFeatureError

기본 타임아웃:
- REST 5초
- 초기 연결 10초
- heartbeat 20~30초

## 7. 데이터 모델

### MarketQuote
- exchange, symbol
- bid, bid_qty, ask, ask_qty, last, volume_24h
- source_timestamp, received_timestamp, latency_ms
- status

### OrderBook
- bids 내림차순
- asks 오름차순
- sequence_id, source_timestamp

### ArbitrageOpportunity
- symbol, trade_amount
- buy/sell exchange, buy/sell VWAP
- gross spread, 비용 상세, estimated profit
- strategy type, common networks
- applied fx rate (pair, rate, source, as_of) — KRW 미포함 조합은 null
- valid, invalid reason, calculation version

정밀도:
- 애플리케이션 Decimal
- DB NUMERIC(38,18)
- JSON 숫자 문자열
- UTC timezone-aware datetime

## 8. 데이터베이스 설계

> 컬럼 수준 스키마와 무료 DB 후보 비교는 `references/DATABASE_SCHEMA.md`.

주요 테이블:
- exchanges
- exchange_symbols
- market_snapshots
- asset_networks
- fee_profiles
- arbitrage_opportunities
- alert_rules
- alert_history
- system_settings
- audit_logs

주요 인덱스:
- market_snapshots(exchange_id, symbol_id, received_timestamp desc)
- arbitrage_opportunities(symbol, detected_at desc)
- arbitrage_opportunities(valid, estimated_profit_pct desc)
- alert_history(dedup_key, sent_at desc)

보존:
- market_snapshots 7일
- opportunities·alerts 1년
- audit_logs 3년 이상

## 9. 캐시 설계

| 키 | 값 | TTL |
|---|---|---:|
| `market:{exchange}:{symbol}` | 최신 MarketQuote | 10초 |
| `book:{exchange}:{symbol}` | 최신 OrderBook | 10초 |
| `exchange-status:{exchange}` | 상태 | 60초 |
| `opportunity:{symbol}:{amount}` | 상위 기회 | 10초 |
| `settings:runtime` | 런타임 설정 | 5분 |
| `alert-dedup:{key}` | 마지막 알림 | 쿨다운 |

Redis 장애 시 API는 DB 마지막값을 stale로 반환할 수 있으나 실시간 계산은 중지한다.

## 10. 비동기 처리
- 거래소별 독립 asyncio task
- 이력은 1초 또는 100건 단위 배치 저장
- DB 장애 시 제한된 메모리 버퍼
- 알림은 별도 worker
- 동일 데이터 버전 중복 계산 방지
- 출금은 후속 버전에서 consumer group 기반 내부 큐 사용

## 11. 상태 머신

거래소:
```text
DISABLED → CONNECTING → HEALTHY
                    ├→ STALE
                    ├→ RATE_LIMITED
                    ├→ DEGRADED
                    └→ DISCONNECTED
```

기회:
```text
DETECTED → VALIDATING → VALID → EXPIRED
                      └→ INVALID
```

출금:
```text
REQUESTED → VALIDATING → WAITING_APPROVAL → APPROVED
→ PROCESSING → TXID_ISSUED → BLOCKCHAIN_CONFIRMING → DEPOSIT_DETECTED → COMPLETED
분기 상태: REJECTED · FAILED · DELAYED · MANUAL_REVIEW
```
출금 상태의 정본은 `features/FEATURE_APPROVED_WITHDRAWAL.md` §8이다.

## 12. 오류 처리

재시도 가능:
- 네트워크 타임아웃
- 429
- 일시적 5xx
- WebSocket 종료

재시도 불가:
- 인증 실패
- 잘못된 심볼
- 지역 제한
- 미지원 기능
- 치명적 스키마 불일치

격리:
- 거래소별 회로 차단기
- 수집기 독립 태스크
- 알림 worker 분리
- 출금 서비스 완전 분리

## 13. 보안 설계

> 인증·접근 모델 상세(개인 단독 사용 기준, `AUTH_MODE` 단계 승급)는 `references/AUTH_AND_ACCESS.md`.

- 인증: `AUTH_MODE`=none(MVP, VPN/터널 뒤 단일 사용자) / token / rbac(거래·출금 단계)
- USER/OPERATOR/ADMIN (rbac 단계)
- 관리자 TOTP (출금 단계 필수)
- 운영 비밀정보는 Secret Manager 또는 Docker Secret
- TLS
- 민감 DB 값 암호화 검토
- append-only 감사 로그
- actor, IP, request_id, before/after 기록

## 14. 성능 설계
- 초당 500개 이상 시장 이벤트
- UI 전송 250~500ms 단위 배치
- 기본 호가 깊이 20
- 20개 거래소 기준 380개 방향 조합
- 5개 심볼 기준 최대 1,900 조합
- 상위 100개 결과만 캐시

예상 병목:
- 빈번한 WebSocket 메시지
- 원시 데이터 DB 쓰기
- 프론트엔드 리렌더링
- 네트워크 메타데이터 호출

## 15. 관측성

> 상세 명세(메트릭 타입·라벨, Grafana 패널, PromQL 알림 규칙, SLO)는 `references/OBSERVABILITY_SPEC.md`.

로그 필드:
- request_id, exchange, symbol, latency_ms, error_code

메트릭:
- collector_messages_total
- collector_errors_total
- exchange_latency_ms
- stale_quotes_total
- reconnect_total
- opportunity_count
- alert_sent_total
- api_request_duration

알림:
- 정상 거래소 수 부족
- stale 비율 30% 초과
- DB·Redis 장애
- API 5xx 증가
- 메모리·디스크 임계치

## 16. 테스트 전략
- 단위: 정규화, VWAP, 비용, 상태, 네트워크, 중복 알림
- 통합: Mock 거래소, Redis, PostgreSQL, FastAPI, WebSocket
- 계약: 거래소 응답 fixture — 상세 명세는 `references/ADAPTER_CONTRACT_TESTS.md`
- 부하: 500~1,000 이벤트/초, 100 WS 클라이언트
- 장애: 네트워크 단절, Redis 재시작, DB 지연, Rate Limit

## 17. 배포

Docker 서비스:
```text
frontend
api
collector
arbitrage-engine
alert-worker
postgres
redis
nginx
```

환경변수:
```env
APP_ENV=development
APP_TIMEZONE=Asia/Seoul
DATABASE_URL=
REDIS_URL=
DEFAULT_SYMBOLS=BTC/USDT,BTC/KRW
DEFAULT_TRADE_AMOUNT=1000
MARKET_STALE_MS=3000
ARBITRAGE_INTERVAL_MS=500
MIN_PROFIT_PCT=0.70
SAFETY_MARGIN_PCT=0.10
TELEGRAM_ENABLED=false
TRADING_ENABLED=false
WITHDRAWAL_ENABLED=false
EMERGENCY_STOP=true
AUTH_MODE=none
PUBLIC_EXPOSURE=false
```

헬스체크:
- Liveness: 프로세스 응답
- Readiness: Redis·DB·최소 수집기 정상

## 18. 롤백
- 기능 플래그 비활성화
- 오류 어댑터 비활성화
- 이전 이미지 태그 배포
- DB 마이그레이션 롤백
- Redis 캐시 제거 후 정합성 확인

## 19. 대안 검토

| 대안 | 장점 | 단점 | 결정 |
|---|---|---|---|
| CCXT REST만 사용 | 단순 | 지연 | 보조 |
| CCXT Pro | 공통 WS | 비용·호환성 | 검토 |
| 공식 WS 직접 구현 | 성능 | 구현량 | 핵심 거래소 |
| 단일 프로세스 | 단순 | 장애 전파 | 초기만 |
| 마이크로서비스 | 격리 | 운영 복잡 | 단계적 |
| TimescaleDB | 시계열 편리 | 운영 추가 | 후속 |

## 20. 열린 질문
- [ ] collector와 API를 처음부터 분리할 것인가?
- [ ] Redis Streams를 MVP부터 사용할 것인가?
- [ ] 원시 호가 전체를 저장할 것인가?
- [ ] 20개 거래소 모두 공식 WebSocket을 직접 구현할 것인가?
