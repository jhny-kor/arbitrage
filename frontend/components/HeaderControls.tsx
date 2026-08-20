import { Languages, RefreshCw, ShieldAlert } from "lucide-react"

import { useLanguage, useT } from "@/lib/i18n"

type HeaderControlsProps = {
  readonly symbol: string
  readonly tradeAmount: string
  readonly includeStale: boolean
  readonly onSymbolChange: (value: string) => void
  readonly onTradeAmountChange: (value: string) => void
  readonly onIncludeStaleChange: (value: boolean) => void
  readonly onRefresh: () => void
}

export function HeaderControls({
  symbol,
  tradeAmount,
  includeStale,
  onSymbolChange,
  onTradeAmountChange,
  onIncludeStaleChange,
  onRefresh,
}: HeaderControlsProps) {
  const t = useT()
  const { language, setLanguage } = useLanguage()

  return (
    <header className="topbar">
      <div className="brand">
        <div className="brand-mark">
          <ShieldAlert size={19} strokeWidth={2.3} />
        </div>
        <div>
          <h1 className="brand-title">ArbiScope</h1>
          <p className="brand-subtitle">{t("header", "subtitle")}</p>
        </div>
      </div>
      <div className="controls">
        <label className="field">
          <span className="field-label">{t("header", "symbol")}</span>
          <select
            className="control"
            value={symbol}
            onChange={(event) => onSymbolChange(event.target.value)}
          >
            <option value="BTC/USDT">BTC/USDT</option>
            <option value="BTC/KRW">BTC/KRW</option>
          </select>
        </label>
        <label className="field">
          <span className="field-label">{t("header", "tradeAmount")}</span>
          <input
            className="control"
            inputMode="decimal"
            value={tradeAmount}
            onChange={(event) => onTradeAmountChange(event.target.value)}
          />
        </label>
        <label className="toggle">
          <input
            type="checkbox"
            checked={includeStale}
            onChange={(event) => onIncludeStaleChange(event.target.checked)}
          />
          {t("header", "stale")}
        </label>
        <div className="lang-switch">
          <Languages size={14} strokeWidth={2.2} aria-hidden="true" />
          <button
            aria-pressed={language === "ko"}
            className={language === "ko" ? "lang-option active" : "lang-option"}
            onClick={() => setLanguage("ko")}
            type="button"
          >
            한국어
          </button>
          <button
            aria-pressed={language === "en"}
            className={language === "en" ? "lang-option active" : "lang-option"}
            onClick={() => setLanguage("en")}
            type="button"
          >
            EN
          </button>
        </div>
        <button
          className="icon-button"
          type="button"
          onClick={onRefresh}
          aria-label={t("header", "refresh")}
        >
          <RefreshCw size={16} strokeWidth={2.3} />
        </button>
      </div>
    </header>
  )
}
