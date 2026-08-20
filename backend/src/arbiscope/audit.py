from datetime import datetime

from arbiscope.models import ApiModel


class AuditLog(ApiModel):
    id: int
    actor: str
    actor_role: str | None
    action: str
    resource_type: str | None
    resource_id: str | None
    request_id: str | None
    before: dict[str, str] | None
    after: dict[str, str] | None
    created_at: datetime
