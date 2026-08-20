from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import SecretStr

from arbiscope.alerts import AlertHistory, AlertStatus
from arbiscope.structured_logging import mask_sensitive
from arbiscope.telegram_transport import (
    OperationsCriticalTelegramSettings,
    OperationsWarningTelegramSettings,
    TelegramResponse,
    TelegramSettings,
    TelegramTransport,
)

TEST_TOKEN = str(uuid4())


def _alert() -> AlertHistory:
    return AlertHistory(
        id=uuid4(),
        rule_id=uuid4(),
        opportunity_id=uuid4(),
        duplicate_key="BTC/USDT:binance:okx:TRANSFER",
        status=AlertStatus.PENDING,
        profit_pct=Decimal("0.3"),
        sent_at=None,
        failure_reason=None,
        message="BTC/USDT binance->okx amount=1000 net=0.3% networks=BTC",
    )


@pytest.mark.anyio
async def test_telegram_transport_retries_rate_limit_then_marks_sent() -> None:
    # Given: Telegram returns a retry_after hint before accepting a safe alert message.
    responses = iter(
        [
            TelegramResponse(429, {"parameters": {"retry_after": 2}}),
            TelegramResponse(200, {"ok": True}),
        ],
    )
    waits: list[float] = []

    async def post(_url: str, _payload: dict[str, object], _timeout: float) -> TelegramResponse:
        return next(responses)

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    transport = TelegramTransport(
        settings=TelegramSettings(
            enabled=True,
            bot_token=SecretStr(TEST_TOKEN),
            chat_id="12345",
        ),
        post=post,
        sleep=sleep,
    )

    # When: delivery observes the Telegram rate limit.
    delivered = await transport.deliver(_alert())

    # Then: it waits for the server-provided interval and records a successful send.
    assert waits == [2.0]
    assert delivered.status == AlertStatus.SENT
    assert delivered.failure_reason is None
    assert delivered.sent_at is not None


@pytest.mark.anyio
async def test_telegram_transport_marks_invalid_chat_as_failed_without_retry() -> None:
    # Given: Telegram rejects the configured chat identifier.
    waits: list[float] = []

    async def post(_url: str, _payload: dict[str, object], _timeout: float) -> TelegramResponse:
        return TelegramResponse(400, {"description": "Bad Request: chat not found"})

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    transport = TelegramTransport(
        settings=TelegramSettings(
            enabled=True,
            bot_token=SecretStr(TEST_TOKEN),
            chat_id="missing",
        ),
        post=post,
        sleep=sleep,
    )

    # When: delivery attempts to send the alert.
    delivered = await transport.deliver(_alert())

    # Then: the permanent configuration error is recorded and is not retried.
    assert waits == []
    assert delivered.status == AlertStatus.FAILED
    assert delivered.failure_reason == "INVALID_CHAT_ID"


def test_json_formatter_masks_sensitive_fields() -> None:
    # Given: a nested operational payload contains credential and withdrawal-address fields.
    # When: structured-log sanitization runs.
    sanitized = mask_sensitive({"token": "secret", "nested": {"address": "wallet"}})

    # Then: sensitive values cannot reach the log formatter output.
    assert sanitized == {"token": "***", "nested": {"address": "***"}}


def test_operations_telegram_channels_load_separate_environment_prefixes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: warning and critical operations notifications use different credentials.
    monkeypatch.setenv("OPERATIONS_WARNING_TELEGRAM_ENABLED", "true")
    monkeypatch.setenv("OPERATIONS_WARNING_TELEGRAM_BOT_TOKEN", "warning-token")
    monkeypatch.setenv("OPERATIONS_WARNING_TELEGRAM_CHAT_ID", "warning-chat")
    monkeypatch.setenv("OPERATIONS_CRITICAL_TELEGRAM_ENABLED", "true")
    monkeypatch.setenv("OPERATIONS_CRITICAL_TELEGRAM_BOT_TOKEN", "critical-token")
    monkeypatch.setenv("OPERATIONS_CRITICAL_TELEGRAM_CHAT_ID", "critical-chat")

    # When: both operations transports read their runtime settings.
    warning = OperationsWarningTelegramSettings().transport_settings()
    critical = OperationsCriticalTelegramSettings().transport_settings()

    # Then: no user opportunity-alert credential is shared between severity channels.
    assert warning.configured is True
    assert warning.chat_id == "warning-chat"
    assert critical.configured is True
    assert critical.chat_id == "critical-chat"
    assert warning.bot_token != critical.bot_token
