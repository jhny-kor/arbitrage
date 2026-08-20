import json
import logging
from datetime import UTC, datetime
from typing import cast, override

SENSITIVE_FIELD_NAMES = frozenset({"token", "api_key", "secret", "address"})


class JsonLogFormatter(logging.Formatter):
    @override
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "service": "arbiscope-api",
            "msg": record.getMessage(),
        }
        for name in ("request_id", "exchange", "symbol", "event", "latency_ms", "error_code"):
            value = getattr(record, name, None)
            if value is not None:
                payload[name] = value
        return json.dumps(mask_sensitive(payload), default=str, separators=(",", ":"))


def configure_structured_logging() -> logging.Logger:
    logger = logging.getLogger("arbiscope.operations")
    if not any(isinstance(handler.formatter, JsonLogFormatter) for handler in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger


def mask_sensitive(value: object) -> object:
    if isinstance(value, dict):
        mapping = cast("dict[object, object]", value)
        return {
            str(key): "***"
            if str(key).lower() in SENSITIVE_FIELD_NAMES
            else mask_sensitive(item)
            for key, item in mapping.items()
        }
    if isinstance(value, list):
        items = cast("list[object]", value)
        return [mask_sensitive(item) for item in items]
    return value
