"use client"

import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useEffect, useState } from "react"

import { approveWithdrawal, prepareWithdrawal } from "@/lib/api"
import { compactDecimal } from "@/lib/format"
import type { WithdrawalWhitelistEntry } from "@/lib/schemas"
import type { WithdrawalRequest } from "@/lib/withdrawalSchemas"

type WithdrawalReviewActionsProps = {
  readonly whitelist: readonly WithdrawalWhitelistEntry[]
}

class MissingWhitelistError extends Error {
  constructor() {
    super("No withdrawal whitelist entry is available.")
    this.name = "MissingWhitelistError"
  }
}

class MissingWithdrawalRequestError extends Error {
  constructor() {
    super("Prepare a withdrawal request before approval.")
    this.name = "MissingWithdrawalRequestError"
  }
}

export function WithdrawalReviewActions({ whitelist }: WithdrawalReviewActionsProps) {
  const queryClient = useQueryClient()
  const firstWhitelist = whitelist[0]
  const [amount, setAmount] = useState(firstWhitelist?.min_amount ?? "0.001")
  const [approvalToken, setApprovalToken] = useState("123456")
  const [request, setRequest] = useState<WithdrawalRequest | undefined>(undefined)
  const latestEvent = request?.events.at(-1)

  useEffect(() => {
    if (firstWhitelist) {
      setAmount(firstWhitelist.min_amount)
    }
  }, [firstWhitelist])

  const prepare = useMutation({
    mutationFn: async () => {
      if (!firstWhitelist) {
        throw new MissingWhitelistError()
      }
      return prepareWithdrawal({
        source_exchange: firstWhitelist.source_exchange,
        destination_exchange: firstWhitelist.destination_exchange,
        asset: firstWhitelist.asset,
        network: firstWhitelist.network,
        amount,
        whitelist_id: firstWhitelist.id,
      })
    },
    onSuccess: (prepared) => {
      setRequest(prepared)
      void queryClient.invalidateQueries({ queryKey: ["audit-logs"] })
    },
  })
  const approve = useMutation({
    mutationFn: async () => {
      if (!request) {
        throw new MissingWithdrawalRequestError()
      }
      return approveWithdrawal(request.id, approvalToken)
    },
    onSuccess: (approved) => {
      setRequest(approved)
      void queryClient.invalidateQueries({ queryKey: ["audit-logs"] })
    },
  })

  return (
    <div className="alert-form">
      <div className="strategy-list">
        {firstWhitelist ? (
          <div className="strategy-row">
            <span>{firstWhitelist.address_masked}</span>
            <strong>{firstWhitelist.network}</strong>
            <span>fee {compactDecimal(firstWhitelist.withdrawal_fee, 4)}</span>
          </div>
        ) : null}
        {request ? (
          <>
            <div className="strategy-row">
              <span>Net amount</span>
              <strong>{compactDecimal(request.net_amount, 6)}</strong>
              <span>{request.failure_reason ?? "mock guarded"}</span>
            </div>
            {request.events.map((event) => (
              <div className="strategy-row" key={`${event.status}-${event.created_at}`}>
                <span>{event.status}</span>
                <strong>{new Date(event.created_at).toLocaleTimeString()}</strong>
                <span>{event.reason}</span>
              </div>
            ))}
          </>
        ) : null}
      </div>
      <div className="form-grid">
        <label className="field">
          <span className="field-label">Amount</span>
          <input
            className="control"
            inputMode="decimal"
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
          />
        </label>
        <label className="field">
          <span className="field-label">2FA token</span>
          <input
            className="control"
            maxLength={12}
            minLength={6}
            value={approvalToken}
            onChange={(event) => setApprovalToken(event.target.value)}
          />
        </label>
      </div>
      <div className="form-actions">
        <button
          className="text-button"
          type="button"
          disabled={!firstWhitelist || prepare.isPending}
          onClick={() => prepare.mutate()}
        >
          Prepare mock
        </button>
        <button
          className="text-button"
          type="button"
          disabled={!request || approve.isPending}
          onClick={() => approve.mutate()}
        >
          Approve mock
        </button>
      </div>
      <div className="status-line">
        <span>{latestEvent?.reason ?? "No request prepared"}</span>
        <strong>{request?.status ?? "READY"}</strong>
      </div>
      {prepare.error ? <p className="error-text">{prepare.error.message}</p> : null}
      {approve.error ? <p className="error-text">{approve.error.message}</p> : null}
    </div>
  )
}
