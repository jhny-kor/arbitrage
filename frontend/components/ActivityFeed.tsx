"use client"

import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Bell, RadioTower } from "lucide-react"
import { useEffect, useMemo, useState } from "react"

import { createAlertRule, patchAlertRule, testAlertRule } from "@/lib/api"
import { ageLabel } from "@/lib/format"
import { useT } from "@/lib/i18n"
import type {
  AlertHistory,
  AlertRule,
  ExchangeInfo,
  MarketEvent,
  RuntimeSettings,
} from "@/lib/schemas"

type ActivityFeedProps = {
  readonly symbol: string
  readonly connection: string
  readonly liveEvent: MarketEvent | undefined
  readonly exchanges: readonly ExchangeInfo[]
  readonly settings: RuntimeSettings | undefined
  readonly alertRules: readonly AlertRule[]
}

type AlertForm = {
  readonly minProfitPct: string
  readonly durationSeconds: string
  readonly cooldownSeconds: string
  readonly improvementPct: string
  readonly telegramEnabled: boolean
  readonly enabled: boolean
}

const defaultAlertForm: AlertForm = {
  minProfitPct: "0.20",
  durationSeconds: "10",
  cooldownSeconds: "300",
  improvementPct: "0.20",
  telegramEnabled: true,
  enabled: true,
}

export function ActivityFeed({
  symbol,
  connection,
  liveEvent,
  exchanges,
  settings,
  alertRules,
}: ActivityFeedProps) {
  const t = useT()
  const queryClient = useQueryClient()
  const healthyCount = exchanges.filter((exchange) => exchange.status === "HEALTHY").length
  const activeRule = useMemo(
    () => alertRules.find((rule) => rule.symbol === symbol),
    [alertRules, symbol],
  )
  const [form, setForm] = useState(defaultAlertForm)
  const [lastAlert, setLastAlert] = useState<AlertHistory | undefined>(undefined)

  useEffect(() => {
    setForm(
      activeRule
        ? {
            minProfitPct: activeRule.min_profit_pct,
            durationSeconds: String(activeRule.min_duration_seconds),
            cooldownSeconds: String(activeRule.cooldown_seconds),
            improvementPct: activeRule.improvement_threshold_pct,
            telegramEnabled: activeRule.telegram_enabled,
            enabled: activeRule.enabled,
          }
        : defaultAlertForm,
    )
  }, [activeRule])

  const saveRule = useMutation({
    mutationFn: async () => {
      const payload = {
        name: `${symbol} spread`,
        min_profit_pct: form.minProfitPct,
        min_duration_seconds: Number(form.durationSeconds),
        cooldown_seconds: Number(form.cooldownSeconds),
        improvement_threshold_pct: form.improvementPct,
        telegram_enabled: form.telegramEnabled,
        enabled: form.enabled,
      }
      return activeRule
        ? patchAlertRule(activeRule.id, payload)
        : createAlertRule({ ...payload, symbol })
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["alert-rules"] })
    },
  })
  const testRule = useMutation({
    mutationFn: async () => {
      const savedRule = activeRule ?? (await saveRule.mutateAsync())
      return testAlertRule(savedRule.id)
    },
    onSuccess: (result) => {
      setLastAlert(result)
    },
  })

  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <span className="label">{t("panel", "collector")}</span>
          <RadioTower size={18} color="var(--blue)" />
        </div>
        <div className="activity-list">
          <div className="activity-row">
            <span className="pulse" />
            <span>{connection}</span>
          </div>
          <div className="activity-row">
            <span>
              {healthyCount}/{exchanges.length} healthy exchanges
            </span>
          </div>
          {liveEvent ? (
            <div className="activity-row">
              <span>
                #{liveEvent.sequence} {liveEvent.data.exchange.toUpperCase()} {liveEvent.data.ask}
              </span>
            </div>
          ) : null}
        </div>
      </section>
      <section className="panel">
        <div className="panel-head">
          <span className="label">{t("panel", "alert")}</span>
          <Bell size={18} color="var(--amber)" />
        </div>
        <div className="activity-list">
          <div className="activity-row">
            <span>Telegram {settings?.telegram_enabled ? "enabled" : "disabled"}</span>
          </div>
          <div className="activity-row">
            <span>Emergency stop {settings?.emergency_stop ? "active" : "clear"}</span>
          </div>
          {liveEvent ? <div className="activity-row">{ageLabel(liveEvent.timestamp)}</div> : null}
        </div>
        <div className="alert-form">
          <div className="form-grid">
            <label className="field">
              <span className="field-label">Profit %</span>
              <input
                className="control"
                value={form.minProfitPct}
                onChange={(event) => setForm({ ...form, minProfitPct: event.target.value })}
              />
            </label>
            <label className="field">
              <span className="field-label">Duration</span>
              <input
                className="control"
                inputMode="numeric"
                value={form.durationSeconds}
                onChange={(event) => setForm({ ...form, durationSeconds: event.target.value })}
              />
            </label>
            <label className="field">
              <span className="field-label">Cooldown</span>
              <input
                className="control"
                inputMode="numeric"
                value={form.cooldownSeconds}
                onChange={(event) => setForm({ ...form, cooldownSeconds: event.target.value })}
              />
            </label>
            <label className="field">
              <span className="field-label">Improve %</span>
              <input
                className="control"
                value={form.improvementPct}
                onChange={(event) => setForm({ ...form, improvementPct: event.target.value })}
              />
            </label>
          </div>
          <div className="form-actions">
            <label className="toggle compact-toggle">
              <input
                type="checkbox"
                checked={form.enabled}
                onChange={(event) => setForm({ ...form, enabled: event.target.checked })}
              />
              Enabled
            </label>
            <label className="toggle compact-toggle">
              <input
                type="checkbox"
                checked={form.telegramEnabled}
                onChange={(event) => setForm({ ...form, telegramEnabled: event.target.checked })}
              />
              Mock send
            </label>
          </div>
          <div className="form-actions">
            <button
              className="text-button"
              type="button"
              disabled={saveRule.isPending}
              onClick={() => saveRule.mutate()}
            >
              Save rule
            </button>
            <button
              className="text-button"
              type="button"
              disabled={testRule.isPending}
              onClick={() => testRule.mutate()}
            >
              Test message
            </button>
          </div>
          <div className="status-line">
            <span>{activeRule ? activeRule.name : "No rule saved"}</span>
            <strong>{lastAlert?.status ?? (activeRule?.enabled ? "READY" : "OFF")}</strong>
          </div>
          {saveRule.error ? <p className="error-text">{saveRule.error.message}</p> : null}
          {testRule.error ? <p className="error-text">{testRule.error.message}</p> : null}
        </div>
      </section>
    </>
  )
}
