from decimal import Decimal
from typing import Literal
from uuid import uuid4

from pydantic import Field

from arbiscope.alerts import AlertHistory, AlertStatus
from arbiscope.models import ApiModel, utc_now

type OperationsChannel = Literal["warning", "critical"]


class AlertmanagerAlert(ApiModel):
    status: str
    labels: dict[str, str] = Field(default_factory=dict)
    annotations: dict[str, str] = Field(default_factory=dict)


class AlertmanagerWebhook(ApiModel):
    status: str
    alerts: list[AlertmanagerAlert] = Field(min_length=1)


class OperationsAlertDelivery(ApiModel):
    received: int
    sent: int
    suppressed: int
    failed: int


def delivery_alert(*, channel: OperationsChannel, alert: AlertmanagerAlert) -> AlertHistory:
    now = utc_now()
    return AlertHistory(
        id=uuid4(),
        rule_id=uuid4(),
        opportunity_id=uuid4(),
        duplicate_key=f"operations:{channel}:{alert.labels.get('alertname', 'unknown')}",
        status=AlertStatus.PENDING,
        profit_pct=Decimal(0),
        sent_at=None,
        failure_reason=None,
        message=_message(channel=channel, alert=alert),
    ).model_copy(update={"sent_at": now})


def summarize_delivery(
    *,
    received: int,
    results: list[AlertHistory],
) -> OperationsAlertDelivery:
    return OperationsAlertDelivery(
        received=received,
        sent=sum(item.status is AlertStatus.SENT for item in results),
        suppressed=sum(item.status is AlertStatus.SUPPRESSED for item in results),
        failed=sum(item.status is AlertStatus.FAILED for item in results),
    )


def _message(*, channel: OperationsChannel, alert: AlertmanagerAlert) -> str:
    alert_name = alert.labels.get("alertname", "ArbiScope operational alert")
    summary = alert.annotations.get("summary", alert_name)
    runbook = alert.annotations.get("runbook_url")
    resolution = "resolved" if alert.status == "resolved" else "firing"
    lines = [
        f"[ArbiScope {channel.upper()}] {resolution}: {summary}",
        f"alert={alert_name}",
    ]
    if runbook:
        lines.append(f"runbook={runbook}")
    return "\n".join(lines)
