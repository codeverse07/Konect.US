from typing import Any, Dict, Optional
from sqlalchemy.orm import Session
from app.models.harmony import AuditLog


def record_audit(
    db: Session,
    action: str,
    target_type: str,
    target_id: str = "",
    actor_user_id: Optional[str] = None,
    outcome: str = "success",
    details: Optional[Dict[str, Any]] = None,
    ip_address: str = "",
) -> AuditLog:
    entry = AuditLog(
        actor_user_id=actor_user_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        outcome=outcome,
        details=details or {},
        ip_address=ip_address,
    )
    db.add(entry)
    db.flush()
    return entry
