import type { SortingState } from "@tanstack/react-table"
import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
} from "@tanstack/react-table"
import { ArrowDown, ArrowUp, ChevronsUpDown } from "lucide-react"
import { useMemo, useState } from "react"

import { compactDecimal } from "@/lib/format"
import { useT } from "@/lib/i18n"
import type { MarketQuote } from "@/lib/schemas"

import { StatusBadge } from "./StatusBadge"

const columnHelper = createColumnHelper<MarketQuote>()

type MarketTableProps = {
  readonly quotes: readonly MarketQuote[]
  readonly lastUpdated: string | undefined
}

const KR_EXCHANGES = new Set(["upbit", "bithumb", "coinone", "korbit"])

/** Columns whose values are magnitudes — right-aligned so digits stack. */
const NUMERIC_COLUMNS = new Set(["bid", "ask", "last", "volume_24h", "latency_ms"])

const SORT_ARIA = { asc: "ascending", desc: "descending" } as const

function SortIcon({ direction }: { readonly direction: "asc" | "desc" | false }) {
  if (direction === "asc") {
    return <ArrowUp className="sort-icon active" size={12} aria-hidden="true" />
  }
  if (direction === "desc") {
    return <ArrowDown className="sort-icon active" size={12} aria-hidden="true" />
  }
  return <ChevronsUpDown className="sort-icon" size={12} aria-hidden="true" />
}

const exchangeRegion = (exchange: string) => (KR_EXCHANGES.has(exchange) ? "KR" : "GLOBAL")

const quoteCurrency = (symbol: string) => symbol.split("/")[1] ?? ""

/** Shows the exchange's own price next to the USDT figure used for comparison. */
function NativePrice({
  price,
  symbol,
}: {
  readonly price: string | null
  readonly symbol: string | null
}) {
  if (price === null || symbol === null) {
    return null
  }
  return (
    <small className="native-price">
      {compactDecimal(price, 0)} {quoteCurrency(symbol)}
    </small>
  )
}

export function MarketTable({ quotes, lastUpdated }: MarketTableProps) {
  const t = useT()
  const [sorting, setSorting] = useState<SortingState>([])
  const [exchange, setExchange] = useState("all")
  const [region, setRegion] = useState("all")
  const [status, setStatus] = useState("all")
  const [minimumPrice, setMinimumPrice] = useState("")
  const [minimumVolume, setMinimumVolume] = useState("")
  const [maximumLatency, setMaximumLatency] = useState("")
  const columns = useMemo(
    () => [
      columnHelper.accessor("exchange", {
        header: t("market", "exchange"),
        cell: (info) => <strong>{info.getValue().toUpperCase()}</strong>,
      }),
      columnHelper.accessor("bid", {
        header: t("market", "bid"),
        cell: (info) => (
          <span className="price-cell">
            <b className={info.row.original.is_highest_bid ? "best-cell" : "plain-cell"}>
              {compactDecimal(info.getValue())}
            </b>
            <NativePrice
              price={info.row.original.native_bid}
              symbol={info.row.original.native_symbol}
            />
          </span>
        ),
      }),
      columnHelper.accessor("ask", {
        header: t("market", "ask"),
        cell: (info) => (
          <span className="price-cell">
            <b className={info.row.original.is_lowest_ask ? "best-cell" : "plain-cell"}>
              {compactDecimal(info.getValue())}
            </b>
            <NativePrice
              price={info.row.original.native_ask}
              symbol={info.row.original.native_symbol}
            />
          </span>
        ),
      }),
      columnHelper.accessor("last", {
        header: t("market", "last"),
        cell: (info) => <span className="price-cell">{compactDecimal(info.getValue())}</span>,
      }),
      columnHelper.accessor("volume_24h", {
        header: t("market", "volume"),
        cell: (info) => <span className="price-cell">{compactDecimal(info.getValue(), 0)}</span>,
      }),
      columnHelper.accessor("latency_ms", {
        header: t("market", "latency"),
        cell: (info) => `${info.getValue()} ms`,
      }),
      columnHelper.accessor("status", {
        header: t("market", "status"),
        cell: (info) => <StatusBadge status={info.getValue()} />,
      }),
    ],
    [t],
  )
  const exchangeOptions = useMemo(
    () => [...new Set(quotes.map((quote) => quote.exchange))].sort(),
    [quotes],
  )
  const data = useMemo(() => {
    const minPrice = Number(minimumPrice)
    const minVolume = Number(minimumVolume)
    const maxLatency = Number(maximumLatency)

    return quotes.filter((quote) => {
      if (exchange !== "all" && quote.exchange !== exchange) return false
      if (region !== "all" && exchangeRegion(quote.exchange) !== region) return false
      if (status !== "all" && quote.status !== status) return false
      if (minimumPrice && Number(quote.last) < minPrice) return false
      if (minimumVolume && Number(quote.volume_24h) < minVolume) return false
      return !maximumLatency || quote.latency_ms <= maxLatency
    })
  }, [exchange, maximumLatency, minimumPrice, minimumVolume, quotes, region, status])
  const table = useReactTable({
    columns,
    data,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    onSortingChange: setSorting,
    state: { sorting },
  })

  return (
    <section className="panel">
      <div className="panel-head">
        <span className="label">{t("market", "title")}</span>
        <span className="metric-note">
          {lastUpdated
            ? `${t("market", "updated")} ${new Date(lastUpdated).toLocaleTimeString()}`
            : `${quotes.length} ${t("market", "rows")}`}
        </span>
      </div>
      <fieldset className="market-filters">
        <legend>{t("market", "filters")}</legend>
        <label>
          {t("market", "exchange")}
          <select value={exchange} onChange={(event) => setExchange(event.target.value)}>
            <option value="all">{t("market", "all")}</option>
            {exchangeOptions.map((code) => (
              <option key={code} value={code}>
                {code.toUpperCase()}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("market", "region")}
          <select value={region} onChange={(event) => setRegion(event.target.value)}>
            <option value="all">{t("market", "all")}</option>
            <option value="KR">KR</option>
            <option value="GLOBAL">{t("market", "global")}</option>
          </select>
        </label>
        <label>
          {t("market", "status")}
          <select value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="all">{t("market", "all")}</option>
            <option value="HEALTHY">Healthy</option>
            <option value="STALE">Stale</option>
            <option value="DEGRADED">Degraded</option>
            <option value="RATE_LIMITED">Rate limited</option>
            <option value="MAINTENANCE">Maintenance</option>
            <option value="DISCONNECTED">Disconnected</option>
            <option value="DISABLED">Disabled</option>
          </select>
        </label>
        <label>
          {t("market", "minPrice")}
          <input
            inputMode="decimal"
            min="0"
            onChange={(event) => setMinimumPrice(event.target.value)}
            type="number"
            value={minimumPrice}
          />
        </label>
        <label>
          {t("market", "minVolume")}
          <input
            inputMode="decimal"
            min="0"
            onChange={(event) => setMinimumVolume(event.target.value)}
            type="number"
            value={minimumVolume}
          />
        </label>
        <label>
          {t("market", "maxLatency")}
          <input
            inputMode="numeric"
            min="0"
            onChange={(event) => setMaximumLatency(event.target.value)}
            type="number"
            value={maximumLatency}
          />
        </label>
      </fieldset>
      <div className="table-wrap">
        <table>
          <thead>
            {table.getHeaderGroups().map((headerGroup) => (
              <tr key={headerGroup.id}>
                {headerGroup.headers.map((header) => {
                  const sorted = header.column.getIsSorted()
                  return (
                    <th
                      key={header.id}
                      aria-sort={sorted ? SORT_ARIA[sorted] : "none"}
                      className={NUMERIC_COLUMNS.has(header.column.id) ? "num" : undefined}
                    >
                      {header.isPlaceholder ? null : (
                        <button
                          className="table-sort"
                          type="button"
                          onClick={header.column.getToggleSortingHandler()}
                        >
                          {flexRender(header.column.columnDef.header, header.getContext())}
                          <SortIcon direction={sorted} />
                        </button>
                      )}
                    </th>
                  )
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr key={row.id}>
                {row.getVisibleCells().map((cell) => (
                  <td
                    key={cell.id}
                    className={NUMERIC_COLUMNS.has(cell.column.id) ? "num" : undefined}
                  >
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
