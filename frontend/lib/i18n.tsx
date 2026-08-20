"use client"

import type { ReactNode } from "react"
import { createContext, useCallback, useContext, useEffect, useState } from "react"

// ponytail: a two-locale dictionary needs a Context and a lookup, not an i18n framework.

export type Language = "ko" | "en"

const STORAGE_KEY = "arbiscope.language"

const dictionary = {
  header: {
    subtitle: { ko: "읽기 전용 시세 모니터", en: "read-only market monitor" },
    symbol: { ko: "심볼", en: "Symbol" },
    tradeAmount: { ko: "거래 금액", en: "Trade amount" },
    stale: { ko: "지연 포함", en: "Stale" },
    refresh: { ko: "새로고침", en: "Refresh market data" },
    language: { ko: "언어", en: "Language" },
  },
  tab: {
    market: { ko: "시장", en: "Market" },
    strategy: { ko: "전략", en: "Strategy" },
    operations: { ko: "운영", en: "Operations" },
  },
  card: {
    lowestAsk: { ko: "최저 매도호가", en: "Lowest ask" },
    highestBid: { ko: "최고 매수호가", en: "Highest bid" },
    fxRate: { ko: "USDT/KRW 환율", en: "USDT/KRW" },
    spread: { ko: "총 스프레드", en: "Gross spread" },
    noAsk: { ko: "유효한 매도호가 없음", en: "no fresh ask" },
    noBid: { ko: "유효한 매수호가 없음", en: "no fresh bid" },
    noFx: { ko: "환율 미적용", en: "not applied" },
    noSpread: { ko: "양쪽 호가 필요", en: "needs both sides" },
  },
  market: {
    title: { ko: "거래소 시세", en: "Exchange market table" },
    filters: { ko: "필터", en: "Market filters" },
    exchange: { ko: "거래소", en: "Exchange" },
    region: { ko: "지역", en: "Region" },
    status: { ko: "상태", en: "Status" },
    all: { ko: "전체", en: "All" },
    global: { ko: "해외", en: "Global" },
    minPrice: { ko: "최소 가격", en: "Min price" },
    minVolume: { ko: "최소 24h 거래량", en: "Min 24h volume" },
    maxLatency: { ko: "최대 지연(ms)", en: "Max latency (ms)" },
    bid: { ko: "매수호가 (USDT)", en: "Bid (USDT)" },
    ask: { ko: "매도호가 (USDT)", en: "Ask (USDT)" },
    last: { ko: "체결가 (USDT)", en: "Last (USDT)" },
    volume: { ko: "24h 거래량", en: "24h volume" },
    latency: { ko: "지연", en: "Latency" },
    updated: { ko: "갱신", en: "Updated" },
    rows: { ko: "행", en: "rows" },
  },
  opportunity: {
    title: { ko: "차익 기회", en: "Opportunities" },
    empty: { ko: "조건을 만족하는 기회가 없습니다", en: "No opportunities match the filters" },
    loading: { ko: "불러오는 중…", en: "Loading…" },
    buyVwap: { ko: "매수 VWAP", en: "Buy VWAP" },
    sellVwap: { ko: "매도 VWAP", en: "Sell VWAP" },
    fee: { ko: "수수료", en: "Fee" },
    buffer: { ko: "버퍼", en: "Buffer" },
    details: { ko: "상세", en: "details" },
    inventory: { ko: "재고형", en: "Inventory" },
    transfer: { ko: "전송형", en: "Transfer" },
    noTransfer: { ko: "전송 없음", en: "no transfer" },
  },
  trend: {
    title: { ko: "김치 프리미엄 추이", en: "Premium trend" },
    recorded: { ko: "분", en: " min" },
    empty: { ko: "데이터 없음", en: "no data" },
    hint: {
      ko: "수집된 시세로 분 단위 프리미엄을 재구성합니다. 데이터베이스가 연결되어야 표시됩니다.",
      en: "Rebuilt per minute from collected quotes; needs the database to be connected.",
    },
    latest: { ko: "최근", en: "Latest" },
    best: { ko: "최고", en: "Best" },
    route: { ko: "경로", en: "Route" },
    inventoryLine: { ko: "재고형 손익분기", en: "Inventory break-even" },
    transferLine: { ko: "전송형 손익분기", en: "Transfer break-even" },
    aboveInventory: { ko: "재고형 성립", en: "Inventory viable" },
    minutes: { ko: "분", en: " min" },
    partial: { ko: "관측 결손", en: "Partial coverage" },
    longestGap: { ko: "최대 공백", en: "longest gap" },
  },
  panel: {
    collector: { ko: "수집 상태", en: "Collector state" },
    alert: { ko: "알림 설정", en: "Alert guard" },
    funding: { ko: "펀딩 베이시스", en: "Funding basis" },
    inventorySettings: { ko: "재고 전략 설정", en: "Inventory settings" },
    inventoryPaper: { ko: "재고 (PAPER)", en: "Inventory paper" },
    execution: { ko: "실행 이력", en: "Execution history" },
    withdrawal: { ko: "출금 검토", en: "Withdrawal review" },
    observability: { ko: "관측성", en: "Observability" },
  },
} as const

type Dictionary = typeof dictionary
type Section = keyof Dictionary
type KeyOf<S extends Section> = keyof Dictionary[S]

type LanguageContextValue = {
  readonly language: Language
  readonly setLanguage: (value: Language) => void
}

const LanguageContext = createContext<LanguageContextValue>({
  language: "ko",
  setLanguage: () => undefined,
})

export function LanguageProvider({ children }: { readonly children: ReactNode }) {
  const [language, setLanguageState] = useState<Language>("ko")

  // Read after mount so the server and first client render agree.
  useEffect(() => {
    const stored = window.localStorage.getItem(STORAGE_KEY)
    if (stored === "ko" || stored === "en") {
      setLanguageState(stored)
    }
  }, [])

  const setLanguage = useCallback((value: Language) => {
    setLanguageState(value)
    window.localStorage.setItem(STORAGE_KEY, value)
    document.documentElement.lang = value
  }, [])

  return (
    <LanguageContext.Provider value={{ language, setLanguage }}>
      {children}
    </LanguageContext.Provider>
  )
}

export function useLanguage(): LanguageContextValue {
  return useContext(LanguageContext)
}

/** Returns a lookup bound to the active language: `t("market", "title")`. */
export function useT() {
  const { language } = useLanguage()
  return useCallback(
    <S extends Section>(section: S, key: KeyOf<S>): string => {
      const entry = dictionary[section][key] as Record<Language, string>
      return entry[language]
    },
    [language],
  )
}
