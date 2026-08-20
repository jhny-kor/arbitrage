"use client"

import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useMemo, useRef, useState } from "react"

import {
  fetchAlertRules,
  fetchAuditLogs,
  fetchExchanges,
  fetchExecutions,
  fetchFunding,
  fetchFundingSettings,
  fetchInventory,
  fetchInventoryStrategy,
  fetchLatestMarket,
  fetchMetrics,
  fetchOpportunities,
  fetchSettings,
  fetchWithdrawalWhitelist,
  marketsWebSocketUrl,
  parseMarketEvent,
} from "@/lib/api"
import { useT } from "@/lib/i18n"
import type { MarketEvent } from "@/lib/schemas"

import { ActivityFeed } from "./ActivityFeed"
import { BestPriceCards } from "./BestPriceCards"
import { HeaderControls } from "./HeaderControls"
import { MarketTable } from "./MarketTable"
import { OperationsPanel } from "./OperationsPanel"
import { OpportunityPanel } from "./OpportunityPanel"
import { PremiumTrend } from "./PremiumTrend"
import { StrategyPanel } from "./StrategyPanel"

export function Dashboard() {
  const queryClient = useQueryClient()
  const [symbol, setSymbol] = useState("BTC/USDT")
  const [tradeAmount, setTradeAmount] = useState("1000")
  const [includeStale, setIncludeStale] = useState(false)
  const [tab, setTab] = useState<"market" | "strategy" | "operations">("market")
  const [connection, setConnection] = useState("connecting")
  const [liveEvent, setLiveEvent] = useState<MarketEvent | undefined>(undefined)
  const lastSequence = useRef<number | undefined>(undefined)
  const marketQuery = useMemo(
    () => ({ symbol, tradeAmount, includeStale }),
    [symbol, tradeAmount, includeStale],
  )
  const latestMarket = useQuery({
    queryKey: ["markets", marketQuery],
    queryFn: () => fetchLatestMarket(marketQuery),
  })
  const opportunities = useQuery({
    queryKey: ["opportunities", symbol, tradeAmount],
    queryFn: () => fetchOpportunities(marketQuery),
  })
  const exchanges = useQuery({
    queryKey: ["exchanges"],
    queryFn: fetchExchanges,
  })
  const settings = useQuery({
    queryKey: ["settings"],
    queryFn: fetchSettings,
  })
  const alertRules = useQuery({
    queryKey: ["alert-rules"],
    queryFn: fetchAlertRules,
  })
  const funding = useQuery({
    queryKey: ["funding", symbol],
    queryFn: () => fetchFunding(symbol),
  })
  const fundingSettings = useQuery({
    queryKey: ["funding-settings", symbol],
    queryFn: () => fetchFundingSettings(symbol),
  })
  const inventory = useQuery({
    queryKey: ["inventory"],
    queryFn: fetchInventory,
  })
  const inventoryStrategy = useQuery({
    queryKey: ["inventory-strategy"],
    queryFn: fetchInventoryStrategy,
  })
  const executions = useQuery({
    queryKey: ["executions"],
    queryFn: fetchExecutions,
  })
  const whitelist = useQuery({
    queryKey: ["withdrawal-whitelist"],
    queryFn: fetchWithdrawalWhitelist,
  })
  const auditLogs = useQuery({
    queryKey: ["audit-logs"],
    queryFn: fetchAuditLogs,
  })
  const metrics = useQuery({
    queryKey: ["metrics"],
    queryFn: fetchMetrics,
  })

  useEffect(() => {
    let reconnectTimer: ReturnType<typeof setTimeout> | undefined
    let socket: WebSocket | undefined
    let closed = false
    const connect = () => {
      socket = new WebSocket(marketsWebSocketUrl())
      socket.onopen = () => {
        setConnection("websocket live")
        socket?.send(
          JSON.stringify({
            action: "subscribe",
            symbols: [symbol],
            exchanges: ["upbit", "binance", "okx", "bybit"],
          }),
        )
      }
      socket.onmessage = (event: MessageEvent) => {
        if (typeof event.data !== "string") {
          return
        }
        try {
          const marketEvent = parseMarketEvent(event.data)
          const previous = lastSequence.current
          // A lower sequence means the API restarted and its counter reset — that is not a gap,
          // and treating it as one re-fetches every panel on every message.
          const restarted = previous !== undefined && marketEvent.sequence < previous
          const sequenceGap =
            previous !== undefined && !restarted && marketEvent.sequence !== previous + 1
          lastSequence.current = marketEvent.sequence
          setLiveEvent(marketEvent)
          // Only the market-derived views depend on this stream; a gap re-syncs those, not the
          // settings/audit/strategy panels that have their own refresh cadence.
          void queryClient.invalidateQueries({ queryKey: ["markets"] })
          void queryClient.invalidateQueries({ queryKey: ["opportunities"] })
          if (sequenceGap) {
            void queryClient.invalidateQueries({ queryKey: ["exchanges"] })
          }
        } catch (error) {
          setConnection(error instanceof Error ? error.message : "websocket parse error")
        }
      }
      socket.onerror = () => setConnection("websocket degraded")
      socket.onclose = (event) => {
        if (!closed) {
          if (event.code === 1008) {
            setConnection("websocket unavailable for current subscription")
            return
          }
          setConnection("websocket reconnecting")
          reconnectTimer = setTimeout(connect, 1000)
        }
      }
    }
    connect()
    return () => {
      closed = true
      if (reconnectTimer !== undefined) {
        clearTimeout(reconnectTimer)
      }
      socket?.close()
    }
  }, [queryClient, symbol])

  const t = useT()

  const refreshAll = () => {
    void queryClient.invalidateQueries()
  }

  return (
    <main className="shell">
      <div className="app-frame">
        <HeaderControls
          symbol={symbol}
          tradeAmount={tradeAmount}
          includeStale={includeStale}
          onSymbolChange={setSymbol}
          onTradeAmountChange={setTradeAmount}
          onIncludeStaleChange={setIncludeStale}
          onRefresh={refreshAll}
        />
        <BestPriceCards snapshot={latestMarket.data} isLoading={latestMarket.isLoading} />
        {latestMarket.error ? <p className="error-text">{latestMarket.error.message}</p> : null}
        <div className="tabbar" role="tablist">
          {(["market", "strategy", "operations"] as const).map((id) => (
            <button
              aria-selected={tab === id}
              className={tab === id ? "tab active" : "tab"}
              key={id}
              onClick={() => setTab(id)}
              role="tab"
              type="button"
            >
              {t("tab", id)}
            </button>
          ))}
        </div>
        {tab === "market" ? (
          <div className="layout-grid">
            <div className="main-stack">
              <MarketTable
                quotes={latestMarket.data?.items ?? []}
                lastUpdated={liveEvent?.timestamp}
              />
            </div>
            <aside className="side-stack">
              <OpportunityPanel
                opportunities={opportunities.data ?? []}
                isLoading={opportunities.isLoading}
              />
              <PremiumTrend symbol={symbol} />
            </aside>
          </div>
        ) : null}
        {tab === "strategy" ? (
          <div className="panel-grid">
            <StrategyPanel
              symbol={symbol}
              fundingRates={funding.data ?? []}
              fundingSettings={fundingSettings.data}
              inventory={inventory.data}
              inventorySettings={inventoryStrategy.data}
              executions={executions.data ?? []}
            />
          </div>
        ) : null}
        {tab === "operations" ? (
          <div className="panel-grid">
            <ActivityFeed
              symbol={symbol}
              connection={connection}
              liveEvent={liveEvent}
              exchanges={exchanges.data ?? []}
              settings={settings.data}
              alertRules={alertRules.data ?? []}
            />
            <OperationsPanel
              whitelist={whitelist.data ?? []}
              auditLogs={auditLogs.data ?? []}
              metrics={metrics.data}
            />
          </div>
        ) : null}
      </div>
    </main>
  )
}
