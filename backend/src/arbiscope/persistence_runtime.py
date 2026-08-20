import logging
from datetime import datetime
from typing import cast

from fastapi import FastAPI, Request
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from arbiscope.alerts import AlertHistory
from arbiscope.audit import AuditLog
from arbiscope.market_persistence import MarketPersistence
from arbiscope.models import (
    AlertRule,
    CollectionGap,
    ExchangeInfo,
    OpportunityHistoryPoint,
    PremiumHistoryPoint,
    RuntimeSettings,
)
from arbiscope.store import InMemoryStore

logger = logging.getLogger(__name__)


async def persist_runtime_settings(request: Request, settings: RuntimeSettings) -> None:
    persistence = _persistence(request)
    if persistence is None:
        return
    try:
        await persistence.save_runtime_settings(settings)
    except (OSError, RedisError, SQLAlchemyError):
        logger.exception("runtime settings persistence failed")


async def persist_alert_rule(request: Request, rule: AlertRule) -> None:
    persistence = _persistence(request)
    if persistence is None:
        return
    try:
        await persistence.save_alert_rule(rule)
    except (OSError, RedisError, SQLAlchemyError):
        logger.exception("alert rule persistence failed")


async def persist_alert_history(request: Request, alert: AlertHistory) -> None:
    persistence = _persistence(request)
    if persistence is None:
        return
    try:
        await persistence.save_alert_history(alert)
    except (OSError, RedisError, SQLAlchemyError):
        logger.exception("alert history persistence failed")


async def persist_audit_log(request: Request, audit_log: AuditLog) -> None:
    persistence = _persistence(request)
    if persistence is None:
        return
    try:
        await persistence.save_audit_log(audit_log)
    except (OSError, RedisError, SQLAlchemyError):
        logger.exception("audit log persistence failed")


async def load_opportunity_history(
    request: Request,
    *,
    symbol: str,
    since: datetime,
    limit: int,
) -> list[OpportunityHistoryPoint]:
    """Read recorded opportunities; an empty list when storage is not configured."""
    persistence = _persistence(request)
    if persistence is None:
        return []
    try:
        return await persistence.load_opportunity_history(
            symbol=symbol,
            since=since,
            limit=limit,
        )
    except (OSError, RedisError, SQLAlchemyError):
        logger.exception("opportunity history read failed")
        return []


async def load_premium_history(
    request: Request,
    *,
    symbol: str,
    since: datetime,
    limit: int,
) -> list[PremiumHistoryPoint]:
    """Read the premium series; an empty list when storage is not configured."""
    persistence = _persistence(request)
    if persistence is None:
        return []
    try:
        return await persistence.load_premium_history(
            symbol=symbol,
            since=since,
            limit=limit,
        )
    except (OSError, RedisError, SQLAlchemyError):
        logger.exception("premium history read failed")
        return []


async def load_premium_gaps(
    request: Request,
    *,
    symbol: str,
    since: datetime,
) -> list[CollectionGap]:
    """Stretches with no collected data; an empty list when storage is not configured."""
    persistence = _persistence(request)
    if persistence is None:
        return []
    try:
        return await persistence.load_premium_gaps(symbol=symbol, since=since)
    except (OSError, RedisError, SQLAlchemyError):
        logger.exception("premium gap read failed")
        return []


async def persist_exchange_flags(request: Request, exchange: ExchangeInfo) -> None:
    """Save an enable/disable decision so a restart does not silently undo it."""
    persistence = _persistence(request)
    if persistence is None:
        return
    try:
        await persistence.save_exchange_flags(exchange)
    except (OSError, RedisError, SQLAlchemyError):
        logger.exception("exchange flag persistence failed")


async def persist_paper_strategy_state(request: Request, app_store: InMemoryStore) -> None:
    persistence = _persistence(request)
    if persistence is None:
        return
    try:
        await persistence.save_paper_strategy_state(app_store.paper_strategy_state())
    except (OSError, RedisError, SQLAlchemyError):
        logger.exception("PAPER strategy persistence failed")


async def persist_withdrawal_state(request: Request, app_store: InMemoryStore) -> None:
    persistence = _persistence(request)
    if persistence is None:
        return
    try:
        await persistence.save_withdrawal_state(app_store.withdrawals.persisted_state())
    except (OSError, RedisError, SQLAlchemyError):
        logger.exception("withdrawal-review persistence failed")


def _persistence(request: Request) -> MarketPersistence | None:
    app = cast("FastAPI", request.scope["app"])
    value = getattr(app.state, "market_persistence", None)
    return value if isinstance(value, MarketPersistence) and value.enabled else None
