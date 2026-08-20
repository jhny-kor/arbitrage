from decimal import Decimal

from arbiscope.models import RuntimeSettings, RuntimeSettingsPatchInput


def default_settings() -> RuntimeSettings:
    return RuntimeSettings(
        market_stale_ms=3000,
        default_trade_amount=Decimal(1000),
        min_profit_pct=Decimal("0.70"),
        safety_margin_pct=Decimal("0.10"),
        telegram_enabled=False,
        trading_enabled=False,
        withdrawal_enabled=False,
        emergency_stop=True,
    )


def patched_settings(
    *,
    current: RuntimeSettings,
    payload: RuntimeSettingsPatchInput,
) -> RuntimeSettings:
    return RuntimeSettings(
        market_stale_ms=payload.market_stale_ms or current.market_stale_ms,
        default_trade_amount=payload.default_trade_amount or current.default_trade_amount,
        min_profit_pct=payload.min_profit_pct or current.min_profit_pct,
        safety_margin_pct=payload.safety_margin_pct or current.safety_margin_pct,
        telegram_enabled=(
            payload.telegram_enabled
            if payload.telegram_enabled is not None
            else current.telegram_enabled
        ),
        trading_enabled=False,
        withdrawal_enabled=False,
        emergency_stop=(
            payload.emergency_stop
            if payload.emergency_stop is not None
            else current.emergency_stop
        ),
    )
