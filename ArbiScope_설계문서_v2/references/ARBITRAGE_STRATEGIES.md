# 아비트라지 전략·방법 보완

- 문서 버전: v0.1 (Draft)
- 작성일: 2026-06-13
- 분류: Reference (전략 카탈로그)
- 관련 문서: `../features/FEATURE_ARBITRAGE_ENGINE.md`, `../features/FEATURE_INVENTORY_STRATEGY.md`, `./INVENTORY_REBALANCING_MODEL.md`, `./EXCHANGE_TRANSFER_GUIDE.md`, `../PROJECT_PRD.md` §12(제외)

> 출처 주: 전략 분류·방법은 일반론이며 §10에 출처를 정리했다. **수익성·규제·가능성은 시점·거래소·관할에 따라 다르므로** 실행 전 검증 필수.

---

## 1. 목적

ArbiScope가 다룰/배제할 아비트라지 전략을 **한눈에 비교**하고, 본 프로젝트(CEX 현물·한국 지향·모니터링 우선·재고형 먼저)에 어떤 단계로 적용할지 정한다. 계산 엔진의 `strategy_type` 확장 후보도 정의한다.

---

## 2. 전략 분류 (Taxonomy)

| 전략 | 정의 | 전송 필요 | 핵심 위험 | 본 프로젝트 |
|---|---|---|---|---|
| **공간(전송형) Cross-exchange Transfer** | 싼 거래소 매수 → 다른 거래소로 전송 → 비싼 곳 매도 | ⭕ 매 기회 | 전송시간·네트워크·키 | 후속(전송형) |
| **공간(재고형) Inventory / pre-funded** | 양쪽에 미리 자금, 동시 매수·매도, 주기적 리밸런싱 | ❌ (리밸런싱 시만) | leg-risk·드리프트 | **1순위(P2 우선)** |
| **교차통화(김치 프리미엄) KRW↔USDT** | 원화 마켓과 USDT 마켓의 환산가 차이 | 위 둘 중 하나 | 환율·송금한도·트래블룰 | **핵심 렌즈(MVP 탐지)** |
| **삼각 Triangular (거래소 내)** | A→B→C→A 한 거래소 내 3쌍 순환 | ❌ (전송 없음) | 빠른 소멸·수수료 3회 | 후보(현재 제외) |
| **펀딩비/현물-선물 Cash-and-carry** | 현물 매수 + 무기한 선물 매도로 베이시스·펀딩 수취 | ❌ | 청산·펀딩 반전·증거금 | 후속(선물 헤지, P2) |
| **통계적 Statistical / pairs** | 평균회귀 기반 통계 베팅 | ❌ | 비-무위험(모델 위험) | 제외(순수 차익 아님) |
| **DEX-CEX / 크로스체인 브리지** | 온체인↔거래소, 브리지 경유 | ⭕ | 브리지 해킹·가스·MEV | 제외(PRD §12) |

> MVP는 **탐지(모니터링)만**. 위 분류 중 공간형(전송/재고)과 교차통화를 **탐지 대상**으로, 나머지는 향후 후보/제외.

---

## 3. 교차통화(김치 프리미엄) 심화 — 한국 핵심

한국 거래소(원화)와 글로벌(USDT)의 동일 자산 가격을 **USDT 환산**해 비교하면 구조적 차이가 나타난다(소위 김치 프리미엄). 역사적으로 평균 약 4~5%, 상승장에서는 50% 이상까지 벌어진 적도 있다(시점 의존, §10 출처).

- **방향성**: 프리미엄(국내가 비쌈) ↔ **역프리미엄(국내가 쌈)** 둘 다 발생하며, 최근 BTC·USDT에서 역프리미엄도 관찰됐다. 엔진은 양방향 조합을 모두 평가(이미 `FEATURE_ARBITRAGE_ENGINE` FR-1).
- **환산 필수**: `USDT 환산가 = KRW 가격 / (USDT/KRW)` (`INVENTORY_REBALANCING_MODEL`·PRD §6). 실시간 USDT/KRW 없이는 비교 무의미.
- **왜 프리미엄이 생기고, 왜 포착이 어려운가(자본통제)**:
  - 프리미엄의 근본 원인이 곧 차익의 장벽이다 — **자본통제가 차익거래를 막아 가격차가 유지**된다.
  - 외국환거래법상 **개인 해외송금 연간 한도**, 일정 금액(예: 연 USD 5만 초과) 증빙 요구 → 자금을 빠르고 크게 옮기기 어렵다.
  - 원화 거래는 **실명 국내 계좌**가 필요하고, **트래블룰**(`EXCHANGE_TRANSFER_GUIDE` §8.2)로 연동 거래소·본인계정 한정.
  - 금융당국(FSC)의 국경간 거래 모니터링 강화로 마찰 증가.
  - "다시 원화로 들여올 때 같은 자본통제에 또 걸린다" → 왕복이 핵심 난점.
  - 프리미엄 해소(전송) 동안 가격·환율 변동.
  - → **재고형**이 이 마찰을 가장 잘 회피(전송 없이 양쪽 동시 체결).
- **주의**: 외국환·자금이동 관련 규제는 시점·개인 상황에 따라 다름. 본 문서는 거래 설계용이며 법률 자문이 아님(PRD §12 "세금·법률 자동 판단" 제외). **규제 준수는 사용자 책임.**

---

## 4. 실행 방법(Execution methods)

| 방법 | 설명 | 장점 | 단점 | 적용 |
|---|---|---|---|---|
| **테이커 IOC 동시 체결** | 양쪽 즉시체결-잔량취소 동시 제출 | 즉시·확실 | 테이커 수수료·체결확률 | 재고형 기본(`FEATURE_INVENTORY_STRATEGY` §5.2) |
| **메이커 지정가 포스팅** | 한쪽을 지정가로 걸어 리베이트/저수수료 | 비용↓ | 미체결·편향 노출 | 고급(후속) |
| **부분체결 정산** | matched = min(buy_filled, sell_filled) | leg-risk 제한 | 초과분 처리 필요 | 재고형(§5.3) |
| **깊이 비례 주문 크기** | VWAP 깊이 한도 내로 q 제한 | 슬리피지 억제 | 1회 수익↓ | 수치모델 §4 |

핵심 원칙(엔진과 일치):
- 가격 기준은 **ask·bid**(체결가 last 아님), 거래 가능성은 **VWAP**.
- 호가 깊이 슬리피지는 **VWAP에 포함**, 별도 항목은 실행 안전버퍼(중복 차감 금지).

---

## 5. 왜 실제 수익은 작아지는가 (Edge 축소 요인)

표면 스프레드가 커 보여도 차감 후 음수가 되기 쉽다. 엔진이 이미 반영하는 항목 + 추가 고려:

- 매수·매도 **양쪽 수수료**(테이커 2회).
- **슬리피지**(얕은 호가 → VWAP 악화).
- **출금 수수료 + 전송 시간**(전송형). 보통 자산 단위 수수료(예: 0.0002 BTC).
- **환율 스프레드/변동**(교차통화).
- **입출금 한도·중단·점검**, 트래블룰 지연.
- **경쟁**(타 봇)과 거래소 **지연·레이트리밋**.
- → 그래서 **안전마진·실행버퍼·유동성 필터·stale 제외**가 필수(엔진 무효 사유와 연결).

---

## 6. 리스크 관리 방법

| 리스크 | 대응 | 문서 |
|---|---|---|
| 얕은 유동성 | VWAP·깊이 한도·INSUFFICIENT_LIQUIDITY | ENGINE FR-1·2 |
| 데이터 지연 | stale 3초 제외 | PRD §6 |
| 전송시간·가격변동 | **재고형 우선**·안전마진 | INVENTORY_STRATEGY |
| 네트워크/컨트랙트 불일치 | 네트워크·컨트랙트 검증, 공통망 필수 | TRANSFER_GUIDE §10 |
| 거래소 카운터파티(출금중단·지급불능) | 자본 분산·한쪽 과다 배치 지양·드리프트 모니터 | REBALANCING_MODEL |
| 환율 왜곡 | 다중 출처 USDT/KRW 검토 | PRD §15 열린질문 |
| 키 유출 | 키 분리·읽기전용 키·출금키 격리 | AUTH_AND_ACCESS §6 |
| 과노출 | 건당·일일·자산별 한도, leg-risk 한도, 긴급정지 | INVENTORY_STRATEGY §9 |

---

## 7. `strategy_type` 확장 후보

현재: `TRANSFER`, `INVENTORY`. 향후 후보(도입 시 enum·DB CHECK·UI 배지 추가):

| 값 | 의미 | 상태 |
|---|---|---|
| `TRANSFER` | 전송형 | 정의됨 |
| `INVENTORY` | 재고형 | 정의됨(우선) |
| `TRIANGULAR` | 거래소 내 삼각 | 후보(현재 PRD §12 제외) |
| `FUNDING` | 현물-선물 펀딩/베이시스 | 후속(P2 선물 헤지) |

> 교차통화(김치 프리미엄)는 별도 타입이 아니라 **TRANSFER/INVENTORY 위에 적용되는 통화 차원**으로 본다(환산이 곧 가격 비교의 전제).

---

## 8. 본 문서가 기존 설계에 주는 보완점

- 엔진은 이미 모든 조합·양방향을 평가하므로 **김치 프리미엄/역프리미엄은 추가 코드 없이 탐지**됨 — 단 USDT/KRW 환산·표시가 전제(이미 반영).
- 삼각(`TRIANGULAR`)·펀딩(`FUNDING`)은 **후보로 명문화**해 두되 MVP·P2 범위 밖 유지.
- 통계적 차익은 "무위험 차익"이 아니므로 **명시적으로 제외**(스코프 오염 방지).

---

## 9. 추후 보강 (TODO)

- [x] 웹 리서치로 전략 분류·실행 방법 출처 보강(§10).
- [x] 김치 프리미엄 자본통제·역프리미엄 동향 반영(§3).
- [x] 펀딩비/베이시스 전략을 별도 Feature로 구체화 → `../features/FEATURE_FUNDING_BASIS.md`.
- [ ] 거래소별 메이커/테이커·리베이트 비교(=`fee_profiles`로 흡수).
- [ ] 수치(프리미엄 폭·펀딩 수익률)는 시점 의존 — 정기 갱신.

## 10. 출처

조사 시점 2026-06. 수익률·프리미엄 수치는 시점 의존이므로 인용에 주의.

전략 분류·실행:
- [Wundertrading — Arbitrage Trading: Strategies, Risks & Examples](https://wundertrading.com/journal/en/what-is-arbitrage-trading)
- [CryptoNews — What is Crypto Arbitrage?](https://cryptonews.com/academy/what-is-crypto-arbitrage/)
- [CoinAPI — 3 Statistical Arbitrage Strategies in Crypto](https://www.coinapi.io/blog/3-statistical-arbitrage-strategies-in-crypto)
- [SDLC Corp — Types of Crypto Arbitrage Strategies](https://sdlccorp.com/post/types-of-crypto-arbitrage-strategies-which-one-fits-your-trading-style/)

김치 프리미엄·자본통제:
- [The Block — What is the Kimchi Premium?](https://www.theblock.co/learn/251472/what-is-the-kimchi-premium)
- [ScienceDirect — Stablecoin and cross-border crypto market integration](https://www.sciencedirect.com/science/article/abs/pii/S0165176525005415)
- [ScienceDirect — Nonlinear dynamics of Kimchi premium](https://www.sciencedirect.com/science/article/pii/S0264999324000828)
- [Bitcoin World — Reverse Kimchi Premium](https://bitcoinworld.co.in/reverse-kimchi-premium-btc-usdt/)

펀딩비/현물-선물:
- [Messari — Crypto Funding Rate Strategy](https://messari.io/copilot/share/crypto-funding-rate-strategy-ae3590b6-6a11-48c4-8e0e-d4679162d6f3)
- [ArbPing — Funding Rate Arbitrage Risks](https://arbping.com/blog/funding-rate-arbitrage-risks)
- [MetaMask — Perpetual futures liquidation mechanics](https://metamask.io/news/perpetual-futures-liquidation-mechanics)
- [Gate Learn — Perpetual Contract Funding Rate Arbitrage](https://www.gate.com/learn/articles/perpetual-contract-funding-rate-arbitrage/2166)
