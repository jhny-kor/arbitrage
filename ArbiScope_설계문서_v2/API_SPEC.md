# API Specification: ArbiScope

- 문서 버전: v2.0
- Base URL: `/api/v1`
- 시간: UTC ISO 8601
- 정밀 숫자: JSON 문자열

## 1. 공통 규칙

헤더:
```http
Content-Type: application/json
X-Request-ID: uuid
Authorization: Bearer <token>
```

역할: USER, OPERATOR, ADMIN.

> MVP(`AUTH_MODE=none`, VPN/터널 뒤 단일 사용자)에서는 `Authorization` 생략 가능하며 단일 운영자로 처리한다. 아래 엔드포인트의 역할 컬럼은 거래·출금 단계(`AUTH_MODE=rbac`)에서 적용된다. 상세: `references/AUTH_AND_ACCESS.md`.

성공:
```json
{"data": {}, "meta": {"request_id": "uuid", "timestamp": "2026-06-13T03:00:00Z"}}
```

오류:
```json
{
  "error": {"code": "MARKET_TIMEOUT", "message": "거래소 응답이 지연되고 있습니다.", "details": {}},
  "meta": {"request_id": "uuid", "timestamp": "2026-06-13T03:00:00Z"}
}
```

## 2. 오류 코드

| HTTP | 코드 | 설명 | 재시도 |
|---:|---|---|---:|
| 400 | INVALID_REQUEST | 잘못된 요청 | X |
| 401 | UNAUTHORIZED | 인증 실패 | X |
| 403 | FORBIDDEN | 권한 부족 | X |
| 404 | NOT_FOUND | 없음 | X |
| 409 | CONFLICT | 상태 충돌 | 조건부 |
| 422 | VALIDATION_ERROR | 검증 실패 | X |
| 429 | RATE_LIMITED | 호출 제한 | O |
| 500 | INTERNAL_ERROR | 내부 오류 | O |
| 503 | SERVICE_UNAVAILABLE | 일시 장애 | O |

도메인 오류:
- MARKET_TIMEOUT, MARKET_STALE, MARKET_INVALID_DATA
- MARKET_RATE_LIMITED, MARKET_DISCONNECTED
- EXCHANGE_DISABLED, INSUFFICIENT_LIQUIDITY
- MISSING_FEE_DATA, MISSING_FX_RATE, NO_COMMON_NETWORK
- ALERT_SUPPRESSED, EMERGENCY_STOP_ACTIVE

## 3. 엔드포인트 목록

| Method | Path | 설명 | 권한 |
|---|---|---|---|
| GET | `/health` | 상태 확인 | Public |
| GET | `/readiness` | 레디니스 확인(DB/Redis/수집기) | Public |
| GET | `/exchanges` | 거래소 목록 | USER |
| PATCH | `/exchanges/{code}` | 거래소 설정 | OPERATOR |
| GET | `/markets/latest` | 최신 시세 | USER |
| GET | `/opportunities` | 기회 목록 | USER |
| GET | `/alert-rules` | 알림 규칙 조회 | USER |
| POST | `/alert-rules` | 알림 규칙 생성 | OPERATOR |
| PATCH | `/alert-rules/{id}` | 알림 수정 | OPERATOR |
| GET/PATCH | `/settings` | 설정 | OPERATOR/ADMIN |

## 4. GET `/health`, GET `/readiness`

`GET /health`는 프로세스 liveness와 현재 수집기 상태를 반환한다. `GET /readiness`는 같은 응답 형식을 쓰되, DB/Redis 소켓 프로브와 최소 정상 수집기 수를 확인하고 미충족 시 HTTP 503을 반환한다.

```json
{
  "data": {
    "status": "ok",
    "database": "ok",
    "redis": "ok",
    "active_collectors": 4,
    "degraded_collectors": 0,
    "stale_market_count": 0
  }
}
```

`/metrics`는 같은 소스에서 `db_up`, `redis_up`, `market_stale_ratio`, `api_requests_total`, `api_request_duration_seconds`를 노출한다.

## 5. GET `/exchanges`

Query: `enabled`, `status`, `market_data_enabled`.

```json
{
  "data": {
    "items": [{
      "code": "okx",
      "name": "OKX",
      "enabled": true,
      "market_data_enabled": true,
      "trading_enabled": false,
      "withdrawal_enabled": false,
      "status": "HEALTHY",
      "latency_ms": 92,
      "last_error": null
    }]
  }
}
```

### PATCH `/exchanges/{code}`

```json
{"enabled": true, "market_data_enabled": true}
```

## 6. GET `/markets/latest`

Query:
- `symbol=BTC/USDT`
- `trade_amount=1000`
- `include_stale=false`
- `exchanges=binance,okx`

응답:
```json
{
  "data": {
    "symbol": "BTC/USDT",
    "trade_amount": "1000",
    "lowest_ask_exchange": "binance",
    "highest_bid_exchange": "okx",
    "fx_rate": {
      "pair": "USDT/KRW",
      "rate": "1389.50",
      "source": "upbit",
      "as_of": "2026-06-13T03:00:00.150Z"
    },
    "items": [{
      "exchange": "binance",
      "bid": "104220.10",
      "bid_qty": "0.382",
      "ask": "104221.20",
      "ask_qty": "0.417",
      "last": "104220.80",
      "volume_24h": "12345.67",
      "source_timestamp": "2026-06-13T03:00:00.100Z",
      "received_timestamp": "2026-06-13T03:00:00.210Z",
      "latency_ms": 110,
      "status": "HEALTHY",
      "is_lowest_ask": true,
      "is_highest_bid": false
    }]
  }
}
```

## 7. GET `/opportunities`

Query:
- symbol
- trade_amount
- min_profit_pct
- strategy_type
- valid_only
- limit

```json
{
  "data": {
    "items": [{
      "id": "uuid",
      "symbol": "BTC/USDT",
      "trade_amount": "1000",
      "buy_exchange": "binance",
      "sell_exchange": "okx",
      "strategy_type": "TRANSFER",
      "buy_vwap": "104230.10",
      "sell_vwap": "104880.20",
      "gross_spread_pct": "0.6237",
      "costs": {
        "buy_fee": "1.00",
        "sell_fee": "1.00",
        "slippage": "0.50",
        "withdrawal": "0.20",
        "fx": "0.00",
        "safety_margin": "1.00"
      },
      "estimated_profit": "3.12",
      "estimated_profit_pct": "0.3120",
      "common_networks": ["BTC"],
      "fx_rate": {
        "pair": "USDT/KRW",
        "rate": "1389.50",
        "source": "upbit",
        "as_of": "2026-06-13T03:00:00.150Z"
      },
      "valid": true,
      "invalid_reason": null,
      "estimated_fields": ["withdrawal_fee"],
      "detected_at": "2026-06-13T03:00:00Z"
    }]
  }
}
```

`buy_vwap`·`sell_vwap`는 USDT 환산 기준이며, 비용의 `slippage`는 호가 깊이 슬리피지가 아니라 탐지~실행 지연을 대비한 실행 안전버퍼다(깊이 슬리피지는 VWAP에 포함된다). `fx_rate`는 환산에 사용한 USDT/KRW 환율과 그 출처·시각이며, `cost.fx`(환산 비용)와는 구분된다. KRW 마켓이 포함되지 않은 조합은 `fx_rate`가 `null`일 수 있다.

## 8. 알림 규칙

### POST `/alert-rules`
```json
{
  "name": "BTC 0.7 percent",
  "symbol": "BTC/USDT",
  "min_profit_pct": "0.70",
  "min_duration_seconds": 10,
  "cooldown_seconds": 300,
  "improvement_threshold_pct": "0.20",
  "telegram_enabled": true,
  "enabled": true
}
```

## 9. 설정

### GET `/settings`
```json
{
  "data": {
    "market_stale_ms": 3000,
    "default_trade_amount": "1000",
    "min_profit_pct": "0.70",
    "safety_margin_pct": "0.10",
    "telegram_enabled": false,
    "trading_enabled": false,
    "withdrawal_enabled": false,
    "emergency_stop": true
  }
}
```

민감정보는 반환하지 않는다.

## 10. 재고 전략

### GET `/strategy/inventory`
```json
{
  "data": {
    "mode": "PAPER",
    "target_base_ratio_pct": "50",
    "drift_threshold_pct": "10",
    "rebalance_cooldown_seconds": 21600,
    "rebalance_cost_cap_pct": "0.30",
    "max_rebalance_transfers": 3,
    "max_order_amount": "1000",
    "min_profit_pct": "0.70",
    "leg_risk_limit_pct": "0.50",
    "leg_risk_abs": "50"
  }
}
```

### PATCH `/strategy/inventory`
지원 필드:
- `target_base_ratio_pct`
- `drift_threshold_pct`
- `rebalance_cooldown_seconds`
- `rebalance_cost_cap_pct`
- `max_rebalance_transfers`
- `max_order_amount`
- `min_profit_pct`
- `leg_risk_limit_pct`
- `leg_risk_abs`

### POST `/strategy/inventory/mode`
```json
{"mode": "PAPER"}
```

`LIVE` 전환은 실거래 키·한도·실행 게이트가 구현될 때까지 `SAFETY_GATE_ACTIVE`로 거부한다.

### GET `/inventory`
`rebalance_tasks`는 드리프트 임계 초과 시 생성되며 `WAITING_APPROVAL` 상태로만 노출된다. 자동 출금은 발생하지 않는다.

## 11. 실행 이력

### GET `/executions`
PAPER 실행·손익 이력을 반환한다.

### POST `/internal/v1/executions/{id}/submit`
내부 PAPER 실행 제출. `Idempotency-Key`가 필수다.

요청 본문은 선택이다. 생략하면 양쪽 주문이 100% 가상 체결된다.

```json
{
  "buy_fill_ratio": "1.0",
  "sell_fill_ratio": "0.99"
}
```

부분체결 응답 상태:
- `SETTLED`: 양쪽 레그가 전량 매칭됨
- `PARTIALLY_FILLED`: leg-risk 절대/비율 한도 안에서 matched 수량만 정산됨
- `LEG_IMBALANCED`: leg-risk 한도 초과, 신규 사이클 중지 대상

거부 사유:
- `EMERGENCY_STOP_ACTIVE`
- `STALE_SIGNAL`
- `INSUFFICIENT_BALANCE`
- `LEG_RISK_LIMIT_EXCEEDED`
- 엔진 무효 사유(`NEGATIVE_PROFIT`, `NO_COMMON_NETWORK` 등)

MVP에서는 실제 주문 호출 수가 항상 `0`이며 주문 레그는 `txless=true`다.

## 12. WebSocket

### `/ws/markets`
구독:
```json
{"action": "subscribe", "symbols": ["BTC/USDT"], "exchanges": ["upbit", "binance", "okx", "bybit"]}
```

이벤트:
```json
{
  "type": "market_update",
  "sequence": 10291,
  "data": {"exchange": "okx", "symbol": "BTC/USDT", "bid": "104220.10", "ask": "104221.20", "latency_ms": 108, "status": "HEALTHY"},
  "timestamp": "2026-06-13T03:00:00Z"
}
```

### `/ws/opportunities`
```json
{
  "type": "opportunity_update",
  "sequence": 2002,
  "data": {"symbol": "BTC/USDT", "buy_exchange": "binance", "sell_exchange": "okx", "estimated_profit_pct": "0.3120", "valid": true},
  "timestamp": "2026-06-13T03:00:00Z"
}
```

재연결 후 sequence gap이 있으면 REST 최신값을 다시 조회한다.

## 13. 후속 출금 API
- `POST /withdrawals/prepare`
- `POST /withdrawals/{id}/approve`
- `POST /internal/v1/withdrawals/{id}/execute`
- `GET /withdrawals/{id}`

실행 API는 내부 네트워크와 ADMIN 2차 승인만 허용한다.

## 14. 멱등성과 Rate Limit

Idempotency-Key 필수:
- 알림 테스트 전송
- 주문 요청(P2)
- 출금 승인·실행(P2)

Rate Limit:
- 일반 조회 분당 600회
- 설정 변경 분당 20회
- 고위험 작업 분당 5회

> 조회 한도는 최초 120회로 적었으나 **실측 결과 대시보드가 자기 자신을 차단**했다. WebSocket 이벤트가
> 매초 market·opportunity 쿼리를 무효화해 그 자체로 분당 약 120회이고, 나머지 패널 폴링이 약 40회
> 더해진다. 따라서 조회는 600회로 상향한다. 조회는 캐시에서 응답하고 부작용이 없으므로 쓰기·고위험
> 한도(20/5)를 유지하는 것이 실질적인 보호다. `/health`와 `/metrics`는 면제한다 — 모니터링이 스스로를
> throttle하면 안 된다.

## 15. 보안과 계약 테스트
- CORS 제한
- 관리자 인증·권한
- 입력 스키마 검증
- API 키 응답 제외
- 로그 마스킹
- 감사 로그

계약 테스트:
- [ ] Decimal 문자열
- [ ] 오류 스키마
- [ ] 권한
- [ ] stale 제외
- [ ] WebSocket sequence
- [ ] 재연결 동기화
- [ ] Rate Limit
