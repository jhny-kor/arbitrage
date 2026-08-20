from uuid import UUID, uuid4

from arbiscope.alerts import AlertHistory, evaluate_alerts
from arbiscope.models import (
    AlertRule,
    AlertRuleInput,
    AlertRulePatchInput,
    ArbitrageOpportunity,
    utc_now,
)


class AlertStore:
    def __init__(self) -> None:
        self._rules: list[AlertRule] = []
        self._history: list[AlertHistory] = []
        self._idempotency: dict[str, AlertHistory] = {}

    def rules(self) -> list[AlertRule]:
        return list(self._rules)

    def restore(self, *, rules: list[AlertRule], history: list[AlertHistory]) -> None:
        self._rules = list(rules)
        self._history = list(history)
        self._idempotency = {}

    def create_rule(self, payload: AlertRuleInput) -> AlertRule:
        rule = AlertRule(
            id=uuid4(),
            name=payload.name,
            symbol=payload.symbol,
            min_profit_pct=payload.min_profit_pct,
            min_duration_seconds=payload.min_duration_seconds,
            cooldown_seconds=payload.cooldown_seconds,
            improvement_threshold_pct=payload.improvement_threshold_pct,
            telegram_enabled=payload.telegram_enabled,
            enabled=payload.enabled,
        )
        self._rules.append(rule)
        return rule

    def patch_rule(self, *, rule_id: UUID, payload: AlertRulePatchInput) -> AlertRule | None:
        updated: list[AlertRule] = []
        result: AlertRule | None = None
        for rule in self._rules:
            if rule.id == rule_id:
                result = _patch_rule(rule=rule, payload=payload)
                updated.append(result)
            else:
                updated.append(rule)
        self._rules = updated
        return result

    def test_rule(
        self,
        *,
        rule_id: UUID,
        idempotency_key: str,
        opportunities: list[ArbitrageOpportunity],
        telegram_enabled: bool,
    ) -> AlertHistory | None:
        if idempotency_key in self._idempotency:
            return self._idempotency[idempotency_key]
        rule = self._find_rule(rule_id)
        if rule is None:
            return None
        decisions = evaluate_alerts(
            rules=[rule],
            opportunities=opportunities,
            history=self._history,
            now=utc_now(),
            telegram_enabled=telegram_enabled,
        )
        if len(decisions) == 0:
            return None
        result = decisions[0]
        self._history.append(result)
        self._idempotency[idempotency_key] = result
        return result

    def replace_history(self, alert: AlertHistory) -> AlertHistory:
        self._history = [item if item.id != alert.id else alert for item in self._history]
        for key, item in self._idempotency.items():
            if item.id == alert.id:
                self._idempotency[key] = alert
        return alert

    def _find_rule(self, rule_id: UUID) -> AlertRule | None:
        for rule in self._rules:
            if rule.id == rule_id:
                return rule
        return None


def _patch_rule(*, rule: AlertRule, payload: AlertRulePatchInput) -> AlertRule:
    min_profit_pct = (
        payload.min_profit_pct if payload.min_profit_pct is not None else rule.min_profit_pct
    )
    min_duration_seconds = (
        payload.min_duration_seconds
        if payload.min_duration_seconds is not None
        else rule.min_duration_seconds
    )
    cooldown_seconds = (
        payload.cooldown_seconds
        if payload.cooldown_seconds is not None
        else rule.cooldown_seconds
    )
    improvement_threshold_pct = (
        payload.improvement_threshold_pct
        if payload.improvement_threshold_pct is not None
        else rule.improvement_threshold_pct
    )
    telegram_enabled = (
        payload.telegram_enabled
        if payload.telegram_enabled is not None
        else rule.telegram_enabled
    )
    return AlertRule(
        id=rule.id,
        name=payload.name if payload.name is not None else rule.name,
        symbol=rule.symbol,
        min_profit_pct=min_profit_pct,
        min_duration_seconds=min_duration_seconds,
        cooldown_seconds=cooldown_seconds,
        improvement_threshold_pct=improvement_threshold_pct,
        telegram_enabled=telegram_enabled,
        enabled=payload.enabled if payload.enabled is not None else rule.enabled,
    )
