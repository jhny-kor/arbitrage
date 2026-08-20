# ArbiScope 설계 문서 v2

## 구성

```text
PROJECT_PRD.md
TECH_SPEC.md
API_SPEC.md
CODEX_IMPLEMENTATION_PROMPT.md
features/
├── FEATURE_MARKET_DASHBOARD.md
├── FEATURE_ARBITRAGE_ENGINE.md
├── FEATURE_TELEGRAM_ALERT.md
├── FEATURE_INVENTORY_STRATEGY.md   # 재고형 실행 (전송형보다 먼저)
├── FEATURE_FUNDING_BASIS.md        # 현물-선물 펀딩/베이시스 (P2, 델타 중립)
└── FEATURE_APPROVED_WITHDRAWAL.md
references/
├── EXCHANGE_TRANSFER_GUIDE.md      # 거래소별 전송 방법 조사 자료 (20개)
├── INVENTORY_REBALANCING_MODEL.md  # 재고형 자본배분·리밸런싱 수치 모델 (다자 매칭 포함)
├── ADAPTER_CONTRACT_TESTS.md       # 거래소 어댑터 계약 테스트 fixture 명세
├── OBSERVABILITY_SPEC.md           # 로그·메트릭·Grafana·알림 규칙 명세
├── DATABASE_SCHEMA.md              # 컬럼 수준 스키마 + 무료 DB 후보 비교
├── AUTH_AND_ACCESS.md              # 인증·접근 모델 (개인용: VPN/터널, AUTH_MODE 단계 승급)
├── ARBITRAGE_STRATEGIES.md         # 전략 카탈로그 (전송/재고/김치프리미엄/삼각/펀딩)
└── FEE_SCHEDULE.md                 # 거래소 수수료 비교 + fee_profiles 구체화
```

## 권장 구현 순서
1. 프로젝트 골격
2. 4개 거래소 읽기 전용 수집
3. 실시간 대시보드
4. VWAP·예상 순수익
5. 텔레그램 알림
6. 20개 거래소 확장
7. 데모 주문 (재고형 PAPER 모드)
8. 재고형 소액 실거래 (전송 불필요)
9. 승인형 출금 = 재고형 리밸런싱부터 적용
10. 전송형 아비트라지 (재고형 위에 옵션으로 개방)

## 핵심 원칙
- MVP 읽기 전용
- last가 아닌 ask·bid 사용
- 거래금액 기준 VWAP
- Decimal 계산
- stale 데이터 제외
- 시세·주문·출금 권한 분리
- 재고형 우선, 전송형은 그 위에 옵션으로
- 자동 출금은 마지막 단계
