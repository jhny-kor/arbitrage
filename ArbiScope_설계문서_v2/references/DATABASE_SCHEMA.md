# 데이터베이스 스키마 상세 & 무료 DB 후보 비교

- 문서 버전: v0.1 (Draft)
- 작성일: 2026-06-13
- 분류: Reference (스키마 명세 + 인프라 의사결정)
- 관련 문서: `../TECH_SPEC.md` §7(데이터 모델)·§8(DB 설계)·§9(캐시), `../PROJECT_PRD.md` §6(보존 정책), `../API_SPEC.md`, `./EXCHANGE_TRANSFER_GUIDE.md`, `./INVENTORY_REBALANCING_MODEL.md`

> Part A는 PostgreSQL 기준 컬럼 수준 스키마, Part B는 무료로 쓸 수 있는 DB 후보 비교다. 모든 금액은 **`NUMERIC(38,18)`**, 시각은 **`timestamptz`(UTC 저장)**, JSON 응답에서는 숫자를 문자열로 직렬화(TECH_SPEC §7).

---

# Part A. 컬럼 수준 스키마

## A.0 공통 규약

- PK: 참조/설정/도메인 엔티티는 `uuid`(기본 `gen_random_uuid()`), 고볼륨 append 테이블(`market_snapshots`, `audit_logs`)은 `bigserial`.
- 금액·비율: `NUMERIC(38,18)`. 정수 카운트: `integer`/`bigint`.
- 시각: `timestamptz`. `created_at`/`updated_at` 기본 `now()`.
- enum류(status, side 등): `text` + `CHECK` 제약(마이그레이션 유연성). 값 집합은 PROJECT_PRD §10·각 Feature 문서와 일치.
- 배열/구조: `jsonb` 또는 `text[]`.
- 명명: 테이블 복수형 snake_case, FK는 `{단수}_id`.

## A.1 ERD 개요

```text
exchanges 1─* exchange_symbols
exchanges 1─* asset_networks
exchanges 1─* fee_profiles
exchanges 1─* market_snapshots *─1 exchange_symbols
exchanges 1─* arbitrage_opportunities (buy_exchange_id, sell_exchange_id)
alert_rules 1─* alert_history *─0..1 arbitrage_opportunities
system_settings (key-value)
audit_logs (append-only, 전 도메인 참조)

[P2] inventory_balances, execution_orders, execution_results, rebalance_tasks
[P2] withdrawal_whitelist, withdrawal_requests, withdrawal_events
```

---

## A.2 핵심 참조·설정 (P0)

### exchanges
| 컬럼 | 타입 | NULL | 기본 | 설명 |
|---|---|---|---|---|
| id | uuid | N | gen_random_uuid() | PK |
| code | text | N | | 고유 코드 `upbit`/`okx` (UNIQUE) |
| name | text | N | | 표시명 |
| region | text | N | | `KR`/`GLOBAL` 등 |
| enabled | boolean | N | true | 전체 사용 여부 |
| market_data_enabled | boolean | N | true | 시세 수집 |
| trading_enabled | boolean | N | false | 거래(P2) |
| withdrawal_enabled | boolean | N | false | 출금(P2) |
| status | text | N | 'DISABLED' | HEALTHY/STALE/DEGRADED/RATE_LIMITED/MAINTENANCE/DISCONNECTED/DISABLED |
| last_latency_ms | integer | Y | | 최근 지연 |
| last_error | text | Y | | 최근 오류(마스킹) |
| last_error_at | timestamptz | Y | | |
| created_at / updated_at | timestamptz | N | now() | |

### exchange_symbols
| 컬럼 | 타입 | NULL | 기본 | 설명 |
|---|---|---|---|---|
| id | uuid | N | gen_random_uuid() | PK |
| exchange_id | uuid | N | | FK→exchanges |
| canonical_symbol | text | N | | `BTC/USDT`,`BTC/KRW` |
| exchange_symbol | text | N | | `BTCUSDT`,`KRW-BTC` |
| base_asset | text | N | | `BTC` |
| quote_asset | text | N | | `USDT`/`KRW` |
| price_precision | integer | N | | 가격 소수자리 |
| qty_precision | integer | N | | 수량 소수자리 |
| min_order_amount | NUMERIC(38,18) | Y | | 최소 주문(quote) |
| active | boolean | N | true | |
| created_at / updated_at | timestamptz | N | now() | |

제약: UNIQUE(exchange_id, canonical_symbol).

### asset_networks
거래소·자산·네트워크별 전송 메타(전송형/출금 설계 입력, `EXCHANGE_TRANSFER_GUIDE.md` §9).
| 컬럼 | 타입 | NULL | 기본 | 설명 |
|---|---|---|---|---|
| id | uuid | N | gen_random_uuid() | PK |
| exchange_id | uuid | N | | FK→exchanges |
| asset | text | N | | `BTC`,`USDT` |
| network | text | N | | `BTC`,`USDT-TRC20` |
| network_display | text | Y | | 표시명 |
| deposit_enabled | boolean | N | false | 입금 활성 |
| withdraw_enabled | boolean | N | false | 출금 활성 |
| min_withdrawal | NUMERIC(38,18) | Y | | 최소 출금량(자산 단위) |
| withdrawal_fee | NUMERIC(38,18) | Y | | 출금 수수료 |
| fee_asset | text | Y | | 수수료 표시 자산(보통 asset) |
| confirmations | integer | Y | | 입금 인식 확인 수 |
| memo_required | boolean | N | false | 메모/태그 필수 |
| contract_address | text | Y | | 토큰 컨트랙트 |
| is_estimated | boolean | N | false | 수수료 추정값 표시 |
| updated_at | timestamptz | N | now() | |

제약: UNIQUE(exchange_id, asset, network).

### fee_profiles
거래소·마켓별 거래 수수료. 값·채우는 규칙은 `references/FEE_SCHEDULE.md`(KRW vs USDT 마켓 분리, 음수 maker 허용, API 동적 수집).
| 컬럼 | 타입 | NULL | 기본 | 설명 |
|---|---|---|---|---|
| id | uuid | N | gen_random_uuid() | PK |
| exchange_id | uuid | N | | FK→exchanges |
| symbol_id | uuid | Y | | FK→exchange_symbols(null=거래소 기본) |
| maker_fee | NUMERIC(38,18) | N | | 메이커 수수료율 |
| taker_fee | NUMERIC(38,18) | N | | 테이커 수수료율 |
| source | text | N | 'manual' | `api`/`manual` |
| is_estimated | boolean | N | false | 추정 여부 |
| effective_from | timestamptz | N | now() | 적용 시점 |
| updated_at | timestamptz | N | now() | |

### system_settings (key-value 런타임 설정)
| 컬럼 | 타입 | NULL | 기본 | 설명 |
|---|---|---|---|---|
| key | text | N | | PK (`market_stale_ms`,`min_profit_pct`,`emergency_stop`…) |
| value | jsonb | N | | 값 |
| value_type | text | N | | `int`/`decimal`/`bool`/`string` |
| updated_by | text | Y | | 운영자 |
| updated_at | timestamptz | N | now() | |

> 캐시 `settings:runtime`(TECH_SPEC §9)의 원천. API `/settings`(API_SPEC §9)가 노출.

---

## A.3 시장 데이터 (P0, 고볼륨)

### market_snapshots
| 컬럼 | 타입 | NULL | 기본 | 설명 |
|---|---|---|---|---|
| id | bigserial | N | | PK |
| exchange_id | uuid | N | | FK→exchanges |
| symbol_id | uuid | N | | FK→exchange_symbols |
| bid | NUMERIC(38,18) | N | | |
| bid_qty | NUMERIC(38,18) | N | | |
| ask | NUMERIC(38,18) | N | | |
| ask_qty | NUMERIC(38,18) | N | | |
| last | NUMERIC(38,18) | Y | | 표시용(가격 기준 아님) |
| volume_24h | NUMERIC(38,18) | Y | | |
| source_timestamp | timestamptz | N | | 거래소 제공 시각 |
| received_timestamp | timestamptz | N | now() | 수신 시각 |
| latency_ms | integer | N | | source→received |
| status | text | N | | HEALTHY/STALE/… |

- **파티셔닝**: `received_timestamp` 일 단위 RANGE 파티션 권장. **보존 7일** 후 파티션 DROP(PRD §6).
- 원시 호가(OrderBook 전체)는 MVP에서 저장 선택(TECH_SPEC §20 열린 질문) — 기본은 best bid/ask 스냅샷만.

---

## A.4 아비트라지 (P0)

### arbitrage_opportunities
| 컬럼 | 타입 | NULL | 기본 | 설명 |
|---|---|---|---|---|
| id | uuid | N | gen_random_uuid() | PK |
| symbol | text | N | | `BTC/USDT` |
| trade_amount | NUMERIC(38,18) | N | | quote 기준 |
| buy_exchange_id | uuid | N | | FK→exchanges |
| sell_exchange_id | uuid | N | | FK→exchanges |
| strategy_type | text | N | | `TRANSFER`/`INVENTORY` (후속 `FUNDING`, `features/FEATURE_FUNDING_BASIS.md`) |
| buy_vwap | NUMERIC(38,18) | N | | USDT 환산 |
| sell_vwap | NUMERIC(38,18) | N | | USDT 환산 |
| gross_spread_pct | NUMERIC(38,18) | N | | 표면 스프레드 |
| cost_buy_fee | NUMERIC(38,18) | N | 0 | |
| cost_sell_fee | NUMERIC(38,18) | N | 0 | |
| cost_slippage | NUMERIC(38,18) | N | 0 | 실행 안전버퍼(깊이 슬리피지는 VWAP 포함) |
| cost_withdrawal | NUMERIC(38,18) | N | 0 | |
| cost_fx | NUMERIC(38,18) | N | 0 | 환산 비용 |
| cost_safety_margin | NUMERIC(38,18) | N | 0 | |
| estimated_profit | NUMERIC(38,18) | N | | |
| estimated_profit_pct | NUMERIC(38,18) | N | | |
| common_networks | jsonb | Y | | `["BTC"]` |
| fx_pair | text | Y | | `USDT/KRW`(KRW 미포함 시 null) |
| fx_rate | NUMERIC(38,18) | Y | | 적용 환율 |
| fx_source | text | Y | | `upbit` 등 |
| fx_as_of | timestamptz | Y | | 환율 시각 |
| valid | boolean | N | | |
| invalid_reason | text | Y | | STALE_DATA/INSUFFICIENT_LIQUIDITY/NO_COMMON_NETWORK/… |
| estimated_fields | jsonb | Y | | `["withdrawal_fee"]` |
| calculation_version | text | N | | 계산식 버전 |
| input_data_version | text | Y | | 입력 데이터 버전 |
| detected_at | timestamptz | N | now() | |

- 보존 **1년**(PRD §6).

---

## A.5 알림 (P0)

### alert_rules
| 컬럼 | 타입 | NULL | 기본 | 설명 |
|---|---|---|---|---|
| id | uuid | N | gen_random_uuid() | PK |
| name | text | N | | |
| symbol | text | N | | |
| min_profit_pct | NUMERIC(38,18) | N | | |
| min_duration_seconds | integer | N | 10 | |
| cooldown_seconds | integer | N | 300 | |
| improvement_threshold_pct | NUMERIC(38,18) | Y | | 재알림 개선폭 |
| strategy_type | text | Y | | 필터 |
| telegram_enabled | boolean | N | true | |
| enabled | boolean | N | true | |
| created_by | text | Y | | |
| created_at / updated_at | timestamptz | N | now() | |

### alert_history
| 컬럼 | 타입 | NULL | 기본 | 설명 |
|---|---|---|---|---|
| id | uuid | N | gen_random_uuid() | PK |
| rule_id | uuid | Y | | FK→alert_rules |
| opportunity_id | uuid | Y | | FK→arbitrage_opportunities |
| dedup_key | text | N | | `symbol+buy+sell+strategy` |
| symbol | text | N | | |
| buy_exchange | text | Y | | |
| sell_exchange | text | Y | | |
| strategy_type | text | Y | | |
| estimated_profit_pct | NUMERIC(38,18) | Y | | |
| status | text | N | 'PENDING' | PENDING/SENT/RETRYING/FAILED/SUPPRESSED |
| suppressed_reason | text | Y | | DUPLICATE_SUPPRESSED 등 |
| error | text | Y | | TELEGRAM_TIMEOUT 등(마스킹) |
| retry_count | integer | N | 0 | |
| sent_at | timestamptz | Y | | |
| created_at | timestamptz | N | now() | |

- 보존 **1년**.

---

## A.6 감사 (P0, append-only)

### audit_logs
| 컬럼 | 타입 | NULL | 기본 | 설명 |
|---|---|---|---|---|
| id | bigserial | N | | PK |
| actor | text | N | | 사용자/서비스 |
| actor_role | text | Y | | USER/OPERATOR/ADMIN/SYSTEM |
| action | text | N | | `settings.update`,`exchange.disable`… |
| resource_type | text | Y | | |
| resource_id | text | Y | | |
| ip | inet | Y | | |
| request_id | text | Y | | |
| before | jsonb | Y | | 변경 전(마스킹) |
| after | jsonb | Y | | 변경 후(마스킹) |
| created_at | timestamptz | N | now() | |

- **append-only**: UPDATE/DELETE 금지(권한·트리거로 차단). 보존 **3년 이상**(PRD §6).

---

## A.7 [P2] 재고형 실행 (Future)

`INVENTORY_REBALANCING_MODEL.md`·`FEATURE_INVENTORY_STRATEGY.md` 연동. MVP 미생성.

### inventory_balances
`id, exchange_id(FK), asset, available NUMERIC(38,18), locked NUMERIC(38,18), target_ratio NUMERIC(38,18) NULL, updated_at` · UNIQUE(exchange_id, asset)

### execution_orders
`id, opportunity_id(FK NULL), exchange_id(FK), side text CHECK(buy/sell), order_type text(IOC), qty NUMERIC, filled_qty NUMERIC, price NUMERIC, fee NUMERIC, fee_asset text, status text, exchange_order_id text NULL, idempotency_key text UNIQUE, created_at`

### execution_results
`id, buy_order_id(FK), sell_order_id(FK), matched_qty NUMERIC, realized_pnl NUMERIC, total_fees NUMERIC, fx_rate NUMERIC NULL, created_at`

### rebalance_tasks
`id, from_exchange_id(FK), to_exchange_id(FK), asset, network, amount NUMERIC, status text, withdrawal_request_id(FK NULL), created_at, updated_at`

---

## A.8 [P2] 승인형 출금 (Future)

`FEATURE_APPROVED_WITHDRAWAL.md` 연동. MVP 미생성. **출금 서비스 전용 스키마/권한 분리 검토.**

### withdrawal_whitelist
`id, exchange_id(FK), asset, network, address, memo text NULL, label text, verified boolean, travel_rule_status text, created_by, created_at` · UNIQUE(exchange_id, asset, network, address, memo)

### withdrawal_requests
`id, opportunity_id(FK NULL), source_exchange_id(FK), dest_exchange_id(FK NULL), asset, network, amount NUMERIC, fee NUMERIC NULL, net_amount NUMERIC NULL, whitelist_id(FK), status text, approval_token_hash text NULL, approved_by text NULL, approved_at timestamptz NULL, txid text NULL, idempotency_key text UNIQUE, created_at, updated_at`
- 상태: REQUESTED/VALIDATING/WAITING_APPROVAL/APPROVED/PROCESSING/TXID_ISSUED/BLOCKCHAIN_CONFIRMING/DEPOSIT_DETECTED/COMPLETED/REJECTED/FAILED/DELAYED/MANUAL_REVIEW

### withdrawal_events (append-only 타임라인)
`id bigserial, withdrawal_id(FK), status text, detail jsonb NULL, created_at`

---

## A.9 인덱스

```text
-- TECH_SPEC §8 명시 + FK/조회 패턴
CREATE INDEX ON market_snapshots (exchange_id, symbol_id, received_timestamp DESC);
CREATE INDEX ON arbitrage_opportunities (symbol, detected_at DESC);
CREATE INDEX ON arbitrage_opportunities (valid, estimated_profit_pct DESC);
CREATE INDEX ON alert_history (dedup_key, sent_at DESC);
CREATE INDEX ON asset_networks (exchange_id, asset);
CREATE UNIQUE INDEX ON exchange_symbols (exchange_id, canonical_symbol);
CREATE INDEX ON audit_logs (created_at DESC);
CREATE INDEX ON audit_logs (resource_type, resource_id);
-- [P2]
CREATE UNIQUE INDEX ON execution_orders (idempotency_key);
CREATE UNIQUE INDEX ON withdrawal_requests (idempotency_key);
```

## A.10 보존·파티셔닝 요약

| 테이블 | 보존 | 전략 |
|---|---|---|
| market_snapshots | 7일 | 일 파티션 + DROP |
| arbitrage_opportunities | 1년 | 월 파티션 권장 |
| alert_history | 1년 | |
| audit_logs | 3년+ | append-only, 장기 보관 |
| withdrawal_* | 장기 | 규제 대응 |

## A.11 마이그레이션 메모 (Alembic)

- `NUMERIC(38,18)` 통일, 애플리케이션은 Decimal ↔ 컬럼 매핑(부동소수 금지).
- `timestamptz`만 사용(naive datetime 금지).
- enum은 `text`+`CHECK`로 시작(값 추가 마이그레이션 단순화), 안정화 후 native enum 검토.
- DB 마이그레이션 → 앱 배포 순서(PRD §14), 롤백 시 역마이그레이션 준비.

---

# Part B. 무료 DB 후보 비교

## B.0 결론 먼저

**자가호스팅 PostgreSQL 16 + Valkey(또는 Redis)를 Oracle Cloud "Always Free" Ampere A1 VM(최대 4 OCPU·24GB)에서 Docker로 운영 → 비용 $0.** 이미 ARM 서버를 쓰는 설계(TECH_SPEC §4)와 맞고, 보존(7일/1년/3년)·정밀도(`NUMERIC(38,18)`)·동시쓰기 요구를 모두 만족한다. 관리형 무료 티어(Neon·Supabase 등)는 **용량 0.5GB·일시정지·세션 제한**으로 7일치 원시 시세 저장에 부적합 → 보조/프로토타입용.

## B.1 관계형 DB (메인 저장소)

| 후보 | 라이선스/무료 | ARM64 | 이 프로젝트 적합성 | 주의 |
|---|---|---|---|---|
| **PostgreSQL 16** | PostgreSQL License(완전 무료) | ✅ | **권장.** NUMERIC 정밀, 동시성, 파티셔닝, jsonb | 운영 부담은 직접 관리 |
| TimescaleDB(PG 확장) | Apache-2(community) | ✅ | `market_snapshots` 시계열에 유리(hypertable·압축) | 일부 기능 TSL, 운영 추가 |
| MariaDB / MySQL | GPLv2 / 무료 | ✅ | 가능하나 PG 대비 jsonb·파티션 이점 적음 | 생태계 선택 |
| SQLite | 퍼블릭도메인 | ✅ | 단일파일·초경량 | **동시쓰기·정밀도·확장성 부족 → 비권장** |
| MongoDB(Community) | SSPL | ✅ | 문서형, 본 스키마는 관계형이 적합 | SSPL 라이선스 |

시계열 특화(원시 시세 대량 저장 시 선택): **QuestDB**(Apache-2), **ClickHouse**(Apache-2) — MVP엔 과함, P1+ 검토.

## B.2 캐시 / KV (실시간 최신값·중복키)

| 후보 | 라이선스 | ARM64 | 비고 |
|---|---|---|---|
| **Valkey 8** | **BSD-3-Clause**(Linux Foundation) | ✅ | **권장.** Redis 7.2 호환 포크, 완전 오픈 |
| Redis 8 | **AGPLv3**(2025~) | ✅ | 사용은 무료지만 **copyleft** — 수정·배포 시 의무. 단순 사용은 OK |
| KeyDB | BSD | ✅ | 멀티스레드 Redis 호환 |
| DragonflyDB | BSL(소스공개, 조건부 무료) | ✅ | 고성능, 라이선스 조건 확인 |

> 라이선스 이력: Redis는 2024.3 BSD→RSALv2/SSPLv1, 2025 Redis 8에서 AGPLv3 추가. **순수 오픈/무번거로움 우선이면 Valkey** 권장. 본 프로젝트는 캐시 용도라 Redis(AGPL) 사용도 실무상 무방.

## B.3 관리형 무료 티어 (보조·프로토타입)

| 서비스 | 무료 한도(대략, 변동) | 적합성 | 주의 |
|---|---|---|---|
| **Oracle Autonomous DB**(Always Free) | 2 인스턴스×~20GB, 최대 30 세션, HTTP rate-limit | △ | **Oracle SQL 방언**(Postgres 아님) → 스택 불일치 |
| **Oracle A1 VM**(Always Free) | 최대 4 OCPU·24GB, 3000h/월 | ✅ | **여기에 PG/Valkey 직접 호스팅(권장 경로)** |
| Supabase Free | DB ~500MB, $5 캡, 미사용 시 일시정지 | △ | 7일 원시시세엔 부족, pause 이슈 |
| Neon Free | 0.5GB/프로젝트(합산 5GB), 100 CU-h/월, autosuspend | △ | 용량/콜드스타트 제약 |
| Upstash(Serverless Redis) | 명령 수 기반 무료 | △ | 저볼륨 캐시엔 OK, 고빈도엔 비용/한도 |

> 관리형 무료 한도는 **수시 변동** — 가입 시 공식 페이지 재확인. 본 설계의 시세 저장(초당 수백 이벤트·7일 보존)은 0.5GB 티어로 불가하므로, 관리형은 "설정/이력 소량" 또는 데모용으로만.

## B.4 컴포넌트별 권장

| 용도 | 1순위 | 대안 |
|---|---|---|
| 메인 RDB | PostgreSQL 16 (Oracle A1 자가호스팅) | + TimescaleDB(시세 대량 시) |
| 캐시/스트림 | Valkey 8 | Redis 8(AGPL 무방시) |
| 시세 장기 시계열(P1+) | TimescaleDB | QuestDB/ClickHouse |
| 프로토타입/데모 | Neon/Supabase Free | — |

## B.5 열린 질문

- [ ] `market_snapshots`를 TimescaleDB hypertable로 갈지(압축·보존 자동화) MVP부터 결정?
- [ ] 캐시는 Valkey vs Redis(AGPL) — 조직 라이선스 정책 확인 필요?
- [ ] 백업 전략(PG 덤프 주기·오프사이트)과 Always Free 디스크 한도?
- [ ] 출금 서비스 DB를 물리/논리적으로 분리할지(보안 §A.8)?

## B.6 출처

조사 시점 2026-06. 라이선스·무료 한도는 변경될 수 있음.
- [Percona — The Redis License Has Changed](https://www.percona.com/blog/the-redis-license-has-changed-what-you-need-to-know/)
- [Valkey (Wikipedia)](https://en.wikipedia.org/wiki/Valkey)
- [Oracle — Always Free Resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
- [Oracle — Always Free Autonomous Database](https://docs.oracle.com/iaas/autonomous-database-shared/doc/autonomous-always-free.html)
- [Neon Free Tier — Pricing & Limits](https://www.freetiers.com/directory/neon)
- [Neon vs Supabase (Bytebase)](https://www.bytebase.com/blog/neon-vs-supabase/)
