# 글로벌 가상자산 거래소 가격 비교·아비트라지 대시보드
## PRD · 기능명세서 · 기술설계서 · Codex 개발지시서

- 문서 버전: v1.0
- 작성일: 2026-06-13
- 프로젝트 가칭: **ArbiScope**
- 1차 목표: 20개 거래소의 BTC/USDT 가격과 호가를 한 화면에서 비교하고, 최저 매수 거래소·최고 매도 거래소·예상 순수익 1위 조합을 실시간 표시한다.
- 2차 목표: 검증된 거래소에 한해 주문 자동화와 승인형 자산 전송을 제공한다.
- 중요 원칙: **시세 수집, 주문 실행, 출금 실행을 서로 다른 권한과 프로세스로 분리한다.**

---

# 1. 제품 개요

## 1.1 배경

가상자산은 거래소마다 가격, 유동성, 거래 수수료, 출금 수수료, 지원 네트워크, 입출금 상태가 다르다. 단순히 최저가와 최고가만 비교하면 실제 수익 가능성을 판단할 수 없다.

본 시스템은 다수 거래소의 실시간 호가를 표준화하고 아래 비용을 반영해 실제 거래 가능한 아비트라지 기회를 계산한다.

- 매수·매도 거래 수수료
- 주문 수량 기준 예상 슬리피지
- 자산 출금 수수료
- 네트워크 수수료
- KRW/USDT 환산 비용
- 입출금 가능 여부
- 지원 네트워크 일치 여부
- 데이터 지연시간
- 예상 전송시간 및 가격 변동 안전마진

## 1.2 제품 목표

### MVP 목표

1. 20개 거래소 시세를 한 화면에 표시한다.
2. BTC/USDT, ETH/USDT 등 선택 종목의 최우선 매수·매도 호가를 수집한다.
3. 최저 매수가와 최고 매도가를 하이라이트한다.
4. 거래 비용을 차감한 예상 순수익을 계산한다.
5. 실시간 데이터 지연과 오류 상태를 표시한다.
6. 임계치 이상의 기회가 발생하면 텔레그램으로 알린다.
7. 실제 주문이나 출금은 실행하지 않는다.

### 2단계 목표

1. 지정 거래소에 대해 자동 주문을 지원한다.
2. 사전 배치된 자산으로 동시 매수·매도하는 재고형 아비트라지를 지원한다.
3. 출금은 사용자가 대시보드에서 승인한 경우에만 실행한다.
4. 입금 확인 후 후속 주문을 자동 실행한다.

### 3단계 목표

1. 화이트리스트에 등록된 주소·네트워크에 한해 제한적 자동 출금을 지원한다.
2. 건당·일일 한도, 이상 징후 감지, 긴급 중지 기능을 적용한다.
3. 전송형·재고형·헤지형 전략을 구분해 운영한다.

## 1.3 비목표

MVP에서는 다음 기능을 구현하지 않는다.

- 무제한 완전 자동 출금
- 무검증 신규 거래소 자동 등록
- 선물 레버리지 거래
- 삼각 아비트라지
- DEX·브리지 아비트라지
- 법률·세무 자동 판단
- 수익 보장
- 거래소 정책 우회

---

# 2. 대상 사용자

## 2.1 주요 사용자

- 여러 거래소의 가격 차이를 실시간으로 보고 싶은 개인 투자자
- 기존 자동매매 봇을 운영하며 아비트라지 모듈을 추가하려는 개발자
- 가격 차이, 거래 비용, 입출금 상태를 함께 비교하려는 운영자

## 2.2 사용자 시나리오

### 시나리오 A: 가격 비교

1. 사용자가 BTC/USDT를 선택한다.
2. 20개 거래소의 매수호가·매도호가·거래량·지연시간을 확인한다.
3. 최저 매수 거래소와 최고 매도 거래소가 자동으로 강조된다.
4. 표면 스프레드와 예상 순수익을 구분해 확인한다.

### 시나리오 B: 기회 알림

1. 사용자가 예상 순수익 기준을 0.7%로 설정한다.
2. 시스템이 수수료·슬리피지·출금비를 포함해 기회를 계산한다.
3. 조건을 만족하면 텔레그램으로 거래소 조합과 예상 손익을 전송한다.

### 시나리오 C: 승인형 전송

1. 시스템이 매수·매도 거래소와 전송 네트워크를 제안한다.
2. 사용자가 주소, 네트워크, 수량, 수수료를 확인한다.
3. 사용자가 명시적으로 승인한다.
4. 출금 전용 서비스가 출금 요청을 수행한다.
5. 입금 완료 후 후속 매도 주문을 실행한다.

---

# 3. 거래소 범위

## 3.1 초기 모니터링 후보 20개

### 국내

1. Upbit
2. Bithumb
3. Coinone
4. Korbit

### 해외 핵심

5. Binance
6. OKX
7. Bybit
8. Bitget
9. Gate.io
10. Coinbase
11. Kraken
12. Crypto.com

### 해외 확장

13. MEXC
14. KuCoin
15. HTX
16. CoinEx
17. BitMart
18. BingX
19. WhiteBIT
20. Backpack

## 3.2 운영 원칙

- 거래소 목록은 설정 파일 또는 DB에서 활성화·비활성화할 수 있어야 한다.
- 거래소의 지역 제한, KYC, API 권한, 입출금 정책은 구현 시점의 공식 문서를 다시 확인한다.
- 가격 모니터링 가능 여부와 실제 거래·출금 가능 여부를 별도 상태로 관리한다.
- MVP에서는 공개 API만 사용하며 API 키가 필요한 기능은 비활성화한다.
- 2단계부터 검증된 거래소만 거래 기능을 활성화한다.

---

# 4. 핵심 용어 및 계산 기준

## 4.1 가격 정의

- `ask`: 현재 즉시 매수 가능한 최저 매도호가
- `bid`: 현재 즉시 매도 가능한 최고 매수호가
- 최저 매수 거래소: 모든 정상 거래소의 `ask` 중 최솟값
- 최고 매도 거래소: 모든 정상 거래소의 `bid` 중 최댓값
- 마지막 체결가(`last`)는 참고용이며 아비트라지 계산 기준으로 사용하지 않는다.

## 4.2 표면 스프레드

```text
표면 스프레드(%)
= ((최고 매도 bid - 최저 매수 ask) / 최저 매수 ask) × 100
```

## 4.3 예상 순수익

```text
예상 순수익
= 예상 매도금액
- 예상 매수금액
- 매수 거래 수수료
- 매도 거래 수수료
- 예상 슬리피지
- 출금 수수료
- 네트워크 비용
- 환산 비용
- 안전마진
```

```text
예상 순수익률(%)
= 예상 순수익 / 예상 매수금액 × 100
```

## 4.4 KRW 환산

국내 원화 거래소와 해외 USDT 거래소를 비교할 경우 다음 우선순위를 사용한다.

1. 국내 거래소의 실시간 USDT/KRW 호가
2. 사용자의 실제 USDT 평균 취득단가
3. 외부 USD/KRW 환율에 안전마진 적용

환산 가격과 환산 출처를 화면에 표시한다.

## 4.5 VWAP

거래금액 또는 수량만큼 실제 호가를 소진한다고 가정해 가중평균체결가를 계산한다.

```text
VWAP = Σ(가격 × 체결수량) / 총 체결수량
```

1호가만으로 거래 가능성을 판단하지 않는다.

---

# 5. 기능 요구사항

# 5.1 대시보드

## FR-DASH-001 거래소 가격 테이블

화면에는 다음 열을 표시한다.

- 거래소명
- 심볼
- 매수 가능가(ask)
- 매도 가능가(bid)
- 마지막 체결가
- bid/ask 스프레드
- 24시간 거래량
- 기준 통화
- KRW 환산가격
- 데이터 수신시각
- 데이터 지연시간
- API 상태
- 입금 상태
- 출금 상태
- 지원 네트워크
- 예상 거래 수수료

## FR-DASH-002 최저·최고 하이라이트

- 최저 `ask` 행은 별도 배경 또는 아이콘으로 강조한다.
- 최고 `bid` 행은 별도 배경 또는 아이콘으로 강조한다.
- 동일 거래소가 최저 매수·최고 매도로 동시에 선택되는 비정상 상황은 검증 오류로 처리한다.
- 오래된 데이터는 비교 대상에서 제외한다.

## FR-DASH-003 최적 조합 카드

화면 상단에 다음 정보를 표시한다.

- 선택 종목
- 최저 매수 거래소
- 최고 매도 거래소
- 매수 VWAP
- 매도 VWAP
- 표면 스프레드
- 거래 수수료
- 슬리피지
- 출금 수수료
- 예상 순수익
- 예상 순수익률
- 공통 전송 네트워크
- 입출금 가능 여부
- 데이터 최신성
- 기회 유효 여부

## FR-DASH-004 필터

- 종목 선택
- 거래금액 선택
- 국내/해외 거래소 필터
- 거래소 활성화 필터
- 입출금 가능 거래소만 보기
- 예상 순수익 임계치
- 데이터 지연시간 임계치
- 공통 네트워크가 있는 조합만 보기

## FR-DASH-005 정렬

- ask 오름차순
- bid 내림차순
- 예상 순수익률 내림차순
- 거래량 내림차순
- 지연시간 오름차순

## FR-DASH-006 상태 표시

- 정상: 최신 데이터 수신
- 지연: 설정된 지연시간 초과
- 오류: API 호출 실패
- 제한: Rate Limit 발생
- 점검: 거래소 점검 또는 입출금 중단
- 비활성: 운영자가 수동 비활성화

---

# 5.2 시세 수집

## FR-MKT-001 다중 거래소 수집

- 거래소별 WebSocket 지원 시 WebSocket을 우선 사용한다.
- WebSocket 미지원 또는 장애 발생 시 REST 폴링으로 대체한다.
- 거래소별 수집기는 독립 프로세스 또는 독립 비동기 태스크로 동작한다.
- 한 거래소 오류가 전체 수집을 중단시키면 안 된다.

## FR-MKT-002 공통 데이터 모델

모든 거래소 데이터를 다음 구조로 변환한다.

```json
{
  "exchange": "okx",
  "symbol": "BTC/USDT",
  "base": "BTC",
  "quote": "USDT",
  "bid": "104220.10",
  "bid_qty": "0.382",
  "ask": "104221.20",
  "ask_qty": "0.417",
  "last": "104220.80",
  "volume_24h": "12345.67",
  "source_timestamp": "2026-06-13T02:10:00.123Z",
  "received_timestamp": "2026-06-13T02:10:00.231Z",
  "latency_ms": 108,
  "status": "healthy"
}
```

## FR-MKT-003 데이터 최신성

- 기본 stale 기준: 3초
- 사용자가 설정 가능
- stale 데이터는 최저·최고 계산에서 제외
- 데이터 복구 시 자동으로 재포함

## FR-MKT-004 재연결

- 지수 백오프 재연결
- 최대 백오프 60초
- 재연결 횟수와 마지막 오류 기록
- 일정 횟수 이상 실패 시 텔레그램 경고

---

# 5.3 아비트라지 계산

## FR-ARB-001 모든 조합 계산

활성 거래소 N개에 대해 가능한 매수 거래소·매도 거래소 조합을 계산한다.

- 동일 거래소 조합 제외
- stale 거래소 제외
- 최소 거래량 미달 제외
- 공통 네트워크가 없는 경우 전송형 후보에서 제외
- 입출금 중단 상태 제외
- 실제 거래 최소 수량 미달 제외

## FR-ARB-002 거래금액 기준 계산

사용자가 지정한 기준 거래금액에 대해 각 거래소 호가 깊이를 사용해 VWAP를 계산한다.

예시 기준금액:

- 100 USDT
- 500 USDT
- 1,000 USDT
- 사용자 입력

## FR-ARB-003 비용 모델

거래소별로 아래 값을 관리한다.

- maker 수수료
- taker 수수료
- VIP 단계
- 출금 수수료
- 최소 출금량
- 네트워크별 수수료
- 예상 슬리피지
- 안전마진
- 환산 스프레드

값을 조회할 수 없는 경우 관리자 설정값을 사용하고 화면에 `estimated` 상태를 표시한다.

## FR-ARB-004 전략 유형

각 기회에 다음 전략 유형을 표시한다.

- `TRANSFER`: 싼 거래소 매수 → 전송 → 비싼 거래소 매도
- `INVENTORY`: 싼 거래소 매수 + 비싼 거래소 보유 자산 즉시 매도
- `HEDGED`: 현물 매수 + 선물 또는 반대 포지션 헤지
- MVP에서는 `TRANSFER`와 `INVENTORY` 예상값만 계산하고 주문은 하지 않는다.

## FR-ARB-005 기회 유효성

기회는 다음 조건을 모두 만족해야 유효하다.

- 예상 순수익률 ≥ 사용자 임계치
- 양 거래소 데이터가 최신
- 주문 수량 이상 호가 깊이 존재
- 양 거래소 거래 상태 정상
- 공통 네트워크 존재 또는 재고형 전략 가능
- 입출금 상태 정상
- 예상 순수익 > 0

---

# 5.4 알림

## FR-ALT-001 텔레그램 알림

아래 조건에서 알림을 보낸다.

- 예상 순수익률 임계치 돌파
- 동일 기회 지속시간이 설정값 이상
- 거래소 API 장애
- 입출금 상태 변경
- 데이터 지연 발생
- 주문 또는 출금 실패
- 일일 손실 한도 초과

## FR-ALT-002 중복 방지

- 동일 거래소 조합·심볼·전략은 쿨다운 시간 동안 중복 알림하지 않는다.
- 예상 순수익률이 설정된 폭 이상 증가하면 재알림한다.
- 기본 쿨다운: 5분

## FR-ALT-003 알림 내용

```text
[아비트라지 기회]
심볼: BTC/USDT
매수: Binance 104,230.10
매도: OKX 104,880.20
기준금액: 1,000 USDT
표면 스프레드: 0.624%
예상 순수익률: 0.312%
공통 네트워크: BTC
입출금 상태: 정상
데이터 지연: 142ms / 91ms
```

---

# 5.5 사용자 설정

## FR-SET-001 일반 설정

- 기본 심볼
- 기본 거래금액
- 순수익률 알림 기준
- 데이터 stale 기준
- 알림 쿨다운
- 안전마진
- 시간대
- 화면 갱신 주기

## FR-SET-002 거래소 설정

- 활성화 여부
- 표시명
- API 사용 방식
- WebSocket/REST 우선순위
- 수수료
- 거래 최소 수량
- 거래 최소 금액
- 지원 네트워크
- 입출금 상태 조회 방식

## FR-SET-003 보안 설정

- API 키 입력값은 화면에 다시 노출하지 않는다.
- 비밀정보는 서버 환경변수 또는 Secret Manager에 저장한다.
- 가격 조회용·거래용·출금용 키를 분리한다.
- 출금용 키는 기본 비활성 상태로 둔다.

---

# 5.6 주문 기능 — 2단계

## FR-ORD-001 주문 전 검증

- 잔고 확인
- 최소 주문금액 확인
- 최신 호가 확인
- 예상 슬리피지 확인
- 일일 거래 한도 확인
- 거래소 상태 확인
- 동일 전략 중복 실행 확인

## FR-ORD-002 주문 방식

- IOC 또는 가격 제한 지정가 우선
- 시장가 주문은 관리자가 명시적으로 허용한 거래소에서만 사용
- 양쪽 주문은 가능한 한 동시에 전송
- 체결 상태는 WebSocket 또는 주문 조회 API로 확인

## FR-ORD-003 부분체결

- 양 거래소 체결량 차이를 계산
- 허용 범위 이내면 잔여 주문 재시도
- 허용 범위 초과면 비상 헤지 또는 원상복구
- 수동 검토 상태로 전환 가능

## FR-ORD-004 주문 상태

```text
CREATED
VALIDATING
SUBMITTING
PARTIALLY_FILLED
FILLED
CANCELED
FAILED
HEDGE_REQUIRED
MANUAL_REVIEW
COMPLETED
```

---

# 5.7 출금·전송 기능 — 2~3단계

## FR-WD-001 승인형 출금

출금 전 다음 정보를 사용자가 확인해야 한다.

- 출금 거래소
- 입금 거래소
- 자산
- 네트워크
- 컨트랙트 주소
- 출금 주소
- 메모 또는 태그
- 출금 수량
- 출금 수수료
- 예상 도착수량
- 예상 순수익
- 주소 화이트리스트 여부

사용자의 명시적 승인 후에만 출금 API를 호출한다.

## FR-WD-002 화이트리스트

- 사전 등록된 주소만 사용
- 거래소·자산·네트워크·주소·메모를 하나의 키로 관리
- 임의 주소 입력 금지
- 주소 변경 시 관리자 재승인 필요

## FR-WD-003 한도

- 건당 출금 한도
- 일일 출금 한도
- 자산별 한도
- 거래소별 한도
- 시간대별 한도
- 최소 잔고 유지 기준

## FR-WD-004 전송 상태

```text
REQUESTED
EXCHANGE_REVIEW
PROCESSING
TXID_ISSUED
BLOCKCHAIN_CONFIRMING
DEPOSIT_DETECTED
DEPOSIT_CREDITED
COMPLETED
REJECTED
DELAYED
FAILED
MANUAL_REVIEW
```

## FR-WD-005 자동 중단

다음 상황에서 신규 출금을 중단한다.

- 네트워크 불일치
- 입금 또는 출금 중단
- 주소 화이트리스트 불일치
- 수수료 급증
- 예상 순수익 소멸
- 거래소 API 오류
- 출금 지연시간 임계치 초과
- 일일 한도 초과
- 비정상 로그인 또는 IP 변경 감지
- 긴급 정지 스위치 활성화

---

# 6. 비기능 요구사항

## NFR-001 성능

- 20개 거래소 × 5개 심볼 기준 실시간 처리
- 대시보드 갱신 지연: 평균 1초 이내
- WebSocket 메시지 처리: 초당 최소 500건
- 아비트라지 조합 계산: 500ms 이내
- API 응답: 95백분위 500ms 이내

## NFR-002 안정성

- 단일 거래소 장애가 전체 시스템에 영향을 주면 안 된다.
- 프로세스 재시작 후 마지막 설정 복구
- 수집기 자동 재연결
- Redis 장애 시 DB 또는 인메모리 폴백 검토
- 헬스체크 제공

## NFR-003 정확성

- 금액 계산은 `float`가 아닌 `Decimal` 사용
- 거래소별 precision과 lot size 준수
- 소스 타임스탬프와 수신 타임스탬프 분리 저장
- 시간은 UTC 저장, 화면에서 Asia/Seoul 변환

## NFR-004 보안

- API 키 최소 권한
- 읽기·거래·출금 키 분리
- 출금 키를 웹 프론트엔드에 전달하지 않음
- 출금 서비스는 별도 컨테이너·별도 네트워크
- 민감 로그 마스킹
- 고정 IP 허용
- 관리자 로그인과 2단계 인증
- 모든 주문·출금 감사 로그 저장

## NFR-005 관측성

- 구조화 로그
- Prometheus 메트릭
- Grafana 대시보드 선택
- 오류율, 재연결 횟수, 지연시간, stale 비율 수집
- 거래소별 Rate Limit 사용량 기록

---

# 7. 권장 기술 스택

## 7.1 백엔드

- Python 3.12
- FastAPI
- asyncio
- CCXT 또는 CCXT Pro
- 거래소 공식 WebSocket SDK 또는 직접 클라이언트
- Pydantic
- SQLAlchemy 2.x
- Alembic
- Redis
- PostgreSQL

## 7.2 프론트엔드

- Next.js
- TypeScript
- React Query
- WebSocket 또는 Server-Sent Events
- Tailwind CSS
- 표 컴포넌트: TanStack Table
- 차트: Lightweight Charts 또는 Recharts

## 7.3 배포

- Docker Compose
- Nginx 또는 Caddy
- Oracle Cloud ARM 서버
- GitHub Actions 또는 GitLab CI
- Telegram Bot

## 7.4 구현 주의사항

CCXT는 거래소 공통 인터페이스에 사용하되 아래 기능은 거래소별 어댑터로 분리한다.

- WebSocket 호가
- 입출금 상태
- 네트워크 목록
- 출금 수수료
- 실제 주문 옵션
- 출금 API
- 거래소별 인증 규격

---

# 8. 시스템 아키텍처

```text
┌──────────────────────────────┐
│ Exchange WebSocket / REST    │
└──────────────┬───────────────┘
               │
┌──────────────▼───────────────┐
│ Exchange Collectors          │
│ - Binance Adapter            │
│ - OKX Adapter                │
│ - Upbit Adapter              │
│ - ...                        │
└──────────────┬───────────────┘
               │ normalized market event
┌──────────────▼───────────────┐
│ Redis                        │
│ - latest ticker              │
│ - latest orderbook           │
│ - exchange health            │
└───────┬──────────────────────┘
        │
┌───────▼──────────────────────┐
│ Arbitrage Engine             │
│ - VWAP                       │
│ - fee/slippage               │
│ - network compatibility      │
│ - opportunity ranking        │
└───────┬──────────────────────┘
        │
┌───────▼──────────────────────┐
│ FastAPI                      │
│ - REST                       │
│ - WebSocket                  │
│ - settings                   │
│ - alerts                     │
└───────┬──────────────────────┘
        │
┌───────▼──────────────────────┐
│ Next.js Dashboard            │
└──────────────────────────────┘
```

2단계 이후:

```text
Arbitrage Engine
      │
      ├── Trade Executor
      │     └── 거래 전용 API 키
      │
      └── Withdrawal Request Queue
            └── Withdrawal Executor
                  └── 출금 전용 API 키
```

---

# 9. 프로젝트 디렉터리 구조

```text
arbiscope/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── api/
│   │   │   ├── health.py
│   │   │   ├── markets.py
│   │   │   ├── opportunities.py
│   │   │   ├── exchanges.py
│   │   │   ├── settings.py
│   │   │   └── websocket.py
│   │   ├── collectors/
│   │   │   ├── base.py
│   │   │   ├── manager.py
│   │   │   └── adapters/
│   │   │       ├── upbit.py
│   │   │       ├── bithumb.py
│   │   │       ├── binance.py
│   │   │       ├── okx.py
│   │   │       └── ...
│   │   ├── arbitrage/
│   │   │   ├── engine.py
│   │   │   ├── vwap.py
│   │   │   ├── fee_model.py
│   │   │   ├── fx.py
│   │   │   ├── network_matcher.py
│   │   │   └── ranking.py
│   │   ├── alerts/
│   │   │   ├── telegram.py
│   │   │   └── deduplicator.py
│   │   ├── trading/
│   │   │   ├── executor.py
│   │   │   ├── risk_manager.py
│   │   │   └── state_machine.py
│   │   ├── withdrawals/
│   │   │   ├── executor.py
│   │   │   ├── whitelist.py
│   │   │   └── state_machine.py
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── repositories/
│   │   └── services/
│   ├── tests/
│   ├── alembic/
│   ├── pyproject.toml
│   └── Dockerfile
├── frontend/
│   ├── app/
│   ├── components/
│   ├── lib/
│   ├── types/
│   ├── package.json
│   └── Dockerfile
├── deploy/
│   ├── docker-compose.yml
│   ├── nginx.conf
│   └── env.example
├── docs/
│   ├── PRD.md
│   ├── API.md
│   ├── SECURITY.md
│   └── OPERATIONS.md
└── README.md
```

---

# 10. 데이터베이스 설계

## 10.1 exchanges

```text
id
code
name
country
enabled
market_data_enabled
trading_enabled
withdrawal_enabled
api_type
status
created_at
updated_at
```

## 10.2 exchange_symbols

```text
id
exchange_id
symbol
exchange_symbol
base_asset
quote_asset
enabled
price_precision
amount_precision
min_amount
min_cost
maker_fee
taker_fee
created_at
updated_at
```

## 10.3 market_snapshots

```text
id
exchange_id
symbol_id
bid
bid_qty
ask
ask_qty
last
volume_24h
source_timestamp
received_timestamp
latency_ms
status
created_at
```

대량 데이터이므로 보존기간 또는 TimescaleDB 적용을 검토한다.

## 10.4 asset_networks

```text
id
exchange_id
asset
network_code
network_name
contract_address
deposit_enabled
withdraw_enabled
withdraw_fee
min_withdraw
confirmations
memo_required
updated_at
```

## 10.5 arbitrage_opportunities

```text
id
symbol
buy_exchange_id
sell_exchange_id
strategy_type
trade_amount
buy_vwap
sell_vwap
gross_spread_pct
buy_fee
sell_fee
withdraw_fee
slippage_cost
fx_cost
safety_margin
estimated_profit
estimated_profit_pct
common_network
valid
invalid_reason
detected_at
expired_at
```

## 10.6 alert_rules

```text
id
name
symbol
min_profit_pct
min_duration_seconds
cooldown_seconds
enabled
telegram_enabled
created_at
updated_at
```

## 10.7 withdrawal_whitelist

```text
id
source_exchange_id
destination_exchange_id
asset
network_code
address
memo
verified
enabled
created_at
updated_at
```

## 10.8 audit_logs

```text
id
actor
action
resource_type
resource_id
request_data_masked
result
ip_address
created_at
```

---

# 11. API 명세

## 11.1 상태 확인

### GET `/api/v1/health`

```json
{
  "status": "ok",
  "redis": "ok",
  "database": "ok",
  "active_collectors": 18,
  "failed_collectors": 2,
  "timestamp": "2026-06-13T02:10:00Z"
}
```

## 11.2 거래소 목록

### GET `/api/v1/exchanges`

쿼리:

- `enabled`
- `status`
- `market_data_enabled`

## 11.3 최신 가격

### GET `/api/v1/markets/latest`

쿼리:

- `symbol=BTC/USDT`
- `trade_amount=1000`
- `include_stale=false`

## 11.4 아비트라지 기회

### GET `/api/v1/opportunities`

쿼리:

- `symbol`
- `min_profit_pct`
- `strategy_type`
- `limit`
- `valid_only`

응답 예시:

```json
{
  "items": [
    {
      "symbol": "BTC/USDT",
      "buy_exchange": "binance",
      "sell_exchange": "okx",
      "trade_amount": "1000",
      "buy_vwap": "104230.10",
      "sell_vwap": "104880.20",
      "gross_spread_pct": "0.6237",
      "estimated_profit": "3.12",
      "estimated_profit_pct": "0.3120",
      "common_networks": ["BTC"],
      "valid": true,
      "detected_at": "2026-06-13T02:10:00Z"
    }
  ]
}
```

## 11.5 실시간 WebSocket

### WS `/ws/markets`

클라이언트 요청:

```json
{
  "action": "subscribe",
  "symbols": ["BTC/USDT", "ETH/USDT"]
}
```

서버 이벤트:

```json
{
  "type": "market_update",
  "data": {
    "exchange": "okx",
    "symbol": "BTC/USDT",
    "bid": "104220.10",
    "ask": "104221.20",
    "latency_ms": 108,
    "status": "healthy"
  }
}
```

### WS `/ws/opportunities`

```json
{
  "type": "opportunity_update",
  "data": {
    "symbol": "BTC/USDT",
    "buy_exchange": "binance",
    "sell_exchange": "okx",
    "estimated_profit_pct": "0.3120",
    "valid": true
  }
}
```

## 11.6 설정

### GET `/api/v1/settings`
### PATCH `/api/v1/settings`

민감정보는 응답에서 제외한다.

## 11.7 출금 요청 — 2단계

### POST `/api/v1/withdrawals/prepare`

출금 가능 여부와 예상 비용만 계산한다.

### POST `/api/v1/withdrawals/{id}/approve`

사용자 승인 토큰과 2차 인증을 요구한다.

### POST `/api/v1/withdrawals/{id}/execute`

웹 서버가 직접 호출하지 않고 내부 큐를 통해 출금 서비스에 전달한다.

---

# 12. 화면 명세

## 12.1 메인 대시보드

### 상단

- 프로젝트명
- 연결 상태
- 선택 심볼
- 기준 거래금액
- 데이터 마지막 갱신시각
- 긴급 정지 상태

### 핵심 카드

1. 최저 매수
2. 최고 매도
3. 표면 스프레드
4. 예상 순수익
5. 최적 공통 네트워크
6. 활성 거래소 수

### 거래소 테이블

- 실시간 정렬
- 최저 매수 행 강조
- 최고 매도 행 강조
- stale·오류 상태 색상 구분
- 거래소 클릭 시 상세 패널 표시

### 상세 패널

- 호가 깊이
- 24시간 가격·거래량
- 수수료 설정
- 지원 네트워크
- 입출금 상태
- API 지연시간
- 최근 오류

## 12.2 기회 목록 화면

- 현재 기회
- 종료된 기회
- 지속시간
- 최대 예상 순수익률
- 현재 예상 순수익률
- 거래소 조합
- 전략 유형
- 네트워크
- 무효 사유

## 12.3 설정 화면

- 거래소 활성화
- 종목 관리
- 수수료 관리
- 네트워크 관리
- 알림 설정
- 보안 설정
- 출금 화이트리스트

## 12.4 운영 화면

- 수집기 상태
- API 오류
- 재연결 횟수
- Rate Limit
- 최근 감사 로그
- 긴급 정지 버튼

---

# 13. 보안 설계

## 13.1 API 키 분리

### Market Reader

- 공개 시세 또는 읽기 권한
- 주문 권한 없음
- 출금 권한 없음

### Trade Executor

- 잔고 조회
- 주문 권한
- 출금 권한 없음

### Withdrawal Executor

- 출금 권한
- 별도 컨테이너
- 별도 키
- 고정 IP
- 사전 등록 주소만 허용
- 기본 비활성

## 13.2 긴급 정지

다음 범위로 제공한다.

- 전체 시스템
- 특정 거래소
- 주문 기능
- 출금 기능
- 특정 자산
- 특정 전략

긴급 정지 상태는 Redis뿐 아니라 DB에 저장해 재시작 후에도 유지한다.

## 13.3 감사 로그

다음 이벤트를 모두 기록한다.

- 로그인
- 설정 변경
- API 키 변경
- 거래소 활성화 변경
- 주문 요청
- 주문 취소
- 출금 준비
- 출금 승인
- 출금 실행
- 긴급 정지
- 화이트리스트 변경

---

# 14. 테스트 계획

## 14.1 단위 테스트

- 심볼 정규화
- Decimal 계산
- VWAP
- 수수료 계산
- 환율 변환
- 공통 네트워크 판별
- stale 데이터 제외
- 기회 랭킹
- 알림 중복 방지

## 14.2 통합 테스트

- 거래소 Mock WebSocket
- REST 폴백
- Redis 저장·조회
- FastAPI WebSocket
- PostgreSQL 저장
- 텔레그램 알림
- 수집기 재연결

## 14.3 장애 테스트

- 거래소 연결 끊김
- 비정상 JSON
- Rate Limit
- Redis 장애
- DB 장애
- 시간 역전
- 데이터 중복
- 급격한 가격 변화
- 입출금 상태 변경

## 14.4 실거래 전 테스트

1. 7일 이상 읽기 전용 운영
2. 가격 정확도 표본 검증
3. 거래소 화면과 호가 비교
4. 예상 수수료와 실제 수수료 비교
5. 입출금 네트워크 수동 검증
6. 최소 금액 테스트 주문
7. 승인형 소액 출금
8. 비상 정지 동작 확인

---

# 15. 수용 기준

## AC-001

활성 거래소 20개 중 연결 가능한 거래소의 BTC 가격이 한 화면에 표시된다.

## AC-002

정상·최신 데이터만 사용해 최저 ask와 최고 bid가 정확히 강조된다.

## AC-003

사용자가 1,000 USDT를 선택하면 해당 금액 기준 VWAP와 예상 순수익이 계산된다.

## AC-004

거래 수수료, 슬리피지, 출금 수수료 중 하나라도 누락된 경우 결과에 `estimated` 경고가 표시된다.

## AC-005

3초 이상 오래된 데이터는 최적 조합 계산에서 제외된다.

## AC-006

특정 거래소 연결이 실패해도 다른 거래소 데이터는 계속 갱신된다.

## AC-007

예상 순수익률이 알림 기준을 초과하면 텔레그램 알림이 한 번 전송되고 쿨다운 동안 중복되지 않는다.

## AC-008

MVP 코드에는 실제 주문 또는 출금 API 호출이 포함되지 않거나 기본적으로 완전히 비활성화되어야 한다.

## AC-009

모든 금액 계산은 Decimal 기반으로 수행된다.

## AC-010

Docker Compose 한 번으로 백엔드, 프론트엔드, Redis, PostgreSQL이 실행된다.

---

# 16. 단계별 개발 계획

## Phase 0: 프로젝트 골격

- 모노레포 생성
- FastAPI
- Next.js
- PostgreSQL
- Redis
- Docker Compose
- 환경변수 샘플
- 헬스체크

## Phase 1: 4개 거래소 MVP

대상:

- Upbit
- Binance
- OKX
- Bybit

기능:

- BTC/USDT 또는 BTC/KRW 수집
- 공통 모델
- 최신 가격 API
- 실시간 대시보드
- 최저·최고 강조
- stale 처리

## Phase 2: 아비트라지 계산

- VWAP
- 수수료
- KRW/USDT 환산
- 예상 순수익
- 기회 랭킹
- 텔레그램 알림

## Phase 3: 20개 거래소 확장

- 어댑터 추가
- 거래소별 오류 격리
- Rate Limit 관리
- 상태 화면

## Phase 4: 운영 안정화

- 로그
- 메트릭
- 장애 알림
- 데이터 보존
- 자동 재연결
- 백업

## Phase 5: 거래 기능

- Sandbox 또는 Demo 계정
- 주문 전 검증
- 제한가 IOC
- 부분체결
- 리스크 관리
- 긴급 정지

## Phase 6: 승인형 출금

- 화이트리스트
- 출금 준비
- 사용자 승인
- 출금 상태 추적
- 입금 확인
- 감사 로그

---

# 17. 환경변수 예시

```env
APP_ENV=development
APP_TIMEZONE=Asia/Seoul
DATABASE_URL=postgresql+asyncpg://arbiscope:password@postgres:5432/arbiscope
REDIS_URL=redis://redis:6379/0

DEFAULT_SYMBOLS=BTC/USDT,ETH/USDT
DEFAULT_TRADE_AMOUNT=1000
MARKET_STALE_MS=3000
ARBITRAGE_INTERVAL_MS=500
MIN_PROFIT_PCT=0.70
SAFETY_MARGIN_PCT=0.10

TELEGRAM_ENABLED=false
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=

TRADING_ENABLED=false
WITHDRAWAL_ENABLED=false
EMERGENCY_STOP=true
```

---

# 18. Codex 개발 지시문

아래 내용을 Codex 작업 지시로 사용한다.

## 18.1 전체 프로젝트 생성 프롬프트

```text
다음 요구사항에 따라 글로벌 가상자산 거래소 가격 비교 대시보드 프로젝트를 생성해 주세요.

프로젝트명: ArbiScope

목표:
- 20개 거래소의 BTC/USDT 가격과 호가를 수집한다.
- 한 화면에서 ask, bid, 거래량, 지연시간, 상태를 비교한다.
- 최저 ask 거래소와 최고 bid 거래소를 하이라이트한다.
- 사용자 지정 거래금액 기준 VWAP를 계산한다.
- 거래 수수료, 슬리피지, 출금 수수료, 환산 비용을 반영한 예상 순수익을 계산한다.
- 예상 순수익률 기준 텔레그램 알림을 지원한다.
- MVP에서는 실제 주문과 출금을 절대 실행하지 않는다.

기술 스택:
- Backend: Python 3.12, FastAPI, asyncio, Pydantic, SQLAlchemy 2, Alembic
- Market integration: CCXT와 거래소별 adapter
- Cache: Redis
- Database: PostgreSQL
- Frontend: Next.js, TypeScript, Tailwind CSS, TanStack Table
- Deployment: Docker Compose

구현 원칙:
1. 모든 금액 계산은 Decimal을 사용한다.
2. 거래소별 구현은 BaseExchangeAdapter 인터페이스를 상속한다.
3. 한 거래소 장애가 전체 수집을 중단시키면 안 된다.
4. WebSocket을 우선 사용하고 실패 시 REST 폴백을 제공한다.
5. 데이터가 3초 이상 오래되면 stale로 표시하고 최저·최고 계산에서 제외한다.
6. API 키는 코드나 프론트엔드에 노출하지 않는다.
7. TRADING_ENABLED와 WITHDRAWAL_ENABLED 기본값은 false다.
8. 출금 API 호출 코드는 MVP에서 구현하지 않는다.
9. 단위 테스트와 통합 테스트를 포함한다.
10. docker compose up -d로 전체 시스템이 실행되어야 한다.

우선 Phase 0과 Phase 1만 구현한다.
Phase 1 대상 거래소는 Upbit, Binance, OKX, Bybit다.

완료 조건:
- /api/v1/health
- /api/v1/exchanges
- /api/v1/markets/latest?symbol=BTC/USDT
- /ws/markets
- 실시간 대시보드
- 최저 ask와 최고 bid 강조
- stale 및 오류 상태 표시
- README 실행 방법
- env.example
- pytest 테스트
```

## 18.2 Phase 2 프롬프트

```text
기존 ArbiScope 프로젝트에 아비트라지 계산 엔진을 추가해 주세요.

요구사항:
- 사용자가 지정한 거래금액을 기준으로 order book VWAP 계산
- 모든 거래소 매수·매도 조합 계산
- 동일 거래소 조합 제외
- stale 데이터 제외
- 거래 수수료, 슬리피지, 출금 수수료, 안전마진 반영
- 국내 KRW 거래소는 실시간 USDT/KRW 가격으로 환산
- gross_spread_pct와 estimated_profit_pct를 분리
- 공통 입출금 네트워크가 없는 조합은 transfer 전략에서 제외
- 계산 결과를 Redis에 최신값으로 저장하고 PostgreSQL에 이력 저장
- GET /api/v1/opportunities 구현
- WS /ws/opportunities 구현
- 예상 순수익 1위 조합을 대시보드 상단 카드로 표시
- 모든 계산은 Decimal 사용
- 계산식에 대한 단위 테스트 작성
- 실제 주문·출금 기능은 추가하지 않음
```

## 18.3 Phase 3 프롬프트

```text
ArbiScope 거래소 어댑터를 총 20개 후보로 확장해 주세요.

추가 대상:
Bithumb, Coinone, Korbit, Bitget, Gate.io, Coinbase, Kraken, Crypto.com,
MEXC, KuCoin, HTX, CoinEx, BitMart, BingX, WhiteBIT, Backpack

조건:
- 거래소별 지원 여부를 런타임 capability로 관리
- fetch_ticker, fetch_order_book, fetch_currencies, websocket 지원 여부 구분
- 미지원 기능은 명확한 상태값으로 반환
- 거래소별 Rate Limit 적용
- 재연결 지수 백오프
- 5회 연속 실패 시 degraded 상태
- 장애가 다른 거래소 수집기에 전파되지 않도록 격리
- 관리자 화면에서 거래소별 활성화 가능
- 각 어댑터에 Mock 기반 테스트 작성
```

## 18.4 승인형 출금 프롬프트

```text
ArbiScope에 승인형 출금 워크플로를 설계하고 구현해 주세요.

중요:
- 기본적으로 WITHDRAWAL_ENABLED=false
- 실제 출금 실행은 별도 withdrawal-executor 서비스에서만 가능
- 웹 API 서버는 출금 키에 접근할 수 없음
- 사전 등록된 화이트리스트 주소만 허용
- 출금 거래소, 입금 거래소, 자산, 네트워크, 주소, 메모가 모두 일치해야 함
- 사용자의 2차 승인 없이는 실행 금지
- 건당·일일 출금 한도 적용
- 출금 전 최신 입출금 상태, 수수료, 최소 출금량을 재검증
- 모든 요청과 결과를 감사 로그에 저장
- 긴급 정지 활성화 시 출금 금지
- 실제 거래소 호출은 mock executor를 기본값으로 제공
- production executor는 인터페이스만 만들고 기본 비활성 상태 유지

상태 머신:
REQUESTED → VALIDATING → WAITING_APPROVAL → APPROVED → PROCESSING →
TXID_ISSUED → DEPOSIT_DETECTED → COMPLETED

오류 상태:
REJECTED, FAILED, DELAYED, MANUAL_REVIEW
```

---

# 19. 구현 우선순위 결론

가장 먼저 구현할 범위는 아래로 제한한다.

1. Upbit, Binance, OKX, Bybit 4개 거래소
2. BTC 가격과 호가
3. 실시간 대시보드
4. 최저 ask·최고 bid 하이라이트
5. 기준금액 VWAP
6. 수수료 반영 예상 순수익
7. 텔레그램 알림
8. Docker Compose 배포
9. 실제 주문·출금 비활성

20개 거래소 연결은 4개 거래소의 데이터 정확도와 장애 복구가 검증된 후 확장한다. 자동 출금은 마지막 단계에 추가하고, 초기 운영은 반드시 승인형·소액·화이트리스트 방식으로 제한한다.
