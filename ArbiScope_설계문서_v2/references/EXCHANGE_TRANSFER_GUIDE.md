# 거래소별 전송(출금·입금) 가이드

- 문서 버전: v0.1 (Draft / 조사 노트)
- 작성일: 2026-06-13
- 분류: Reference (전송형 아비트라지·승인형 출금 설계 입력 자료)
- 관련 문서: `../features/FEATURE_APPROVED_WITHDRAWAL.md`, `../features/FEATURE_INVENTORY_STRATEGY.md`

> ⚠️ **경고.** 본 문서는 설계·조사용 참고 자료다. API 엔드포인트·수수료·지원 네트워크·트래블룰 정책은 **수시로 변경**되므로, 실제 구현·운용 전에 반드시 각 거래소 **공식 문서로 재검증**해야 한다. "검증 필요"로 표시된 값은 코드에 하드코딩하지 말고 §9의 데이터 소스(API 또는 운영자 설정)에서 동적으로 가져온다.

---

## 1. 목적과 범위

- 목적: 거래소 간 코인 전송 방법(출금 API·화이트리스트·네트워크·트래블룰)을 **한 문서에서 비교**할 수 있게 한다.
- 범위: MVP 4개 거래소(Upbit, Binance, OKX, Bybit)를 상세히, 나머지 확장 거래소는 §8 템플릿으로 동일 항목을 채운다.
- 비범위: 실제 키 발급, 실제 출금 실행 절차(이는 `FEATURE_APPROVED_WITHDRAWAL.md`가 다룬다). 본 문서는 **무엇을·어떻게 호출하는가의 사실 정리**까지만 다룬다.

---

## 2. 전송의 공통 개념

코인 전송 = **출금 거래소에서 출금 → 블록체인 전파·확인 → 입금 거래소에서 입금 인식**의 3단계다.

| 개념 | 설명 | 왜 중요한가 |
|---|---|---|
| 네트워크/체인 | 같은 자산도 여러 네트워크 존재(USDT: ERC20/TRC20/BEP20/Arbitrum…) | **출금·입금 네트워크 불일치 = 영구 손실** |
| 메모/태그 | 일부 자산·거래소는 destination tag/memo 필수(XRP, XLM, EOS, 일부 거래소 공용지갑) | 누락 시 입금 미반영·복구 곤란 |
| 컨트랙트 주소 | 동일 티커라도 컨트랙트가 다른 위조·중복 토큰 존재 | 자산 식별은 티커가 아닌 컨트랙트로 |
| 화이트리스트(주소록) | 사전 등록된 주소로만 출금 허용 | API 자동 출금은 사실상 화이트리스트 필수 |
| 트래블룰 | VASP 간 송수신자 신원 공유 의무(한국 강제) | 미인증 주소로의 출금 차단 가능 |
| 확인 수(confirmations) | 입금 인식까지 필요한 블록 수 | 전송 소요시간·기회 소멸 시간 결정 |
| 최소 출금량 | 자산·네트워크별 최소 수량 | 미달 시 출금 거부 |
| 출금 수수료 | 보통 **자산 단위**로 차감(예: 0.0002 BTC) | 순수익 계산 시 자산→quote 환산 필요 |

전송 시간 개요(참고치, 검증 필요):
- BTC: 약 10~60분(확인 수에 따라)
- USDT-TRC20: 약 1~3분
- USDT-ERC20: 약 1~10분(가스·혼잡도 의존)

→ 전송 소요시간 동안 가격이 변하므로, **재고형(전송 불필요) 우선**이 원칙이다(`FEATURE_INVENTORY_STRATEGY.md`).

---

## 3. 거래소별 기록 표준 스키마

각 거래소는 아래 항목을 동일하게 채운다(빈칸은 "검증 필요").

1. 출금 API 엔드포인트 / 메서드
2. 지원 네트워크 조회 방법(API)
3. 화이트리스트(주소록) 정책 — API 출금 시 필수 여부
4. 메모/태그 처리 방식
5. API 키 권한·IP 제한 요건
6. 출금 레이트리밋 / 1회 제한
7. 2차 인증(이메일·OTP) 자동화 가능 여부
8. 트래블룰 특이사항
9. 입금 주소·입금 내역 조회 API
10. 검증 필요 항목(수수료·최소량·확인 수)

---

## 4. Upbit (업비트, 한국·KRW)

| 항목 | 내용 |
|---|---|
| 출금 API | 디지털 자산 출금: 출금 요청 엔드포인트(공식 Open API 기준). 글로벌/국내 도메인이 분리됨 — `api.upbit.com` |
| 네트워크 조회 | 출금 가능 정보·체인 조회 API 사용. 자산별 지원 네트워크 동적 조회 |
| 화이트리스트 | **사실상 필수.** 출금 주소는 사전 등록되어야 하며, 등록 시 **상대 거래소에 주소 소유자 검증을 요청**(트래블룰). 상대가 미수신·미승인·검증 실패면 출금 제한 |
| 메모/태그 | 자산별 secondary_address(메모) 지원 |
| API 키 권한 | 출금 권한 별도. **IP 화이트리스트 강력 권장/요구** |
| 2차 인증 | 신규 주소 등록·일부 출금에 카카오/OTP 등 본인확인 수반 가능 → **완전 무인 자동화 제약** |
| 트래블룰 | **VerifyVASP**(Lambda256) 솔루션 사용. ① VV 도입 국내 거래소, ② 본인계정 한정으로 상호 계정주 확인이 연동된 해외 거래소, ③ 미연동이나 위험평가 통과 거래소(입금만) 로 구분. **해외 거래소 출금은 연동·본인계정 조건 충족 시에만 가능** |
| 입금 조회 | 입금 주소 생성·입금 내역 조회 API 제공 |
| 검증 필요 | 자산별 출금 수수료·최소 출금량·확인 수, 해외 거래소 연동 목록(시점별 상이) |

**아비트라지 함의:** Upbit↔해외 거래소 전송은 "**본인 명의 계정 + 트래블룰 연동 거래소**"라는 강한 전제가 붙는다. 연동 목록에 없는 거래소로는 출금이 막힐 수 있다. → MVP 단계에서 Upbit는 **시세 비교·재고형 대상**으로만 쓰고, 전송형은 연동 가능 거래소로 한정.

---

## 5. Binance (바이낸스, USDT)

| 항목 | 내용 |
|---|---|
| 출금 API | `POST /sapi/v1/capital/withdraw/apply` (HMAC SHA256 서명) |
| 네트워크 조회 | `GET /sapi/v1/capital/config/getall` — coin별 `networkList`에서 `network`, `isDefault`, 수수료, 최소량 확인 |
| 화이트리스트 | 주소록 조회 `GET /sapi/v1/capital/withdraw/address/list`(`whiteStatus`). **리테일 계정은 컴플라이언스상 API 자동 출금이 막혀 있는 경우가 많음** → 계정·지역별 가능 여부 사전 확인 필수 |
| 메모/태그 | `addressTag` 파라미터. 메모 미지원 네트워크에서의 처리 규칙 문서 확인 |
| API 키 권한 | "Enable Withdrawals" 권한 별도 + **IP 화이트리스트 필수** |
| 레이트리밋 | SAPI 가중치 기반. 검증 필요 |
| 2차 인증 | 출금 권한 활성화 자체에 2FA/이메일 확인 수반. API 호출은 서명으로 처리하나 계정 정책상 추가 확인 가능 |
| 트래블룰 | Withdraw History V2 등 트래블룰 대응 엔드포인트 존재. 지역별 정책 상이 |
| 입금 조회 | 입금 주소 조회 `GET /sapi/v1/capital/deposit/address`, 입금 내역 `GET /sapi/v1/capital/deposit/hisrec` |
| 검증 필요 | 계정/지역별 **API 출금 허용 여부**(가장 중요), 자산별 수수료·최소량·확인 수 |

---

## 6. OKX (USDT)

| 항목 | 내용 |
|---|---|
| 출금 API | `POST /api/v5/asset/withdrawal` — body: `ccy`, `amt`, `fee`, `dest`, `chain`, `toAddr` |
| 네트워크 조회 | 통화 설정/체인 조회 API(`/api/v5/asset/currencies` 계열). `chain`은 `USDT-TRC20` 형식 |
| 화이트리스트 | **Withdrawal Allowlist** 활성 시 주소록(Address Book) 등록 주소로만 출금 가능, 신규 주소 수동입력 차단 |
| 메모/태그 | `toAddr`에 `주소:태그` 형식 등 자산별 규칙. 검증 필요 |
| API 키 권한 | "Withdraw" 권한 별도 + IP 바인딩 가능 |
| 레이트리밋 | 엔드포인트별 제한. 검증 필요 |
| 2차 인증 | 출금 권한·allowlist 설정에 보안 인증 수반 |
| 트래블룰 | 지역·상대 VASP에 따라 추가 정보 요구 가능 |
| 입금 조회 | 입금 주소 `/api/v5/asset/deposit-address`, 입금 내역 `/api/v5/asset/deposit-history` |
| 검증 필요 | `chain` 정확 코드, 수수료(`fee` 필수 입력), 최소량, 확인 수 |

---

## 7. Bybit (USDT)

| 항목 | 내용 |
|---|---|
| 출금 API | `POST /v5/asset/withdraw/create` |
| 출금가능액 | `GET /v5/asset/withdraw/withdrawable-amount` |
| 네트워크 조회 | 코인 정보 조회 API에서 지원 체인 확인 |
| 화이트리스트 | **주소 화이트리스트 필수.** 등록 시 이메일·2FA 면제 효과. **마스터 UID API 키로만** 출금 가능 |
| 메모/태그 | tag 파라미터 지원 |
| API 키 권한 | Withdraw 권한 + IP 제한 |
| 레이트리밋 | 5 req/s, 추가로 **체인/코인 조합당 10초에 1회** 제한 |
| 2차 인증 | 화이트리스트 등록 주소는 출금 시 이메일/OTP 면제 |
| 트래블룰 | 지역·금액 기준 KYC/트래블룰 정보 요구 가능 |
| 입금 조회 | 입금 주소·입금 내역 조회 API 제공 |
| 검증 필요 | 체인 코드, 수수료·최소량·확인 수 |

---

## 8. 확장 거래소 후보군 (P1: 20개)

채우기 전 단계의 거래소는 **전송형 대상에서 제외**(시세·재고형만). 아래 값은 조사 시점(2026-06) 기준이며 코드 하드코딩 금지(§9 동적 수집).

### 8.1 후보 20개 (한국 5 + 글로벌 15)

| # | 거래소 | 마켓 | 지역/트래블룰 | MVP |
|---:|---|---|---|:---:|
| 1 | Upbit | KRW·USDT | KR / VerifyVASP | ✅ |
| 2 | Bithumb | KRW | KR / CODE | |
| 3 | Coinone | KRW | KR / CODE | |
| 4 | Korbit | KRW | KR / CODE | |
| 5 | Gopax | KRW | KR / (검증 필요) | |
| 6 | Binance | USDT | 글로벌 | ✅ |
| 7 | OKX | USDT | 글로벌 | ✅ |
| 8 | Bybit | USDT | 글로벌 | ✅ |
| 9 | Coinbase | USD·USDT | 미국 규제 | |
| 10 | Kraken | USD·USDT | 미국 규제 | |
| 11 | KuCoin | USDT | 글로벌 | |
| 12 | Gate.io | USDT | 글로벌 | |
| 13 | MEXC | USDT | 글로벌 | |
| 14 | HTX(Huobi) | USDT | 글로벌 | |
| 15 | Bitget | USDT | 글로벌 | |
| 16 | Crypto.com | USDT | 글로벌 | |
| 17 | Bitfinex | USD·USDT | 글로벌 | |
| 18 | Gemini | USD | 미국 규제 | |
| 19 | BingX | USDT | 글로벌 | |
| 20 | Poloniex | USDT | 글로벌 | |

### 8.2 한국 거래소 트래블룰 (KRW 마켓의 핵심 제약)

- **임계 금액:** 1건 **₩1,000,000 이상** 송금 시 수취인 신원 확인 의무(트래블룰). 이 미만은 상대적으로 자유로우나 거래소별 정책 상이.
- **솔루션 진영:** Upbit = **VerifyVASP**(§4), Bithumb·Coinone·Korbit = **CODE**(2026-01 기준 다수 사업자 연동).
- **연동 회원사 간 출금:** 같은 솔루션 연동 거래소로 보낼 때는 외부 지갑주소 사전등록이 불필요한 경우가 있음(예: CODE 회원사 간).
- **비연동/개인지갑:** ₩100만↑ 송금은 화이트리스트 + 추가정보 등록 필요. 해외 거래소는 **본인계정 + 상호 계정주 확인 연동** 충족 시에만 출금 가능.
- **아비트라지 함의:** KRW 거래소↔해외 거래소 전송은 "연동 + 본인계정" 전제가 강함. **연동 안 된 조합은 전송형 불가 → 재고형으로만 활용.** Gopax 등 미확인 거래소는 검증 전까지 시세 전용.

### 8.3 글로벌 거래소 출금 API 비교 (확인된 항목)

| 거래소 | 출금 엔드포인트 | 화이트리스트(주소록) | IP 제한 | 특이사항 |
|---|---|---|---|---|
| Binance | `POST /sapi/v1/capital/withdraw/apply` | 주소록(`whiteStatus`) | 필수 | **리테일 계정 API 출금 제한 잦음** |
| OKX | `POST /api/v5/asset/withdrawal` | Allowlist | 바인딩 가능 | `fee` 필수 입력, `chain`=`USDT-TRC20` 형식 |
| Bybit | `POST /v5/asset/withdraw/create` | 필수 | O | **마스터 UID 키만**, 체인·코인당 10초 1회 |
| Coinbase | Advanced Trade(`Transfer` scope) | Allowlist | 권장 | **신규 주소 48h 보류**(초기 8h 창 예외) |
| Kraken | `Withdraw`(REST private) | **주소 key 사전등록 필수** | 권장 | 원시 주소가 아닌 **등록 key**로 출금 |
| KuCoin | `POST /api/v3/withdrawals` | 옵션(즐겨찾기 주소) | 가능 | `withdraw_type`=ADDRESS/UID/MAIL/PHONE |
| Gate.io | `POST /wallet/withdrawals`(API v4) | saved / **trusted** 구분 | 가능 | trusted 주소만 추가인증 생략 |
| MEXC | `POST /api/v3/capital/withdraw/apply` | **기본 OFF**(임의 주소 가능) | 가능 | 보안상 화이트리스트 ON 권장, `address`/`memo` 분리 |
| HTX(Huobi) | `POST /v1/dw/withdraw/api/create` | 필수(whitelist) | 가능 | 주소 status: white / white-delaying |
| Bitget | `POST /api/v2/spot/wallet/withdrawal` | 주소록 | **필수** | `transferType=on_chain`, `chain=trc20` |
| Crypto.com | (검증 필요) | (검증 필요) | (검증 필요) | Exchange API 출금 지원 여부 지역별 상이 |
| Bitfinex | (검증 필요, `/v2/auth/w/withdraw` 계열) | (검증 필요) | 가능 | 출금 주소 화이트리스트 옵션 |
| Gemini | (검증 필요) | Approved Addresses 필수 경향 | 가능 | 미국 규제, 신규주소 보류기간 존재 |
| BingX | (검증 필요) | (검증 필요) | (검증 필요) | — |
| Poloniex | (검증 필요) | (검증 필요) | (검증 필요) | — |

> 공통 결론: **거의 모든 거래소가 API 자동 출금에 화이트리스트(주소록)를 요구**한다. 예외적으로 MEXC는 기본 OFF지만, 운용 시 반드시 ON 권장. **MEXC처럼 기본 OFF인 경우가 오히려 위험**(키 유출 시 임의 주소 출금 가능).

### 8.4 신규 거래소 추가 템플릿

신규 거래소는 아래를 채우고, 채우기 전에는 **전송형 제외**.

```text
거래소:
출금 API 엔드포인트/메서드:
네트워크 조회 방법:
화이트리스트 필수 여부 / 등록 절차:
메모·태그 규칙:
API 키 출금 권한 + IP 제한:
출금 레이트리밋 / 1회 제한:
2차 인증 자동화 가능 여부:
트래블룰 특이사항(한국 거주자 관점):
입금 주소·내역 조회 API:
자산별 수수료·최소 출금량·확인 수: (검증 필요)
CCXT 지원 여부 / 공식 WS 여부:
전송형 사용 가부 결론:
```

---

## 9. 데이터 모델 매핑

본 문서의 사실들은 다음 테이블/설정으로 흡수한다(하드코딩 금지).

| 정보 | 저장 위치 | 비고 |
|---|---|---|
| 지원 네트워크·메모필요·컨트랙트·확인수 | `asset_networks` (`TECH_SPEC.md` §8) | 거래소 API로 주기 갱신 |
| 출금 수수료·최소 출금량 | `fee_profiles` | API 또는 운영자 설정, `estimated` 표시 |
| 출금 가능 주소 | `withdrawal_whitelist` (`FEATURE_APPROVED_WITHDRAWAL.md`) | 거래소 주소록과 정합 |
| 입출금 활성 상태 | 거래소 상태/`asset_networks` | DEPOSIT_DISABLED·WITHDRAW_DISABLED 무효 사유 연결 |

---

## 10. 공통 함정 (사고 사례)

- 네트워크 불일치(USDT를 ERC20로 보냈는데 수신은 TRC20만 지원) → **영구 손실**
- 메모/태그 누락 → 입금 미반영, 수동 복구·장기 지연
- 화이트리스트 미등록 주소로 API 출금 시도 → 거부(정상). 등록엔 대기시간 존재
- 트래블룰 미연동 거래소로 출금 → 차단/반려
- 출금 수수료를 quote 통화로 오인 계산 → 순수익 왜곡(수수료는 보통 자산 단위)
- 리테일 계정 API 출금 비허용(특히 Binance) → 자동화 불가 구간

---

## 11. 검증 체크리스트 (구현 전 필수)

- [ ] 각 거래소 **API 출금 허용 여부**(계정·지역) 확인
- [ ] 출금 권한 키와 시세/거래 키 **분리** 발급
- [ ] 출금 키 **IP 화이트리스트** 적용
- [ ] 대상 자산·네트워크 **화이트리스트 등록 + 트래블룰 검증 완료**
- [ ] 자산별 수수료·최소량·확인 수 **API로 동적 수집**
- [ ] 메모/태그 필요 자산 식별 및 검증 로직
- [ ] 입금 내역 조회로 **도착 확인(TXID·confirmations)** 파이프라인
- [ ] Idempotency-Key로 **중복 출금 방지**
- [ ] 응답 불확실 시 **자동 재출금 금지 → MANUAL_REVIEW**

---

## 12. 출처

조사 시점 2026-06. 정책·엔드포인트는 변경될 수 있으므로 공식 문서 재확인 필요.

- [Binance — Withdraw (capital/withdraw)](https://developers.binance.com/docs/wallet/capital/withdraw)
- [Binance — Fetch withdraw address list](https://developers.binance.com/docs/wallet/capital/fetch-withdraw-address)
- [Binance — Withdraw History V2 (Travel Rule)](https://developers.binance.com/docs/wallet/travel-rule/withdraw-history-v2)
- [Upbit Developer Center — Withdrawal addresses](https://global-docs.upbit.com/reference/list-withdrawal-addresses)
- [What you should know about Korea travel rule (Upbit, Bithumb)](https://zoomex.zendesk.com/hc/en-us/articles/35618314331417-What-you-should-know-about-Korea-travel-rule-Upbit-Bithumb)
- [Notabene — VerifyVASP messaging protocol](https://notabene.id/travel-rule-messaging-protocols/verifyvasp)
- [OKX — API v5 guide](https://www.okx.com/docs-v5/en/)
- [OKX — How do I enable allowlist](https://www.okx.com/en-us/help/how-do-i-enable-allowlist-app)
- [Bybit — Withdraw (v5/asset/withdraw)](https://bybit-exchange.github.io/docs/v5/asset/withdraw)
- [Bybit — Get Withdrawable Amount](https://bybit-exchange.github.io/docs/v5/asset/balance/delay-amount)
- [Bybit — Manage Withdrawal Address Book](https://www.bybit.com/en/help-center/article/How-to-Manage-Your-Withdrawal-Address-Book)
- [KuCoin — Withdraw (V3)](https://www.kucoin.com/docs-new/api-3470146)
- [Gate API v4 — Wallet](https://www.gate.com/docs/developers/apiv4/en/)
- [Gate — Whitelist Withdrawal Addresses](https://www.gate.com/help/guide/deposit_withdrawa/22597/how-to-whitelist-withdrawal-addresses-on-web)
- [Kraken — Withdraw Funds](https://docs.kraken.com/api/docs/rest-api/withdraw-funds/)
- [Kraken — Funding via the API](https://support.kraken.com/hc/en-us/articles/13307454640020-Funding-via-the-API)
- [HTX(Huobi) — Create a Withdraw Request](https://huobius.readme.io/reference/post_v1-dw-withdraw-api-create)
- [Bitget — Withdraw](https://www.bitget.com/api-doc/spot/account/Wallet-Withdrawal)
- [MEXC — Spot V3 API docs](https://mexcdevelop.github.io/apidocs/spot_v3_en/)
- [Coinbase — Restrict crypto withdrawal (Address Book whitelisting)](https://help.coinbase.com/en/exchange/managing-my-account/how-does-whitelisting-in-the-address-book-work)
- [Coinone — 출금 가능 가상자산 사업자 리스트(트래블룰)](https://support.coinone.co.kr/support/solutions/articles/31000167814)
- [Bithumb — 트래블룰 FAQ](https://www.bithumb.com/customer_support/info_guide/travel-rule/4313)
