# 거래소 수수료 비교 & `fee_profiles` 구체화

- 문서 버전: v0.1 (Draft / 조사 노트)
- 작성일: 2026-06-13
- 분류: Reference (수수료 데이터 입력 자료)
- 관련 문서: `./DATABASE_SCHEMA.md` (`fee_profiles`), `./EXCHANGE_TRANSFER_GUIDE.md` (출금 수수료), `../features/FEATURE_ARBITRAGE_ENGINE.md`, `./ARBITRAGE_STRATEGIES.md`

> ⚠️ **경고.** 수수료는 **VIP 등급·거래량·네이티브 토큰 보유·프로모션·시점**에 따라 크게 달라진다. 아래 값은 조사 시점(2026-06) **기본(base) 등급 추정**이며, 반드시 **거래소 API/공식 페이지로 동적 수집·검증**한다(하드코딩 금지 → `fee_profiles`). "검증 필요" 표시 유지.

---

## 1. 목적

거래 수수료를 거래소·마켓별로 비교해 **순수익 계산의 비용 항목**(`cost_buy_fee`, `cost_sell_fee`)과 `fee_profiles` 테이블 채우기의 기준을 만든다. 출금/네트워크 수수료는 별도(`EXCHANGE_TRANSFER_GUIDE.md`).

---

## 2. 개념

- **maker / taker**: 호가를 거는 주문(maker)이 보통 더 싸고, 즉시 체결(taker)이 비싸다. 아비트라지 동시 체결은 대개 **taker 2회**로 보수적으로 잡는다.
- **리베이트(음수 maker)**: 고VIP/마켓메이커는 maker 수수료가 **음수**(받는 구조)일 수 있음 → `fee_profiles.maker_fee`는 음수 허용.
- **네이티브 토큰 할인**: Binance(BNB), OKX(OKB) 등 보유·소각 시 할인.
- **마켓별 차이(중요)**: 한국 거래소는 **KRW 마켓 ≪ USDT/BTC 마켓** 수수료. 교차통화 차익은 보통 **KRW 마켓(저수수료)** 을 사용 → `fee_profiles`는 **심볼/마켓 단위로 분리**(`symbol_id`).
- **정산 통화·할인 적용**: 일부는 별도 토큰으로 수수료 차감. 계산 시 통화 일관성 주의.

---

## 3. 한국 거래소 (KRW 마켓 핵심)

| 거래소 | KRW 마켓 | USDT/BTC 마켓 | 비고 |
|---|---|---|---|
| **Upbit** | ~0.05% (maker=taker) | ~0.25% | KRW가 훨씬 저렴 |
| **Bithumb** | ~0.04% (등급별 할인) | ~0.04%~0.25% | 거래량 할인 |
| **Coinone** | ~0.05% (KRW) | maker/taker ~0.25% | taker 등급별 0.02~0.1% |
| **Korbit** | maker 0.08%→0%, taker 0.2%→0.01% | 검증 필요 | 고볼륨 maker 0% 가능 |

> 한국 거래소는 **선물·레버리지 제공이 법적으로 금지**(retail) → 펀딩 전략의 선물 다리 불가, 현물·재고형·교차통화 대상만(§5, `FEATURE_FUNDING_BASIS.md`).

---

## 4. 글로벌 거래소 (현물 spot, base 등급 추정)

| 거래소 | maker | taker | 할인 | 비고 |
|---|---|---|---|---|
| **Binance** | ~0.10% | ~0.10% | BNB 시 ~0.075% | |
| **OKX** | ~0.08% | ~0.10% | OKB | maker 최저 |
| **Bybit** | ~0.10% | ~0.10% | — | |
| KuCoin | ~0.10% | ~0.10% | KCS | 검증 필요 |
| Gate.io | ~0.10%대 | ~0.10%대 | GT | 검증 필요 |
| MEXC | 저수수료/프로모 잦음 | | | 검증 필요 |
| Bitget | ~0.10%대 | | BGB | 검증 필요 |
| Coinbase/Kraken/Gemini | 등급·상품별 상이 | | | 검증 필요 |

---

## 5. 선물(Perpetual) 수수료 — 펀딩 전략용

펀딩 전략(`FEATURE_FUNDING_BASIS.md`)은 **글로벌 파생 거래소만** 대상(한국 거래소 제외).

| 거래소 | perp maker | perp taker | 비고 |
|---|---|---|---|
| Binance Futures | ~0.02% | ~0.04%~0.05% | BNB 할인 |
| OKX Perp | ~0.02% | ~0.05% | OKB |
| Bybit Perp | ~0.02% | ~0.055% | |
| Bitget Perp | ~0.02% | ~0.06% | |

> 선물 수수료는 현물보다 낮은 편이나 **시점·등급 변동** 큼 → 검증 필요. 펀딩 순수익 = 펀딩 수취 − (현물 진입/청산 + 선물 진입/청산 수수료 + 슬리피지).

---

## 6. `fee_profiles` 매핑

`DATABASE_SCHEMA.md` A.2 `fee_profiles` 채우는 규칙:

| 컬럼 | 채우는 값 |
|---|---|
| exchange_id | 거래소 |
| symbol_id | **마켓별 분리**(KRW vs USDT). null=거래소 기본 |
| maker_fee / taker_fee | 위 표 → **API 우선**, 없으면 운영자 입력 |
| source | `api`(자동) / `manual`(수기) |
| is_estimated | API 미확보·추정 시 `true` → UI `estimated` 배지·기회 `estimated_fields` |
| effective_from | 변경 이력 추적(등급/프로모 변동 대응) |

규칙:
- **하드코딩 금지** — 거래소 수수료 API(예: Binance `account`/`tradeFee`, OKX/Bybit 등)로 주기 갱신.
- **음수 maker(리베이트) 허용** — `NUMERIC(38,18)` 부호 보존.
- 추정값은 반드시 `is_estimated=true`로 표시(엔진이 순수익에 보수적으로 반영).
- 순수익 계산 기본은 **taker×2**(동시 체결 가정). 메이커 전략 도입 시 별도.

---

## 7. 검증 체크리스트

- [ ] 각 거래소 수수료를 **API로 동적 수집**(등급 반영)
- [ ] KRW vs USDT/BTC 마켓을 **심볼 단위로 분리** 저장
- [ ] 네이티브 토큰 할인 적용 여부·정산통화 처리
- [ ] 리베이트(음수 maker) 케이스 검증
- [ ] 추정값 `estimated` 표시가 기회 응답까지 전파
- [ ] 선물 수수료는 펀딩 전략에서만, 글로벌 거래소 한정

## 8. 출처

조사 시점 2026-06. 등급·프로모로 변동하므로 인용 주의·재확인 필수.
- [Binance Fees 2025 (CoinSpot)](https://coinspot.io/en/analysis/binance-fees-2025-the-ultimate-guide/)
- [OKX vs Binance 2025 (Datawallet)](https://www.datawallet.com/crypto/okx-vs-binance)
- [Bybit Fees Explained (Traders Union)](https://tradersunion.com/brokers/crypto/view/bybit/fees/)
- [South Korean Exchanges: Regulations & Fees (Bitget Academy)](https://www.bitget.com/academy/korea-crypto-exchang)
- [Best Crypto Exchanges in South Korea (Paybis)](https://paybis.com/blog/best-crypto-exchanges-korea/)
- [Upbit Trading Fees (Cryptowisser)](https://www.cryptowisser.com/exchange/upbit/)
