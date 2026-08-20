# Feature PRD: 재고형(Inventory) 아비트라지 실행

- 기능 ID: ARB-FEAT-005
- 상태: Future / MVP 제외 (읽기 전용 MVP 검증 후 단계적 개방)
- 관련 문서: `../PROJECT_PRD.md`, `FEATURE_ARBITRAGE_ENGINE.md`, `FEATURE_APPROVED_WITHDRAWAL.md`, `../references/EXCHANGE_TRANSFER_GUIDE.md`, `../references/INVENTORY_REBALANCING_MODEL.md`
- 수치 모델(자본배분·드리프트·리밸런싱·주문크기·leg-risk 공식과 기본값): **`../references/INVENTORY_REBALANCING_MODEL.md`**

> 본 문서는 **전송형보다 먼저** 적용할 재고형 전략을 정의한다. 재고형은 실시간 코인 전송이 필요 없으므로 전송형의 핵심 위험(전송 지연·네트워크 오류·키 유출)을 대부분 회피한다.

---

## 1. 배경

전송형 아비트라지는 차익 발견 시마다 코인을 옮겨야 해서 **전송 시간(수 분) 동안 가격이 변해 기회가 사라지거나 손실**이 난다(`EXCHANGE_TRANSFER_GUIDE.md` §2). 재고형은 **양쪽 거래소에 미리 자금을 배치**해 두고, 차익 발생 시 전송 없이 **동시에 매수·매도**한다. 전송은 한쪽 재고가 소진됐을 때만 **주기적 리밸런싱**으로 처리한다.

## 2. 목표

- 전송 지연 위험 없이 차익을 즉시 실현한다(동시 체결).
- 거래소별 목표 재고 비중을 유지하고, 이탈 시 리밸런싱한다.
- 모든 실행을 **데모(Paper) → 소액 실거래 → 확대**로 단계 개방한다.
- 재고형 검증 후, 동일 엔진 위에서 전송형으로 확장 가능한 구조를 만든다.

성공 기준:
- [ ] 데모 모드에서 엔진 신호 대비 체결 시뮬레이션 일치율 99% 이상
- [ ] 한쪽만 체결되는 leg-risk 발생률 목표치 이하(설정값)
- [ ] 재고 비중 이탈이 임계치를 넘으면 리밸런싱 작업이 생성된다
- [ ] `TRADING_ENABLED=false`에서는 실제 주문 호출 0건

## 3. 대상 사용자와 권한

- 일반 사용자: 재고 현황·실행 이력 **조회만**
- 운영자: 전략 파라미터(목표 비중·임계치·최대 주문크기) 설정, 데모/실거래 토글 요청
- 관리자: 실거래 활성화(`TRADING_ENABLED`), 거래소별 거래 키 활성화, 긴급 정지
- 내부 실행 서비스: 주문 실행만 (거래 키 분리)

## 4. 범위

포함:
- [ ] 거래소별 잔고 추적(보유 자산·가용·동결)
- [ ] 목표 재고 비중과 이탈(drift) 모니터링
- [ ] 동시 매수·매도 주문 실행(IOC/부분체결 처리)
- [ ] leg-risk(한쪽만 체결) 감지·보정 정책
- [ ] 데모(Paper) 실행 모드
- [ ] 주기적 리밸런싱 작업 생성(실행은 승인형 출금과 연계)
- [ ] 실행 이력·손익 기록

제외:
- [ ] 실시간 코인 전송(→ 리밸런싱 시에만, `FEATURE_APPROVED_WITHDRAWAL.md`)
- [ ] 선물 헤지(별도 P2)
- [ ] 무인 무제한 실거래(항상 한도·플래그·긴급정지 적용)
- [ ] 세금·회계 처리

## 5. 핵심 개념: 재고형은 어떻게 실행되는가

### 5.1 사전 배치 (Pre-funding)
양쪽 거래소에 자금을 분산해 둔다. 예: 총자본을 거래소 A에 **quote(USDT/KRW)**, 거래소 B에 **base(BTC)** 로 배치.
- A에 차익 매수 기회 → A의 quote로 매수
- 동시에 B에서 보유 base를 매도
- → 코인을 옮기지 않고도 "싸게 사고 비싸게 파는" 효과가 즉시 성립

### 5.2 동시 체결 (Simultaneous execution)
1. 엔진이 유효 기회를 신호(`FEATURE_ARBITRAGE_ENGINE.md`, 순수익률 ≥ 임계치).
2. 양쪽 재고·가용잔고·최소주문 충족 여부 확인.
3. 매수 거래소에 IOC(즉시체결-잔량취소) 매수, 매도 거래소에 IOC 매도를 **거의 동시에** 제출.
4. 두 체결 결과를 대조해 실현 손익을 기록.

### 5.3 Leg-risk (한쪽만 체결) 처리
동시 주문이라도 한쪽만 체결될 수 있다. 정책:
- 체결 수량을 **min(buy_filled, sell_filled)** 로 매칭하고 초과분은 즉시 시장가 청산 또는 다음 사이클 재고로 흡수(설정).
- leg-risk 노출 한도를 두고, 초과 시 자동 중지.

### 5.4 재고 드리프트와 리밸런싱
거래가 누적되면 한쪽은 base가, 다른 쪽은 quote가 쌓인다(드리프트).
- 거래소별 목표 비중(예: A quote 50% / B base 50%) 대비 이탈을 모니터링.
- 이탈이 임계치 초과 → **리밸런싱 작업 생성**(코인/현금 이동 제안).
- 실제 이동은 **승인형 출금**으로만 실행(여기서 비로소 전송이 필요 → 전송형과 합류 지점).

### 5.5 데모(Paper) 모드
- 실주문 대신 현재 호가로 **가상 체결**을 계산하고 가상 잔고를 갱신.
- 실거래와 동일 코드 경로, **주문 어댑터만 모킹**.
- 활성화 전 필수 단계.

## 6. 입력과 출력

입력:
| 항목 | 설명 |
|---|---|
| opportunity | 엔진이 산출한 유효 기회(buy/sell 거래소·VWAP·수량 Q·순수익률) |
| 거래소별 잔고 | base·quote 가용/동결 |
| 전략 파라미터 | 목표 비중, drift 임계치, 최대 주문크기, leg-risk 한도, min 순수익률 |
| 실행 모드 | PAPER / LIVE |
| 플래그 | `TRADING_ENABLED`, `EMERGENCY_STOP` |

출력:
- 실행 결과(주문 ID·체결 수량·체결가·수수료·실현 손익)
- 갱신된 거래소별 재고·드리프트
- 생성된 리밸런싱 작업(있으면)
- 무효/중단 사유

## 7. 기능 요구사항

- FR-1 [P0]: 거래소별 잔고를 주기·이벤트로 동기화하고 가용/동결을 구분한다.
- FR-2 [P0]: 실행 전 양쪽 가용잔고·최소주문·`EMERGENCY_STOP`·`TRADING_ENABLED`를 재검증한다.
- FR-3 [P0]: 매수·매도를 IOC로 동시 제출하고 부분체결을 정산한다.
- FR-4 [P0]: leg-risk를 감지하고 정책에 따라 청산/흡수하며 한도 초과 시 중지한다.
- FR-5 [P0]: PAPER 모드에서 실제 주문 호출 없이 가상 체결·가상 손익을 계산한다.
- FR-6 [P0]: 실행 전/후 잔고·주문·체결을 감사 로그로 남긴다.
- FR-7 [P1]: 재고 드리프트가 임계치를 넘으면 리밸런싱 작업을 생성한다.
- FR-8 [P1]: 누적 실현 손익·수수료·체결률 통계를 제공한다.

## 8. 상태와 오류 처리

실행 상태:
```text
SIGNALED → PRECHECK → SUBMITTING → PARTIALLY_FILLED → SETTLED
                    ├→ REJECTED
                    ├→ LEG_IMBALANCED → RESOLVED
                    └→ ABORTED (긴급정지·한도)
```

오류/무효 사유:
- INSUFFICIENT_BALANCE
- MIN_ORDER_NOT_MET
- TRADING_DISABLED
- EMERGENCY_STOP_ACTIVE
- LEG_RISK_LIMIT_EXCEEDED
- ORDER_REJECTED
- STALE_SIGNAL (신호 기준 호가가 이미 만료)

## 9. 비기능 요구사항

- Decimal 기반 정산, 거래소 precision·lot size 준수
- 동시 제출 지연 최소화(같은 사이클 내), 신호 만료(stale) 시 실행 금지
- 거래 키와 시세/출금 키 분리(`PROJECT_PRD.md` §8)
- PAPER/LIVE 동일 코드 경로, 어댑터만 교체
- 모든 실거래는 한도(건당·일일·자산별) 적용
- 멱등성: 실행 요청에 Idempotency-Key

## 10. API 및 데이터 변경

API(후속):
- `GET /api/v1/inventory` — 거래소별 재고·드리프트 (USER)
- `GET /api/v1/executions` — 실행·손익 이력 (USER)
- `PATCH /api/v1/strategy/inventory` — 파라미터 설정 (OPERATOR)
- `POST /api/v1/strategy/inventory/mode` — PAPER/LIVE 전환 (ADMIN)
- `POST /internal/v1/executions/{id}/submit` — 주문 실행(내부·거래 키 서비스)

데이터:
- `inventory_balances`(exchange, asset, available, locked, target_ratio, updated_at)
- `execution_orders`(opportunity_id, exchange, side, qty, price, fee, status, txless=true)
- `execution_results`(buy_order, sell_order, matched_qty, realized_pnl, fees, created_at)
- `rebalance_tasks`(from_exchange, to_exchange, asset, amount, status) → 승인형 출금 연계
- 플래그: `TRADING_ENABLED`(기본 false), `INVENTORY_STRATEGY_MODE`=PAPER

## 11. UI 명세

- 거래소별 재고 카드(base/quote·목표 비중·드리프트 게이지)
- 실행 이력 테이블(체결률·실현 손익·수수료)
- PAPER/LIVE 모드 배지와 긴급정지 버튼
- 리밸런싱 작업 목록(승인형 출금으로 이동 링크)

## 12. 수용 기준

- [ ] Given PAPER 모드, When 유효 기회 신호, Then 실주문 없이 가상 체결·손익이 기록된다.
- [ ] Given 한쪽 가용잔고 부족, Then INSUFFICIENT_BALANCE로 실행하지 않는다.
- [ ] Given `EMERGENCY_STOP=true`, Then 모든 실행이 ABORTED 된다.
- [ ] Given 한쪽만 체결, Then matched_qty로 정산하고 초과분을 정책대로 처리한다.
- [ ] Given 드리프트가 임계치 초과, Then 리밸런싱 작업이 생성된다(자동 출금은 아님).
- [ ] Given 신호 기준 호가가 stale, Then STALE_SIGNAL로 실행하지 않는다.

## 13. 검증 계획

- 단위: 정산(부분체결·leg matching), 드리프트 계산, 한도·플래그 가드, 손익 계산
- 통합: 엔진 신호 → PRECHECK → (모킹) 주문 → 정산 → 재고 갱신
- 장애: 한쪽 주문 타임아웃, 거래소 거부, 잔고 동기화 지연, 동시 신호 폭주
- 시뮬: 과거 호가 리플레이로 PAPER 손익 검증, 스프레드시트 대조

## 14. 배포 및 롤백 (단계 개방)

```text
1) PAPER 전용 (TRADING_ENABLED=false, MODE=PAPER)  ← 여기서 충분히 검증
2) 소액 LIVE, 단일 거래소쌍, 낮은 한도
3) 거래소쌍·자산·한도 점진 확대
4) 리밸런싱(승인형 출금) 연결 → 비로소 전송형과 합류
```

- 롤백: 즉시 PAPER 전환 또는 `EMERGENCY_STOP=true`, 거래 키 비활성화, 한도 0.
- 롤백 트리거: 체결률 급락, 비정상 손익, leg-risk 한도 초과, 잔고 불일치.

## 15. 재고형 → 전송형 전환 경로

재고형과 전송형은 **같은 계산 엔진**(`FEATURE_ARBITRAGE_ENGINE.md`)을 공유한다. 차이는 "전송이 필요한가"뿐이다.

| 구분 | 재고형(INVENTORY) | 전송형(TRANSFER) |
|---|---|---|
| 전송 필요 | ❌ (동시 체결) | ⭕ (매 기회마다) |
| 핵심 위험 | leg-risk, 재고 드리프트 | 전송 지연·네트워크·키 |
| 전송 사용처 | 리밸런싱 시에만 | 실행 핵심 경로 |
| 선행 조건 | 양쪽 사전 자금 배치 | `EXCHANGE_TRANSFER_GUIDE.md` 검증 완료 |

전환 절차:
1. 재고형을 LIVE 소액까지 검증.
2. 리밸런싱을 승인형 출금으로 안정 운용(전송 파이프라인 실전 검증).
3. 전송 가능 거래소·자산을 `EXCHANGE_TRANSFER_GUIDE.md` 체크리스트로 확정.
4. 전송형은 **재고형 위에 얹는 옵션**으로 개방(안전마진·전송시간 위험 반영).

## 16. 리스크와 열린 질문

- leg-risk: 동시 체결 실패 → IOC·한도·자동 청산으로 제한
- 재고 편중: 한쪽 소진 → 리밸런싱 임계치·주기 설계
- 거래소 점검/주문 거부 → PRECHECK·서킷브레이커
- 열린 질문:
  - [ ] 목표 재고 비중 기본값(50/50 vs 동적)?
  - [ ] leg-risk 초과분 처리: 즉시 청산 vs 다음 사이클 흡수 기본값?
  - [ ] 리밸런싱 주기: 임계치 기반 vs 시간 기반?
  - [ ] LIVE 첫 적용 거래소쌍은 어디로 할 것인가?

## 17. 완료 정의

- [ ] PAPER 모드 구현·검증, 손익·재고 정확성 확인
- [ ] 가드(플래그·한도·긴급정지)와 감사 로그 검증
- [ ] leg-risk·드리프트·리밸런싱 작업 생성 검증
- [ ] 전송형 전환 경로(§15) 문서·연계 지점 확인
