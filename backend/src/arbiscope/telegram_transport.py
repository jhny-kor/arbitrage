import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import ClassVar, cast

import anyio
import httpx2
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from arbiscope.alerts import AlertHistory, AlertStatus
from arbiscope.models import utc_now

logger = logging.getLogger(__name__)

HTTP_BAD_REQUEST = 400
HTTP_TOO_MANY_REQUESTS = 429

type JsonObject = dict[str, object]
type TelegramPost = Callable[[str, JsonObject, float], Awaitable["TelegramResponse"]]
type Sleep = Callable[[float], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class TelegramResponse:
    status_code: int
    payload: JsonObject


class TelegramSettings(BaseSettings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        extra="ignore",
        populate_by_name=True,
    )

    enabled: bool = Field(default=False, validation_alias="TELEGRAM_ENABLED")
    bot_token: SecretStr | None = Field(default=None, validation_alias="TELEGRAM_BOT_TOKEN")
    chat_id: str | None = Field(default=None, validation_alias="TELEGRAM_CHAT_ID")
    timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        le=30,
        validation_alias="TELEGRAM_TIMEOUT_SECONDS",
    )
    max_retries: int = Field(default=3, ge=0, le=3, validation_alias="TELEGRAM_MAX_RETRIES")

    @property
    def configured(self) -> bool:
        return self.enabled and self.bot_token is not None and bool(self.chat_id)


class OperationsTelegramSettings(BaseSettings):
    """Separate credentials for Alertmanager operational notifications."""

    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(extra="ignore")

    enabled: bool = False
    bot_token: SecretStr | None = None
    chat_id: str | None = None
    timeout_seconds: float = Field(default=5.0, gt=0, le=30)
    max_retries: int = Field(default=3, ge=0, le=3)

    def transport_settings(self) -> TelegramSettings:
        return TelegramSettings(
            enabled=self.enabled,
            bot_token=self.bot_token,
            chat_id=self.chat_id,
            timeout_seconds=self.timeout_seconds,
            max_retries=self.max_retries,
        )


class OperationsWarningTelegramSettings(OperationsTelegramSettings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        extra="ignore",
        env_prefix="OPERATIONS_WARNING_TELEGRAM_",
    )


class OperationsCriticalTelegramSettings(OperationsTelegramSettings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        extra="ignore",
        env_prefix="OPERATIONS_CRITICAL_TELEGRAM_",
    )


class TelegramTransport:
    def __init__(
        self,
        *,
        settings: TelegramSettings,
        post: TelegramPost | None = None,
        sleep: Sleep = anyio.sleep,
    ) -> None:
        self._settings: TelegramSettings = settings
        self._post: TelegramPost = post or _post_telegram
        self._sleep: Sleep = sleep

    @property
    def enabled(self) -> bool:
        return self._settings.configured

    async def deliver(self, alert: AlertHistory) -> AlertHistory:  # noqa: C901
        if not self.enabled:
            return _result(
                alert,
                status=AlertStatus.SUPPRESSED,
                failure_reason="TELEGRAM_DISABLED",
            )

        token = self._settings.bot_token
        chat_id = self._settings.chat_id
        if token is None or chat_id is None:
            return _result(
                alert,
                status=AlertStatus.SUPPRESSED,
                failure_reason="TELEGRAM_DISABLED",
            )
        url = f"https://api.telegram.org/bot{token.get_secret_value()}/sendMessage"
        payload: JsonObject = {"chat_id": chat_id, "text": alert.message}
        last_failure = "TELEGRAM_FAILED"
        for attempt in range(self._settings.max_retries + 1):
            try:
                response = await self._post(url, payload, self._settings.timeout_seconds)
            except httpx2.TimeoutException:
                last_failure = "TELEGRAM_TIMEOUT"
            except httpx2.HTTPError:
                last_failure = "TELEGRAM_FAILED"
            else:
                if (
                    response.status_code < HTTP_BAD_REQUEST
                    and response.payload.get("ok") is True
                ):
                    return _result(alert, status=AlertStatus.SENT, failure_reason=None)
                last_failure = _failure_reason(response)
                if last_failure == "INVALID_CHAT_ID":
                    break
                retry_after = _retry_after(response.payload)
                if (
                    last_failure == "TELEGRAM_RATE_LIMITED"
                    and attempt < self._settings.max_retries
                ):
                    await self._sleep(retry_after)
                    continue
            if attempt < self._settings.max_retries:
                await self._sleep(0.25 * (attempt + 1))
        logger.warning(
            "telegram delivery failed",
            extra={"event": "telegram_delivery_failed", "error_code": last_failure},
        )
        return _result(alert, status=AlertStatus.FAILED, failure_reason=last_failure)


async def _post_telegram(
    url: str,
    payload: JsonObject,
    timeout_seconds: float,
) -> TelegramResponse:
    async with httpx2.AsyncClient(timeout=timeout_seconds) as client:
        response = await client.post(url, json=payload)
    try:
        body = cast("object", response.json())
    except ValueError:
        body = {}
    return TelegramResponse(
        status_code=response.status_code,
        payload=_json_object(cast("object", body)),
    )


def _result(
    alert: AlertHistory,
    *,
    status: AlertStatus,
    failure_reason: str | None,
) -> AlertHistory:
    return alert.model_copy(
        update={
            "status": status,
            "sent_at": utc_now() if status == AlertStatus.SENT else None,
            "failure_reason": failure_reason,
        },
    )


def _failure_reason(response: TelegramResponse) -> str:
    if response.status_code == HTTP_TOO_MANY_REQUESTS:
        return "TELEGRAM_RATE_LIMITED"
    description = str(response.payload.get("description", "")).lower()
    if response.status_code == HTTP_BAD_REQUEST and (
        "chat not found" in description or "chat_id" in description
    ):
        return "INVALID_CHAT_ID"
    return "TELEGRAM_FAILED"


def _retry_after(payload: JsonObject) -> float:
    parameters = payload.get("parameters")
    if not isinstance(parameters, dict):
        return 1.0
    typed_parameters = cast("dict[object, object]", parameters)
    retry_after = typed_parameters.get("retry_after")
    if isinstance(retry_after, int | float) and retry_after > 0:
        return float(retry_after)
    return 1.0


def _json_object(value: object) -> JsonObject:
    if not isinstance(value, dict):
        return {}
    mapping = cast("dict[object, object]", value)
    return {str(key): item for key, item in mapping.items()}
