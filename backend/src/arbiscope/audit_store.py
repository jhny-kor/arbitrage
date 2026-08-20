from arbiscope.audit import AuditLog
from arbiscope.models import utc_now


class AuditStore:
    def __init__(self) -> None:
        self._items: list[AuditLog] = []
        self._sequence: int = 0

    def append(
        self,
        *,
        action: str,
        resource_type: str | None,
        resource_id: str | None,
        request_id: str | None,
        before: dict[str, str] | None = None,
        after: dict[str, str] | None = None,
        actor: str = "local-operator",
        actor_role: str | None = "OPERATOR",
    ) -> AuditLog:
        self._sequence += 1
        entry = AuditLog(
            id=self._sequence,
            actor=actor,
            actor_role=actor_role,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            request_id=request_id,
            before=before,
            after=after,
            created_at=utc_now(),
        )
        self._items.append(entry)
        return entry

    def restore(self, items: list[AuditLog]) -> None:
        self._items = list(items)
        self._sequence = max((item.id for item in items), default=0)

    def items(self, *, resource_type: str | None = None, limit: int = 50) -> list[AuditLog]:
        filtered = [
            item
            for item in reversed(self._items)
            if resource_type is None or item.resource_type == resource_type
        ]
        return filtered[:limit]
