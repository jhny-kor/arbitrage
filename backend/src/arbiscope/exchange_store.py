from arbiscope.models import (
    ExchangeInfo,
    ExchangePatchInput,
    ExchangeStatus,
    MarketQuote,
)


class ExchangeStore:
    def __init__(self, exchanges: list[ExchangeInfo]) -> None:
        self._exchanges: list[ExchangeInfo] = exchanges

    def items(self) -> list[ExchangeInfo]:
        return list(self._exchanges)

    def update(self, *, code: str, payload: ExchangePatchInput) -> ExchangeInfo | None:
        updated: list[ExchangeInfo] = []
        result: ExchangeInfo | None = None
        for exchange in self._exchanges:
            if exchange.code == code:
                result = _updated_exchange(exchange=exchange, payload=payload)
                updated.append(result)
            else:
                updated.append(exchange)
        self._exchanges = updated
        return result

    def restore_flags(self, flags: dict[str, tuple[bool, bool]]) -> None:
        """Reapply operator enable/disable decisions saved before the last restart.

        Venues ship disabled by design (staged rollout, PROJECT_PRD.md §14), so without this a
        restart silently drops every venue an operator had turned on — and the KRW venues carry
        the USDT/KRW market, so the FX rate disappears with them.
        """
        self._exchanges = [
            _with_flags(exchange=exchange, flags=flags[exchange.code])
            if exchange.code in flags
            else exchange
            for exchange in self._exchanges
        ]

    def enabled_codes(self) -> set[str]:
        return {
            exchange.code
            for exchange in self._exchanges
            if exchange.enabled and exchange.market_data_enabled
        }

    def record_collection_success(self, quote: MarketQuote) -> None:
        self._replace_collection_state(
            code=quote.exchange,
            status=ExchangeStatus.HEALTHY,
            latency_ms=quote.latency_ms,
            last_error=None,
        )

    def record_collection_failure(self, *, code: str, detail: str) -> None:
        self._replace_collection_state(
            code=code,
            status=(
                ExchangeStatus.RATE_LIMITED
                if detail == "RATE_LIMITED"
                else ExchangeStatus.DEGRADED
            ),
            latency_ms=None,
            last_error=detail,
        )

    def health(self, *, quotes: list[MarketQuote]) -> tuple[int, int, int]:
        active = len(
            [
                exchange
                for exchange in self._exchanges
                if exchange.enabled
                and exchange.market_data_enabled
                and exchange.status == ExchangeStatus.HEALTHY
            ],
        )
        degraded = len(
            [
                exchange
                for exchange in self._exchanges
                if exchange.status
                in {ExchangeStatus.DEGRADED, ExchangeStatus.DISCONNECTED, ExchangeStatus.STALE}
            ],
        )
        stale = len([quote for quote in quotes if quote.status == ExchangeStatus.STALE])
        return active, degraded, stale

    def _replace_collection_state(
        self,
        *,
        code: str,
        status: ExchangeStatus,
        latency_ms: int | None,
        last_error: str | None,
    ) -> None:
        self._exchanges = [
            ExchangeInfo(
                code=exchange.code,
                name=exchange.name,
                enabled=exchange.enabled,
                market_data_enabled=exchange.market_data_enabled,
                trading_enabled=False,
                withdrawal_enabled=False,
                status=status if exchange.code == code else exchange.status,
                latency_ms=latency_ms if exchange.code == code else exchange.latency_ms,
                last_error=last_error if exchange.code == code else exchange.last_error,
            )
            for exchange in self._exchanges
        ]


def _with_flags(*, exchange: ExchangeInfo, flags: tuple[bool, bool]) -> ExchangeInfo:
    enabled, market_data_enabled = flags
    return exchange.model_copy(
        update={
            "enabled": enabled,
            "market_data_enabled": market_data_enabled,
            # A restored venue has not been collected from yet this run, so it is disconnected
            # rather than healthy — the collector promotes it on its first successful fetch.
            "status": _synced_status(
                current=exchange.status,
                collecting=enabled and market_data_enabled,
            ),
        },
    )


def _updated_exchange(*, exchange: ExchangeInfo, payload: ExchangePatchInput) -> ExchangeInfo:
    enabled = payload.enabled if payload.enabled is not None else exchange.enabled
    market_data_enabled = (
        payload.market_data_enabled
        if payload.market_data_enabled is not None
        else exchange.market_data_enabled
    )
    return ExchangeInfo(
        code=exchange.code,
        name=exchange.name,
        enabled=enabled,
        market_data_enabled=market_data_enabled,
        trading_enabled=False,
        withdrawal_enabled=False,
        status=_synced_status(
            current=exchange.status,
            collecting=enabled and market_data_enabled,
        ),
        latency_ms=exchange.latency_ms,
        last_error=exchange.last_error,
    )


def _synced_status(*, current: ExchangeStatus, collecting: bool) -> ExchangeStatus:
    """Keep status consistent with the enable flags.

    Leaving a switched-on venue as DISABLED reports a state that contradicts its own flags and
    undercounts healthy collectors.
    """
    if not collecting:
        return ExchangeStatus.DISABLED
    if current == ExchangeStatus.DISABLED:
        # Just switched on: no data has arrived yet, so it is not healthy either.
        return ExchangeStatus.DISCONNECTED
    return current
