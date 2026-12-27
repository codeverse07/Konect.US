import base64
import hashlib
import hmac
import json
import logging
import time
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.mailer import mask_email
from app.models.harmony import AuditLog

logger = logging.getLogger("konect.webhooks.resend")

router = APIRouter(prefix="/api/webhooks", tags=["Email Webhooks"])

SUPPORTED_RESEND_EVENTS = {
    "email.sent",
    "email.delivered",
    "email.delivery_delayed",
    "email.bounced",
    "email.complained",
}


def _decode_svix_secret(secret: str) -> bytes:
    cleaned = secret.strip()
    if cleaned.startswith("whsec_"):
        cleaned = cleaned[len("whsec_") :]
    return base64.b64decode(cleaned)


def verify_resend_webhook_signature(
    *,
    raw_body: bytes,
    svix_id: str,
    svix_timestamp: str,
    svix_signature: str,
    secret: str,
    tolerance_seconds: int = 300,
) -> bool:
    if not secret or not svix_id or not svix_timestamp or not svix_signature:
        return False
    try:
        ts = int(svix_timestamp.strip())
    except ValueError:
        return False
    if abs(time.time() - ts) > tolerance_seconds:
        return False

    try:
        secret_bytes = _decode_svix_secret(secret)
    except Exception:
        return False

    signed_content = f"{svix_id}.{svix_timestamp}.{raw_body.decode('utf-8', errors='strict')}".encode("utf-8")
    expected_sig = base64.b64encode(hmac.new(secret_bytes, signed_content, hashlib.sha256).digest()).decode("utf-8")

    for part in svix_signature.split():
        if "," not in part:
            continue
        version, sig = part.split(",", 1)
        if version == "v1" and hmac.compare_digest(expected_sig, sig.strip()):
            return True
    return False


@router.post("/resend")
async def resend_webhook_listener(request: Request, db: Session = Depends(get_db)):
    """
    Verifies Svix webhook signatures from Resend and idempotently records email delivery,
    delay, bounce, and complaint lifecycle events into AuditLog without schema changes.
    """
    settings = get_settings()
    webhook_secret = (settings.RESEND_WEBHOOK_SECRET or "").strip()
    if not webhook_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook verification secret is not configured.",
        )

    raw_body = await request.body()
    svix_id = request.headers.get("svix-id", "")
    svix_timestamp = request.headers.get("svix-timestamp", "")
    svix_signature = request.headers.get("svix-signature", "")

    if not verify_resend_webhook_signature(
        raw_body=raw_body,
        svix_id=svix_id,
        svix_timestamp=svix_timestamp,
        svix_signature=svix_signature,
        secret=webhook_secret,
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook signature.")

    try:
        payload: Dict[str, Any] = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed webhook JSON.")

    event_type = str(payload.get("type") or "").strip()
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    email_id = str(data.get("email_id") or "")
    event_key = f"{svix_id}:{event_type}"[:64]

    client_ip = request.client.host if request.client else ""

    def _record_webhook_sync() -> Dict[str, Any]:
        # Idempotent processing check using existing AuditLog table
        existing = (
            db.query(AuditLog)
            .filter(AuditLog.action == "resend_webhook_event", AuditLog.target_id == event_key)
            .first()
        )
        if existing:
            return {"received": True, "duplicate": True, "event_id": svix_id, "type": event_type}

        to_list = data.get("to") if isinstance(data.get("to"), list) else []
        masked_recipients = [mask_email(str(addr)) for addr in to_list[:5]]
        bounce_info = data.get("bounce") if isinstance(data.get("bounce"), dict) else {}

        outcome = "success"
        if event_type in ("email.bounced", "email.complained"):
            outcome = "denied"
            logger.warning(
                "Resend webhook alert event=%s email_id=%s recipients=%s bounce_type=%s",
                event_type,
                email_id or "-",
                masked_recipients,
                bounce_info.get("type", ""),
            )
        elif event_type in SUPPORTED_RESEND_EVENTS:
            logger.info("Resend webhook event=%s email_id=%s recipients=%s", event_type, email_id or "-", masked_recipients)

        record_audit(
            db,
            action="resend_webhook_event",
            target_type="email_webhook",
            target_id=event_key,
            outcome=outcome,
            details={
                "svix_id": svix_id,
                "event_type": event_type,
                "email_id": email_id,
                "recipients_masked": masked_recipients,
                "bounce_type": bounce_info.get("type", ""),
                "bounce_sub_type": bounce_info.get("subType", ""),
            },
            ip_address=client_ip,
        )
        db.commit()
        return {"received": True, "duplicate": False, "event_id": svix_id, "type": event_type}

    return await run_in_threadpool(_record_webhook_sync)
