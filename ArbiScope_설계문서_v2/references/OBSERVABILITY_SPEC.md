# 관측성(Observability) 명세

- 문서 버전: v0.1 (Draft)
- 작성일: 2026-06-13
- 분류: Reference (운영 모니터링 명세)
- 관련 문서: `../TECH_SPEC.md` §15(관측성)·§14(성능), `../PROJECT_PRD.md` §9(비기능)·§10(상태), `../API_SPEC.md` §4(/health)

> 목적: 거래소 장애 격리와 데이터 품질을 **실시간으로 가시화**하고, 임계 초과 시 자동 알림·롤백 트리거를 건다. 세 신호 = **구조화 로그 · 메트릭 · (선택) 트레이스**. 본 명세의 메트릭/알림은 `TECH_SPEC.md` §15 목록을 타입·라벨·임계까지 구체화한 것이다.

---

## 1. 원칙

- 한 거래소 장애가 전체에 전파되지 않음을 **수치로 증명**(거래소별 라벨 분리).
- 운영 알림(이 문서)과 **사용자 기회 알림**(`../features/FEATURE_TELEGRAM_ALERT.md`)은 **채널·목적이 다르다** — 혼동 금지.
- 알림은 **행동 가능한 것만**(노이즈 억제: for-duration·중복 억제).
- 민감정보(토큰·키·주소)는 로그·라벨·메트릭 어디에도 넣지 않음.

---

## 2. 구조화 로깅

JSON 한 줄/이벤트. 공통 필드:

| 필드 | 예 | 비고 |
|---|---|---|
| `ts` | `2026-06-13T03:00:00.123Z` | UTC ISO8601 |
| `level` | INFO/WARN/ERROR | |
| `service` | collector/api/arbitrage-engine/alert-worker | |
| `request_id` | uuid | API↔WS 전파(상관관계) |
| `exchange` | okx | 해당 시 |
| `symbol` | BTC/USDT | 해당 시 |
| `event` | ws_reconnect/quote_stale/calc_done | 머신 파싱용 |
| `latency_ms` | 110 | 해당 시 |
| `error_code` | MARKET_TIMEOUT | 표준 코드 |
| `msg` | 사람용 메시지 | |

규칙:
- **마스킹**: `token`, `api_key`, `secret`, 출금 `address`는 출력 전 마스킹(`API_SPEC.md` §13).
- **샘플링**: 고빈도 DEBUG(원시 WS 메시지)는 샘플링/비활성 기본.
- **상관관계**: `request_id`를 API 요청→WS 푸시까지 전파, collector event id로 계산 추적.

---

## 3. 메트릭 카탈로그 (Prometheus)

| 메트릭 | 타입 | 라벨 | 설명 |
|---|---|---|---|
| `collector_messages_total` | counter | exchange, symbol, transport(ws/rest) | 수신 시장 이벤트 수 |
| `collector_errors_total` | counter | exchange, error_code | 수집 오류 |
| `exchange_latency_seconds` | histogram | exchange | source→received 지연(초; ms는 표시 변환) |
| `stale_quotes_total` | counter | exchange, symbol | stale 판정 건수 |
| `market_stale_ratio` | gauge | exchange | 최근 창의 stale 비율(0~1) |
| `exchange_up` | gauge(0/1) | exchange, status | 거래소 상태(HEALTHY 등) |
| `reconnect_total` | counter | exchange | WS 재연결 횟수 |
| `arbitrage_calc_duration_seconds` | histogram | symbol | 전체 조합 계산 소요 |
| `opportunity_count` | gauge | symbol, valid(true/false) | 현재 기회 수 |
| `alert_sent_total` | counter | result(sent/failed) | 텔레그램 전송 결과 |
| `alert_suppressed_total` | counter | reason | 쿨다운/중복 억제 |
| `api_request_duration_seconds` | histogram | method, route, status | API 지연 |
| `api_requests_total` | counter | method, route, status | API 호출 수 |
| `ws_clients` | gauge | endpoint | 연결된 WS 클라이언트 수 |
| `redis_up` / `db_up` | gauge(0/1) | — | 의존성 헬스(또는 exporter) |

> P2(재고형) 추가 예정: `inventory_value_usdt`(exchange), `inventory_drift`(exchange), `execution_leg_imbalance`(자세히는 `INVENTORY_REBALANCING_MODEL.md`). MVP 비활성.

라벨 카디널리티 주의: `symbol`×`exchange`만 사용하고, 사용자ID·UUID 등 고카디널리티 라벨 금지.

---

## 4. SLO / 목표 (PRD 연동)

| 지표 | 목표 | 출처 |
|---|---|---|
| 시세 반영 지연 | 평균(p50) ≤ 1s | PRD §1.4 |
| stale 제외 | > 3s 데이터 비교 제외 | PRD §6 |
| 전체 조합 계산 | ≤ 500ms | TECH_SPEC §14 |
| API 지연 | p95 ≤ 500ms | PRD §9 |
| 5xx 오류율 | < 2% (초과 시 롤백) | PRD §14 |
| 정상 거래소 수 | MVP ≥ 일정 수, 전체 ≥ 16 | PRD §1.4 |

---

## 5. Grafana 대시보드 (패널 구성)

**D1 — Overview (운영 첫 화면)**
- 정상 거래소 수 `sum(exchange_up{status="HEALTHY"})`, 글로벌 stale 비율, 유효 기회 수, API p95, 5xx율, Redis/DB up

**D2 — 거래소별 헬스**
- `exchange_latency_seconds` 히트맵(거래소별), `rate(reconnect_total[5m])`, `rate(collector_errors_total[5m])`, 상태 타임라인(`exchange_up`), `market_stale_ratio`

**D3 — 아비트라지 엔진**
- `histogram_quantile(0.95, arbitrage_calc_duration_seconds)`, `opportunity_count{valid}` 분포, 무효 사유 breakdown(로그/라벨), 상위 순수익 추이

**D4 — 알림/텔레그램**
- `rate(alert_sent_total{result})`, `rate(alert_suppressed_total)` by reason, 전송 지연, 실패율

**D5 — API / 인프라**
- 요청률·상태코드, `api_request_duration_seconds` p50/p95/p99, `ws_clients`, CPU/메모리/디스크(node exporter), Redis/DB 지표

---

## 6. 알림 규칙 (PromQL · severity · for)

| 알림 | 식(예시) | for | 심각도 |
|---|---|---|---|
| 정상 거래소 수 부족 | `sum(exchange_up{status="HEALTHY"}) < $MIN_HEALTHY` | 2m | critical |
| stale 비율 30% 초과 | `max(market_stale_ratio) > 0.30` | 1m | warning |
| Redis 장애 | `redis_up == 0` | 1m | critical |
| DB 장애 | `db_up == 0` | 1m | critical |
| API 5xx 증가 | `sum(rate(api_requests_total{status=~"5.."}[5m])) / sum(rate(api_requests_total[5m])) > 0.02` | 5m | critical(롤백 검토) |
| 재연결 폭증 | `rate(reconnect_total[5m]) > $RECONNECT_THRESH` | 5m | warning |
| 계산 지연 | `histogram_quantile(0.95, rate(arbitrage_calc_duration_seconds_bucket[5m])) > 0.5` | 5m | warning |
| API p95 지연 | `histogram_quantile(0.95, rate(api_request_duration_seconds_bucket[5m])) > 0.5` | 5m | warning |
| 텔레그램 실패 | `rate(alert_sent_total{result="failed"}[5m]) > 0` | 5m | warning |
| 수집 오류 급증 | `rate(collector_errors_total[5m]) > $ERR_THRESH` | 5m | warning |
| 메모리/디스크 임계 | node exporter 기준 `> 85%` | 5m | warning / `>95%` critical |

> 임계값(`$MIN_HEALTHY` 등)은 `system_settings`/env로 외부화. critical 5xx 알림은 PRD §14 롤백 조건과 연결.

---

## 7. 헬스 / 레디니스 (API_SPEC §4 연동)

- **Liveness**: 프로세스 응답.
- **Readiness**: Redis·DB·**최소 수집기 정상**. 미충족 시 트래픽 제외.
- `/api/v1/health` 응답 필드(`active_collectors`, `degraded_collectors`, `stale_market_count`)는 위 메트릭과 **동일 소스**에서 산출해 불일치를 막는다.

---

## 8. 알림 라우팅

- severity → 채널: warning은 운영 채널, critical은 운영 채널 + 즉시 호출(Alertmanager/텔레그램 운영 봇).
- **운영 모니터링 봇 ≠ 사용자 기회 알림 봇**(토큰·채팅방 분리).
- critical(5xx·DB/Redis·거래소 수 부족)은 롤백 절차(PROJECT_PRD §14)와 런북 링크 포함.

---

## 9. 수용 기준

- [ ] §3 메트릭이 collector/api/engine/alert-worker에서 노출(`/metrics`)
- [ ] 거래소별 라벨로 장애 격리가 대시보드에서 확인됨
- [ ] §6 알림이 임계 초과 시 발화, 정상 복구 시 해제
- [ ] `/health`와 메트릭 수치가 일치
- [ ] 로그에 민감정보 미노출(마스킹 테스트)
- [ ] critical 알림이 롤백 런북으로 연결

## 10. 열린 질문

- [ ] Prometheus 보존 기간과 장기 보관(원격 쓰기) 필요 여부?
- [ ] `$MIN_HEALTHY` 등 임계 기본값(MVP 4 vs 전체 16) 단계별 적용?
- [ ] 트레이스(OpenTelemetry) 도입 시점 — MVP는 로그·메트릭만?
- [ ] Alertmanager vs 텔레그램 직접 — 운영 알림 전송 경로 단일화?
