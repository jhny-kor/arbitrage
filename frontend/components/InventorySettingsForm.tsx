"use client"

import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useEffect, useState } from "react"

import { patchInventoryStrategy, setInventoryMode } from "@/lib/api"
import type { InventorySettings } from "@/lib/inventorySchemas"

type InventorySettingsFormProps = {
  readonly settings: InventorySettings | undefined
}

type InventoryForm = Omit<InventorySettings, "mode">

const defaultForm: InventoryForm = {
  target_base_ratio_pct: "50",
  drift_threshold_pct: "10",
  rebalance_cooldown_seconds: 21600,
  rebalance_cost_cap_pct: "0.30",
  max_rebalance_transfers: 3,
  max_order_amount: "1000",
  min_profit_pct: "0.70",
  leg_risk_limit_pct: "0.50",
  leg_risk_abs: "50",
}

export function InventorySettingsForm({ settings }: InventorySettingsFormProps) {
  const queryClient = useQueryClient()
  const [form, setForm] = useState<InventoryForm>(settings ?? defaultForm)

  useEffect(() => {
    setForm(settings ?? defaultForm)
  }, [settings])

  const saveSettings = useMutation({
    mutationFn: () => patchInventoryStrategy(form),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["inventory-strategy"] })
      void queryClient.invalidateQueries({ queryKey: ["inventory"] })
      void queryClient.invalidateQueries({ queryKey: ["audit-logs"] })
    },
  })
  const keepPaperMode = useMutation({
    mutationFn: () => setInventoryMode("PAPER"),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["inventory-strategy"] })
      void queryClient.invalidateQueries({ queryKey: ["inventory"] })
      void queryClient.invalidateQueries({ queryKey: ["audit-logs"] })
    },
  })

  return (
    <div className="alert-form">
      <div className="form-grid">
        <label className="field">
          <span className="field-label">Target %</span>
          <input
            className="control"
            inputMode="decimal"
            value={form.target_base_ratio_pct}
            onChange={(event) => setForm({ ...form, target_base_ratio_pct: event.target.value })}
          />
        </label>
        <label className="field">
          <span className="field-label">Drift %</span>
          <input
            className="control"
            inputMode="decimal"
            value={form.drift_threshold_pct}
            onChange={(event) => setForm({ ...form, drift_threshold_pct: event.target.value })}
          />
        </label>
        <label className="field">
          <span className="field-label">Max transfers</span>
          <input
            className="control"
            inputMode="numeric"
            value={form.max_rebalance_transfers}
            onChange={(event) =>
              setForm({ ...form, max_rebalance_transfers: Number(event.target.value) })
            }
          />
        </label>
        <label className="field">
          <span className="field-label">Max order</span>
          <input
            className="control"
            inputMode="decimal"
            value={form.max_order_amount}
            onChange={(event) => setForm({ ...form, max_order_amount: event.target.value })}
          />
        </label>
        <label className="field">
          <span className="field-label">Min profit %</span>
          <input
            className="control"
            inputMode="decimal"
            value={form.min_profit_pct}
            onChange={(event) => setForm({ ...form, min_profit_pct: event.target.value })}
          />
        </label>
        <label className="field">
          <span className="field-label">Leg risk abs</span>
          <input
            className="control"
            inputMode="decimal"
            value={form.leg_risk_abs}
            onChange={(event) => setForm({ ...form, leg_risk_abs: event.target.value })}
          />
        </label>
      </div>
      <div className="form-actions">
        <button
          className="text-button"
          type="button"
          disabled={saveSettings.isPending}
          onClick={() => saveSettings.mutate()}
        >
          Save settings
        </button>
        <button
          className="text-button"
          type="button"
          disabled={keepPaperMode.isPending}
          onClick={() => keepPaperMode.mutate()}
        >
          Set PAPER
        </button>
      </div>
      <div className="status-line">
        <span>{settings ? `Mode ${settings.mode}` : "Settings loading"}</span>
        <strong>{saveSettings.data ? "SAVED" : "READY"}</strong>
      </div>
      {saveSettings.error ? <p className="error-text">{saveSettings.error.message}</p> : null}
      {keepPaperMode.error ? <p className="error-text">{keepPaperMode.error.message}</p> : null}
    </div>
  )
}
