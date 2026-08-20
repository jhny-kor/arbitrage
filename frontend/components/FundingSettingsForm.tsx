"use client"

import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useEffect, useState } from "react"

import { patchFundingStrategy } from "@/lib/api"
import type { FundingSettings } from "@/lib/schemas"

type FundingSettingsFormProps = {
  readonly symbol: string
  readonly settings: FundingSettings | undefined
}

const defaultForm: FundingSettings = {
  enabled: false,
  max_leverage: "3",
  reserve_margin_pct: "30",
  delta_threshold_pct: "5",
}

export function FundingSettingsForm({ symbol, settings }: FundingSettingsFormProps) {
  const queryClient = useQueryClient()
  const [form, setForm] = useState<FundingSettings>(settings ?? defaultForm)

  useEffect(() => {
    setForm(settings ?? defaultForm)
  }, [settings])

  const saveSettings = useMutation({
    mutationFn: () => patchFundingStrategy(form),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["funding", symbol] })
      void queryClient.invalidateQueries({ queryKey: ["funding-settings", symbol] })
      void queryClient.invalidateQueries({ queryKey: ["audit-logs"] })
    },
  })

  return (
    <div className="alert-form">
      <div className="form-grid">
        <label className="field">
          <span className="field-label">Leverage</span>
          <input
            className="control"
            inputMode="decimal"
            value={form.max_leverage}
            onChange={(event) => setForm({ ...form, max_leverage: event.target.value })}
          />
        </label>
        <label className="field">
          <span className="field-label">Reserve %</span>
          <input
            className="control"
            inputMode="decimal"
            value={form.reserve_margin_pct}
            onChange={(event) => setForm({ ...form, reserve_margin_pct: event.target.value })}
          />
        </label>
        <label className="field">
          <span className="field-label">Delta %</span>
          <input
            className="control"
            inputMode="decimal"
            value={form.delta_threshold_pct}
            onChange={(event) => setForm({ ...form, delta_threshold_pct: event.target.value })}
          />
        </label>
        <label className="toggle compact-toggle">
          <input
            type="checkbox"
            checked={form.enabled}
            onChange={(event) => setForm({ ...form, enabled: event.target.checked })}
          />
          Enabled
        </label>
      </div>
      <div className="form-actions">
        <button
          className="text-button"
          type="button"
          disabled={saveSettings.isPending}
          onClick={() => saveSettings.mutate()}
        >
          Save funding
        </button>
      </div>
      <div className="status-line">
        <span>
          {settings ? `Funding ${settings.enabled ? "enabled" : "disabled"}` : "Settings loading"}
        </span>
        <strong>{saveSettings.data ? "SAVED" : "READY"}</strong>
      </div>
      {saveSettings.error ? <p className="error-text">{saveSettings.error.message}</p> : null}
    </div>
  )
}
