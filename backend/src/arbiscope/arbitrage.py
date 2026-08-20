from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal, localcontext
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from arbiscope.exchange_adapter_utils import AssetNetwork
from arbiscope.fx import (
    base_asset_of,
    fx_spread_pct,
    is_usdt_quoted,
    to_usdt_book,
)
from arbiscope.models import (
    ArbitrageOpportunity,
    CostBreakdown,
    FeeProfile,
    FxRate,
    OrderBook,
    VwapResult,
)

DECIMAL_SCALE = Decimal("0.000000000000000001")
ZERO = Decimal(0)
ONE_HUNDRED = Decimal(100)

type AssetNetworks = Mapping[tuple[str, str], AssetNetwork]

type Strategy = Literal["TRANSFER", "INVENTORY"]

# TRANSFER moves the asset between venues on every cycle, so it pays the withdrawal fee and
# converts currency each time. INVENTORY holds balances on both sides already: the same buy and
# sell happen simultaneously against existing inventory, so neither cost applies per cycle.
# See references/INVENTORY_REBALANCING_MODEL.md §8.3.
STRATEGIES: tuple[Strategy, ...] = ("TRANSFER", "INVENTORY")


def calculate_buy_vwap(*, book: OrderBook, trade_amount: Decimal) -> VwapResult:
    remaining = trade_amount
    quantity = ZERO
    spent = ZERO
    with localcontext() as context:
        context.prec = 50
        for level in book.asks:
            capacity = level.price * level.quantity
            if remaining <= capacity:
                filled_quantity = remaining / level.price
                quantity += filled_quantity
                spent += remaining
                return _valid_vwap(quantity=quantity, notional=spent)
            quantity += level.quantity
            spent += capacity
            remaining -= capacity
    return _invalid_vwap("INSUFFICIENT_LIQUIDITY")


def calculate_sell_vwap(*, book: OrderBook, quantity: Decimal) -> VwapResult:
    remaining = quantity
    sold = ZERO
    proceeds = ZERO
    with localcontext() as context:
        context.prec = 50
        for level in book.bids:
            if remaining <= level.quantity:
                sold += remaining
                proceeds += remaining * level.price
                return _valid_vwap(quantity=sold, notional=proceeds)
            sold += level.quantity
            proceeds += level.quantity * level.price
            remaining -= level.quantity
    return _invalid_vwap("INSUFFICIENT_LIQUIDITY")


def build_opportunities(
    *,
    symbol: str,
    trade_amount: Decimal,
    books: Sequence[OrderBook],
    fee_profiles: Mapping[str, FeeProfile],
    common_networks: Mapping[tuple[str, str], Sequence[str]] | None = None,
    asset_networks: AssetNetworks | None = None,
    fx_rate: FxRate | None,
    safety_margin_pct: Decimal,
    execution_buffer_pct: Decimal,
    detected_at: datetime,
) -> list[ArbitrageOpportunity]:
    """Compare every exchange pair on a single USDT-denominated basis.

    `books` are native books (KRW markets stay in KRW); they are converted to USDT here so that
    conversion, FX cost, and MISSING_FX_RATE all live in one place.
    """
    opportunities: list[ArbitrageOpportunity] = []
    for buy_book in books:
        for sell_book in books:
            if buy_book.exchange == sell_book.exchange:
                continue
            opportunities.extend(
                _evaluate_pair(
                    symbol=symbol,
                    trade_amount=trade_amount,
                    buy_book=buy_book,
                    sell_book=sell_book,
                    fee_profiles=fee_profiles,
                    networks=_networks_for(
                        common_networks=common_networks,
                        buy_exchange=buy_book.exchange,
                        sell_exchange=sell_book.exchange,
                    ),
                    asset_networks=asset_networks,
                    fx_rate=fx_rate,
                    safety_margin_pct=safety_margin_pct,
                    execution_buffer_pct=execution_buffer_pct,
                    detected_at=detected_at,
                )
            )
    return sorted(
        opportunities,
        key=lambda item: (item.valid, item.estimated_profit_pct, item.estimated_profit),
        reverse=True,
    )


def _evaluate_pair(
    *,
    symbol: str,
    trade_amount: Decimal,
    buy_book: OrderBook,
    sell_book: OrderBook,
    fee_profiles: Mapping[str, FeeProfile],
    networks: Sequence[str],
    asset_networks: AssetNetworks | None,
    fx_rate: FxRate | None,
    safety_margin_pct: Decimal,
    execution_buffer_pct: Decimal,
    detected_at: datetime,
) -> list[ArbitrageOpportunity]:
    """Price one ordered pair under every strategy, sharing a single VWAP pass."""
    converted_buy = to_usdt_book(book=buy_book, fx_rate=fx_rate)
    converted_sell = to_usdt_book(book=sell_book, fx_rate=fx_rate)
    if converted_buy is None or converted_sell is None:
        return [
            _unpriced_opportunity(
                symbol=symbol,
                trade_amount=trade_amount,
                buy_book=buy_book,
                sell_book=sell_book,
                strategy=strategy,
                fx_rate=fx_rate,
                invalid_reason="MISSING_FX_RATE",
                detected_at=detected_at,
            )
            for strategy in STRATEGIES
        ]
    buy_result = calculate_buy_vwap(book=converted_buy, trade_amount=trade_amount)
    if buy_result.invalid_reason is not None:
        return []
    sell_result = calculate_sell_vwap(book=converted_sell, quantity=buy_result.quantity)
    if sell_result.invalid_reason is not None or sell_result.vwap <= buy_result.vwap:
        return []
    return [
        _build_single_opportunity(
            symbol=symbol,
            trade_amount=trade_amount,
            buy_book=buy_book,
            sell_book=sell_book,
            buy_result=buy_result,
            sell_result=sell_result,
            strategy=strategy,
            fee_profiles=fee_profiles,
            networks=networks,
            asset_networks=asset_networks,
            fx_rate=fx_rate,
            safety_margin_pct=safety_margin_pct,
            execution_buffer_pct=execution_buffer_pct,
            detected_at=detected_at,
        )
        for strategy in STRATEGIES
    ]


def _build_single_opportunity(
    *,
    symbol: str,
    trade_amount: Decimal,
    buy_book: OrderBook,
    sell_book: OrderBook,
    buy_result: VwapResult,
    sell_result: VwapResult,
    strategy: Strategy,
    fee_profiles: Mapping[str, FeeProfile],
    networks: Sequence[str],
    asset_networks: AssetNetworks | None,
    fx_rate: FxRate | None,
    safety_margin_pct: Decimal,
    execution_buffer_pct: Decimal,
    detected_at: datetime,
) -> ArbitrageOpportunity:
    buy_fee_profile = fee_profiles[buy_book.exchange]
    sell_fee_profile = fee_profiles[sell_book.exchange]
    transfers = strategy == "TRANSFER"
    transfer_network = (
        _transfer_network(
            asset_networks=asset_networks,
            buy_exchange=buy_book.exchange,
            sell_exchange=sell_book.exchange,
            asset=base_asset_of(symbol),
        )
        if transfers
        else None
    )
    costs = _costs(
        buy_notional=buy_result.notional,
        sell_notional=sell_result.notional,
        buy_fee=buy_fee_profile.taker_fee,
        sell_fee=sell_fee_profile.taker_fee,
        safety_margin_pct=safety_margin_pct,
        execution_buffer_pct=execution_buffer_pct,
        fx_cost=_fx_cost(
            buy_book=buy_book,
            sell_book=sell_book,
            buy_notional=buy_result.notional,
            sell_notional=sell_result.notional,
            fx_rate=fx_rate,
        )
        if transfers
        else ZERO,
        withdrawal_cost=_withdrawal_cost(
            network=transfer_network,
            buy_vwap=buy_result.vwap,
        ),
    )
    gross_profit = sell_result.notional - buy_result.notional
    total_cost = (
        costs.buy_fee
        + costs.sell_fee
        + costs.slippage
        + costs.withdrawal
        + costs.fx
        + costs.safety_margin
    )
    estimated_profit = _q(gross_profit - total_cost)
    estimated_profit_pct = _q((estimated_profit / buy_result.notional) * ONE_HUNDRED)
    gross_spread_pct = _q(
        ((sell_result.vwap - buy_result.vwap) / buy_result.vwap) * ONE_HUNDRED,
    )
    invalid_reason = _invalid_reason(
        strategy=strategy,
        networks=networks,
        transfer_network=transfer_network,
        estimated_profit=estimated_profit,
    )
    return ArbitrageOpportunity(
        id=_opportunity_id(
            symbol=symbol,
            buy_exchange=buy_book.exchange,
            sell_exchange=sell_book.exchange,
            strategy=strategy,
            trade_amount=trade_amount,
            detected_at=detected_at,
        ),
        symbol=symbol,
        trade_amount=_q(trade_amount),
        buy_exchange=buy_book.exchange,
        sell_exchange=sell_book.exchange,
        strategy_type=strategy,
        buy_vwap=buy_result.vwap,
        sell_vwap=sell_result.vwap,
        gross_spread_pct=gross_spread_pct,
        costs=costs,
        estimated_profit=estimated_profit,
        estimated_profit_pct=estimated_profit_pct,
        # Inventory never moves the asset, so advertising a transfer route would mislead.
        common_networks=list(networks) if transfers else [],
        fx_rate=fx_rate,
        valid=invalid_reason is None,
        invalid_reason=invalid_reason,
        estimated_fields=_estimated_fields(
            buy_fee_profile,
            sell_fee_profile,
            transfer_network,
        ),
        detected_at=detected_at,
    )


def _unpriced_opportunity(
    *,
    symbol: str,
    trade_amount: Decimal,
    buy_book: OrderBook,
    sell_book: OrderBook,
    strategy: Strategy,
    fx_rate: FxRate | None,
    invalid_reason: str,
    detected_at: datetime,
) -> ArbitrageOpportunity:
    """Surface a pair that cannot be priced, zeroed so it is never mistaken for a real one."""
    return ArbitrageOpportunity(
        id=_opportunity_id(
            symbol=symbol,
            buy_exchange=buy_book.exchange,
            sell_exchange=sell_book.exchange,
            strategy=strategy,
            trade_amount=trade_amount,
            detected_at=detected_at,
        ),
        symbol=symbol,
        trade_amount=_q(trade_amount),
        buy_exchange=buy_book.exchange,
        sell_exchange=sell_book.exchange,
        strategy_type=strategy,
        buy_vwap=ZERO,
        sell_vwap=ZERO,
        gross_spread_pct=ZERO,
        costs=CostBreakdown(
            buy_fee=ZERO,
            sell_fee=ZERO,
            slippage=ZERO,
            withdrawal=ZERO,
            fx=ZERO,
            safety_margin=ZERO,
        ),
        estimated_profit=ZERO,
        estimated_profit_pct=ZERO,
        common_networks=[],
        fx_rate=fx_rate,
        valid=False,
        invalid_reason=invalid_reason,
        estimated_fields=[],
        detected_at=detected_at,
    )


def _costs(
    *,
    buy_notional: Decimal,
    sell_notional: Decimal,
    buy_fee: Decimal,
    sell_fee: Decimal,
    safety_margin_pct: Decimal,
    execution_buffer_pct: Decimal,
    fx_cost: Decimal,
    withdrawal_cost: Decimal,
) -> CostBreakdown:
    return CostBreakdown(
        buy_fee=_q(buy_notional * buy_fee),
        sell_fee=_q(sell_notional * sell_fee),
        slippage=_q(buy_notional * execution_buffer_pct / ONE_HUNDRED),
        withdrawal=_q(withdrawal_cost),
        fx=_q(fx_cost),
        safety_margin=_q(buy_notional * safety_margin_pct / ONE_HUNDRED),
    )


def _fx_cost(
    *,
    buy_book: OrderBook,
    sell_book: OrderBook,
    buy_notional: Decimal,
    sell_notional: Decimal,
    fx_rate: FxRate | None,
) -> Decimal:
    """Charge the FX spread only on legs that actually require converting currency."""
    if fx_rate is None:
        return ZERO
    buy_is_usdt = is_usdt_quoted(buy_book.symbol)
    sell_is_usdt = is_usdt_quoted(sell_book.symbol)
    # Same-currency pairs (USDT↔USDT or KRW↔KRW) never convert.
    if buy_is_usdt == sell_is_usdt:
        return ZERO
    spread_pct = fx_spread_pct(fx_rate)
    converted_notional = sell_notional if buy_is_usdt else buy_notional
    return converted_notional * spread_pct


def _withdrawal_cost(*, network: AssetNetwork | None, buy_vwap: Decimal) -> Decimal:
    """Asset-denominated withdrawal fee (e.g. 0.0002 BTC) expressed in the USDT quote."""
    if network is None:
        return ZERO
    return network.withdrawal_fee * buy_vwap


def _transfer_network(
    *,
    asset_networks: AssetNetworks | None,
    buy_exchange: str,
    sell_exchange: str,
    asset: str,
) -> AssetNetwork | None:
    # The asset is withdrawn from the buy exchange, so its network carries the fee.
    if asset_networks is None:
        return None
    withdraw_side = asset_networks.get((buy_exchange, asset))
    deposit_side = asset_networks.get((sell_exchange, asset))
    if withdraw_side is None:
        return None
    if deposit_side is not None and not deposit_side.deposit_enabled:
        return deposit_side
    return withdraw_side


def _estimated_fields(
    buy_fee_profile: FeeProfile,
    sell_fee_profile: FeeProfile,
    transfer_network: AssetNetwork | None,
) -> list[str]:
    fields: list[str] = []
    if buy_fee_profile.estimated:
        fields.append("buy_fee")
    if sell_fee_profile.estimated:
        fields.append("sell_fee")
    if transfer_network is not None and transfer_network.is_estimated:
        fields.append("withdrawal_fee")
    return fields


def _invalid_reason(
    *,
    strategy: Strategy,
    networks: Sequence[str],
    transfer_network: AssetNetwork | None,
    estimated_profit: Decimal,
) -> str | None:
    # Inventory trades both legs against balances already sitting on each venue, so network
    # availability, withdrawal locks, and deposit locks cannot block it.
    if strategy == "TRANSFER":
        if len(networks) == 0:
            return "NO_COMMON_NETWORK"
        if transfer_network is not None and not transfer_network.withdraw_enabled:
            return "WITHDRAW_DISABLED"
        if transfer_network is not None and not transfer_network.deposit_enabled:
            return "DEPOSIT_DISABLED"
    if estimated_profit <= ZERO:
        return "NEGATIVE_PROFIT"
    return None


def _networks_for(
    *,
    common_networks: Mapping[tuple[str, str], Sequence[str]] | None,
    buy_exchange: str,
    sell_exchange: str,
) -> Sequence[str]:
    if common_networks is None:
        return ()
    return common_networks.get((buy_exchange, sell_exchange), ())


def _opportunity_id(
    *,
    symbol: str,
    buy_exchange: str,
    sell_exchange: str,
    strategy: Strategy,
    trade_amount: Decimal,
    detected_at: datetime,
) -> UUID:
    # The strategy belongs in the key: one pair now yields a row per strategy, and without it
    # they would collide into a single id and the persisted history would silently keep one.
    key = f"{symbol}:{buy_exchange}:{sell_exchange}:{strategy}:{trade_amount}"
    return uuid5(NAMESPACE_URL, f"{key}:{detected_at.isoformat()}")


def _invalid_vwap(reason: str) -> VwapResult:
    return VwapResult(quantity=ZERO, vwap=ZERO, notional=ZERO, invalid_reason=reason)


def _valid_vwap(*, quantity: Decimal, notional: Decimal) -> VwapResult:
    return VwapResult(
        quantity=_q(quantity),
        vwap=_q(notional / quantity),
        notional=_q(notional),
    )


def _q(value: Decimal) -> Decimal:
    return value.quantize(DECIMAL_SCALE)
