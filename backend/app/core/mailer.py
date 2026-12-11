from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from html import escape
import logging
import smtplib
import time
from typing import Optional
import uuid

import httpx
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings

logger = logging.getLogger("konect.mailer")

RESEND_EMAILS_URL = "https://api.resend.com/emails"
BREVO_EMAILS_URL = "https://api.brevo.com/v3/smtp/email"
RETRYABLE_HTTP_STATUSES = {429, 500, 502, 503, 504}


@dataclass
class EmailDeliveryResult:
    accepted: bool
    provider: str  # resend | brevo_api | smtp | none
    status: str  # accepted | invalid_credentials | rejected | rate_limited | timeout | network_error | smtp_auth_failed | smtp_error | unconfigured
    confirmation_state: str = "unconfirmed"  # unconfirmed | provider_accepted
    provider_message_id: Optional[str] = None
    http_status: Optional[int] = None
    attempts: int = 0
    error_code: str = ""


def mask_email(email: str) -> str:
    cleaned = (email or "").strip()
    if "@" not in cleaned:
        return "***"
    local, domain = cleaned.split("@", 1)
    if len(local) <= 1:
        masked_local = "*"
    elif len(local) == 2:
        masked_local = f"{local[0]}*"
    else:
        masked_local = f"{local[0]}***{local[-1]}"
    return f"{masked_local}@{domain}"


def _build_mime_message(
    *,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: Optional[str],
    from_email: str,
    from_name: str = "Konect.US",
    reply_to: Optional[str] = None,
) -> EmailMessage:
    domain = from_email.split("@")[-1] if "@" in from_email else "konect.us"
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((from_name, from_email))
    msg["To"] = to_email
    msg["Reply-To"] = formataddr((from_name, reply_to or from_email))
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=domain)
    msg["Auto-Submitted"] = "auto-generated"

    msg.set_content(text_body, subtype="plain", charset="utf-8")
    if html_body:
        msg.add_alternative(html_body, subtype="html", charset="utf-8")
    return msg


def render_transactional_html(
    *,
    greeting: str,
    intro: str,
    action_label: Optional[str] = None,
    action_url: Optional[str] = None,
    code_label: Optional[str] = None,
    code_value: Optional[str] = None,
    footer_note: str = "This is an automated security and account notice from Konect.US.",
    preheader: Optional[str] = None,
) -> str:
    preheader_text = escape(preheader or intro[:110])
    cta_block = ""
    if action_label and action_url:
        cta_block = f"""
        <table role="presentation" cellspacing="0" cellpadding="0" style="margin:0 0 22px;">
          <tr>
            <td style="border-radius:999px;background-color:#ea580c;">
              <a href="{escape(action_url)}" style="display:inline-block;padding:12px 24px;color:#ffffff;text-decoration:none;font-size:14px;font-weight:600;line-height:1.2;">
                {escape(action_label)}
              </a>
            </td>
          </tr>
        </table>"""

    code_block = ""
    if code_label and code_value:
        code_block = f"""
        <p style="margin:0 0 8px;font-size:12px;color:#6b5c54;">{escape(code_label)}</p>
        <div style="padding:12px 14px;background:#faf5f0;border:1px solid #eadfd6;border-radius:10px;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:13px;word-break:break-all;color:#181412;">
          {escape(code_value)}
        </div>"""

    fallback_link_block = ""
    if action_url:
        fallback_link_block = f"""
        <p style="margin:18px 0 0;font-size:12px;line-height:1.5;color:#6b5c54;">
          If the button does not open, copy this URL into your browser:<br>
          <span style="word-break:break-all;color:#9a3412;">{escape(action_url)}</span>
        </p>"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Konect.US</title>
</head>
<body style="margin:0;padding:24px 12px;background-color:#f6f3ef;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#181412;">
  <div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;">{preheader_text}</div>
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;margin:0 auto;background:#ffffff;border-radius:16px;border:1px solid #eadfd6;overflow:hidden;">
    <tr>
      <td style="padding:22px 28px;border-bottom:1px solid #f0e6de;background:#fffdfb;">
        <span style="font-size:18px;font-weight:700;letter-spacing:-0.01em;color:#c2410c;">Konect.US</span>
      </td>
    </tr>
    <tr>
      <td style="padding:28px;">
        <p style="margin:0 0 14px;font-size:15px;font-weight:600;color:#181412;">{escape(greeting)}</p>
        <p style="margin:0 0 22px;font-size:14px;line-height:1.6;color:#4a3f39;">{escape(intro)}</p>
        {cta_block}
        {code_block}
        {fallback_link_block}
        <p style="margin:22px 0 0;font-size:12px;line-height:1.55;color:#6b5c54;">{escape(footer_note)}</p>
      </td>
    </tr>
    <tr>
      <td style="padding:16px 28px;background:#faf7f4;border-top:1px solid #f0e6de;font-size:11px;line-height:1.5;color:#786a62;">
        Sent by Konect.US &middot; Human-first conversations &middot; Do not reply if unattended.
      </td>
    </tr>
  </table>
</body>
</html>"""


def _retry_sleep_seconds(attempt: int, retry_after_header: Optional[str] = None) -> float:
    if retry_after_header:
        try:
            parsed = float(retry_after_header.strip())
            return min(2.0, max(0.1, parsed))
        except ValueError:
            pass
    return min(2.0, 0.5 * (2**attempt))


def _send_via_resend(
    *,
    api_key: str,
    from_name: str,
    from_email: str,
    reply_to: str,
    to_email: str,
    subject: str,
    body: str,
    html_body: Optional[str],
    timeout_seconds: int,
    max_retries: int,
    idempotency_key: str,
    category: str,
) -> EmailDeliveryResult:
    payload: dict = {
        "from": f"{from_name} <{from_email}>",
        "to": [to_email],
        "reply_to": reply_to,
        "subject": subject,
        "text": body,
        "tags": [{"name": "category", "value": category or "transactional"}],
    }
    if html_body:
        payload["html"] = html_body

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Idempotency-Key": idempotency_key,
    }

    last_result = EmailDeliveryResult(accepted=False, provider="resend", status="network_error")
    total_tries = max(1, max_retries + 1)

    for attempt in range(total_tries):
        try:
            resp = httpx.post(
                RESEND_EMAILS_URL,
                headers=headers,
                json=payload,
                timeout=timeout_seconds,
            )
            status_code = resp.status_code

            if 200 <= status_code < 300:
                msg_id = None
                try:
                    data = resp.json()
                    if isinstance(data, dict):
                        msg_id = data.get("id")
                except Exception:
                    msg_id = None
                return EmailDeliveryResult(
                    accepted=True,
                    provider="resend",
                    status="accepted",
                    confirmation_state="provider_accepted",
                    provider_message_id=msg_id,
                    http_status=status_code,
                    attempts=attempt + 1,
                )

            err_name = ""
            try:
                err_json = resp.json()
                if isinstance(err_json, dict):
                    err_name = str(err_json.get("name") or err_json.get("code") or "")[:64]
            except Exception:
                err_name = ""

            if status_code in (401, 403):
                return EmailDeliveryResult(
                    accepted=False,
                    provider="resend",
                    status="invalid_credentials",
                    http_status=status_code,
                    attempts=attempt + 1,
                    error_code=err_name or f"http_{status_code}",
                )

            if status_code in RETRYABLE_HTTP_STATUSES:
                last_result = EmailDeliveryResult(
                    accepted=False,
                    provider="resend",
                    status="rate_limited" if status_code == 429 else "rejected",
                    http_status=status_code,
                    attempts=attempt + 1,
                    error_code=err_name or f"http_{status_code}",
                )
                if attempt + 1 < total_tries:
                    time.sleep(_retry_sleep_seconds(attempt, resp.headers.get("Retry-After")))
                    continue
                return last_result

            return EmailDeliveryResult(
                accepted=False,
                provider="resend",
                status="rejected",
                http_status=status_code,
                attempts=attempt + 1,
                error_code=err_name or f"http_{status_code}",
            )
        except httpx.TimeoutException:
            last_result = EmailDeliveryResult(
                accepted=False,
                provider="resend",
                status="timeout",
                attempts=attempt + 1,
                error_code="timeout",
            )
            if attempt + 1 < total_tries:
                time.sleep(_retry_sleep_seconds(attempt))
                continue
        except httpx.RequestError as exc:
            last_result = EmailDeliveryResult(
                accepted=False,
                provider="resend",
                status="network_error",
                attempts=attempt + 1,
                error_code=type(exc).__name__,
            )
            if attempt + 1 < total_tries:
                time.sleep(_retry_sleep_seconds(attempt))
                continue

    return last_result


def _send_via_brevo_api(
    *,
    api_key: str,
    from_name: str,
    from_email: str,
    reply_to: str,
    to_email: str,
    subject: str,
    body: str,
    html_body: Optional[str],
    timeout_seconds: int,
    max_retries: int,
    category: str,
) -> EmailDeliveryResult:
    payload: dict = {
        "sender": {"name": from_name, "email": from_email},
        "to": [{"email": to_email}],
        "replyTo": {"email": reply_to, "name": from_name},
        "subject": subject,
        "textContent": body,
        "tags": [category or "transactional"],
    }
    if html_body:
        payload["htmlContent"] = html_body

    headers = {
        "api-key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    last_result = EmailDeliveryResult(accepted=False, provider="brevo_api", status="network_error")
    total_tries = max(1, max_retries + 1)

    for attempt in range(total_tries):
        try:
            resp = httpx.post(
                BREVO_EMAILS_URL,
                headers=headers,
                json=payload,
                timeout=timeout_seconds,
            )
            status_code = resp.status_code

            if 200 <= status_code < 300:
                msg_id = None
                try:
                    data = resp.json()
                    if isinstance(data, dict):
                        msg_id = data.get("messageId")
                except Exception:
                    msg_id = None
                return EmailDeliveryResult(
                    accepted=True,
                    provider="brevo_api",
                    status="accepted",
                    confirmation_state="provider_accepted",
                    provider_message_id=msg_id,
                    http_status=status_code,
                    attempts=attempt + 1,
                )

            err_code = ""
            try:
                err_json = resp.json()
                if isinstance(err_json, dict):
                    err_code = str(err_json.get("code") or "")[:64]
            except Exception:
                err_code = ""

            if status_code in (401, 403):
                return EmailDeliveryResult(
                    accepted=False,
                    provider="brevo_api",
                    status="invalid_credentials",
                    http_status=status_code,
                    attempts=attempt + 1,
                    error_code=err_code or f"http_{status_code}",
                )

            if status_code in RETRYABLE_HTTP_STATUSES:
                last_result = EmailDeliveryResult(
                    accepted=False,
                    provider="brevo_api",
                    status="rate_limited" if status_code == 429 else "rejected",
                    http_status=status_code,
                    attempts=attempt + 1,
                    error_code=err_code or f"http_{status_code}",
                )
                if attempt + 1 < total_tries:
                    time.sleep(_retry_sleep_seconds(attempt, resp.headers.get("Retry-After")))
                    continue
                return last_result

            return EmailDeliveryResult(
                accepted=False,
                provider="brevo_api",
                status="rejected",
                http_status=status_code,
                attempts=attempt + 1,
                error_code=err_code or f"http_{status_code}",
            )
        except httpx.TimeoutException:
            last_result = EmailDeliveryResult(
                accepted=False,
                provider="brevo_api",
                status="timeout",
                attempts=attempt + 1,
                error_code="timeout",
            )
            if attempt + 1 < total_tries:
                time.sleep(_retry_sleep_seconds(attempt))
                continue
        except httpx.RequestError as exc:
            last_result = EmailDeliveryResult(
                accepted=False,
                provider="brevo_api",
                status="network_error",
                attempts=attempt + 1,
                error_code=type(exc).__name__,
            )
            if attempt + 1 < total_tries:
                time.sleep(_retry_sleep_seconds(attempt))
                continue

    return last_result


def _send_via_smtp(
    *,
    host: str,
    port: int,
    user: str,
    password: str,
    from_name: str,
    from_email: str,
    reply_to: str,
    to_email: str,
    subject: str,
    body: str,
    html_body: Optional[str],
    timeout_seconds: int,
    max_retries: int,
) -> EmailDeliveryResult:
    msg = _build_mime_message(
        to_email=to_email,
        subject=subject,
        text_body=body,
        html_body=html_body,
        from_email=from_email,
        from_name=from_name,
        reply_to=reply_to,
    )
    total_tries = max(1, max_retries + 1)
    last_result = EmailDeliveryResult(accepted=False, provider="smtp", status="smtp_error")

    for attempt in range(total_tries):
        try:
            if port == 465:
                with smtplib.SMTP_SSL(host, port, timeout=timeout_seconds) as server:
                    if user and password:
                        server.login(user, password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(host, port, timeout=timeout_seconds) as server:
                    server.ehlo()
                    if server.has_extn("starttls"):
                        server.starttls()
                        server.ehlo()
                    if user and password:
                        server.login(user, password)
                    server.send_message(msg)
            return EmailDeliveryResult(
                accepted=True,
                provider="smtp",
                status="accepted",
                confirmation_state="provider_accepted",
                provider_message_id=(msg["Message-ID"] or "").strip("<>"),
                attempts=attempt + 1,
            )
        except smtplib.SMTPAuthenticationError:
            return EmailDeliveryResult(
                accepted=False,
                provider="smtp",
                status="smtp_auth_failed",
                attempts=attempt + 1,
                error_code="SMTPAuthenticationError",
            )
        except (smtplib.SMTPSenderRefused, smtplib.SMTPRecipientsRefused) as exc:
            return EmailDeliveryResult(
                accepted=False,
                provider="smtp",
                status="rejected",
                attempts=attempt + 1,
                error_code=type(exc).__name__,
            )
        except TimeoutError:
            last_result = EmailDeliveryResult(
                accepted=False,
                provider="smtp",
                status="timeout",
                attempts=attempt + 1,
                error_code="TimeoutError",
            )
        except (smtplib.SMTPException, OSError) as exc:
            last_result = EmailDeliveryResult(
                accepted=False,
                provider="smtp",
                status="smtp_error",
                attempts=attempt + 1,
                error_code=type(exc).__name__,
            )
        if attempt + 1 < total_tries:
            time.sleep(_retry_sleep_seconds(attempt))
    return last_result


def _log_delivery_result(result: EmailDeliveryResult, to_email: str, category: str) -> None:
    masked = mask_email(to_email)
    if result.accepted:
        logger.info(
            "Email accepted by provider=%s category=%s recipient=%s msg_id=%s attempts=%s",
            result.provider,
            category,
            masked,
            result.provider_message_id or "-",
            result.attempts,
        )
    elif result.status == "unconfigured":
        logger.info("Email skipped (provider unconfigured) category=%s recipient=%s", category, masked)
    else:
        logger.warning(
            "Email delivery failed provider=%s status=%s category=%s recipient=%s http_status=%s attempts=%s error=%s",
            result.provider,
            result.status,
            category,
            masked,
            result.http_status,
            result.attempts,
            result.error_code or "-",
        )


def send_transactional_email_detailed(
    to_email: str,
    subject: str,
    body: str,
    html_body: Optional[str] = None,
    *,
    category: str = "transactional",
    idempotency_key: Optional[str] = None,
) -> EmailDeliveryResult:
    """
    Provider routing strategy:
      - Selected via EMAIL_PROVIDER (auto | resend | brevo_api | smtp).
      - In 'auto': uses Resend API (HTTPS 443) -> Brevo API (HTTPS 443) -> SMTP (e.g. Brevo port 2525 or local dev).
      - Never falls back silently from an HTTP API failure to SMTP.
      - Never logs passwords, API keys, reset tokens, or message bodies.
    """
    s = get_settings()
    provider = s.active_email_provider
    resend_key = (getattr(s, "RESEND_API_KEY", "") or "").strip()
    brevo_key = (getattr(s, "BREVO_API_KEY", "") or "").strip()
    sender_email = s.effective_sender_email
    reply_to = s.effective_reply_to
    idem_key = idempotency_key or f"konect-{uuid.uuid4().hex}"

    if provider == "resend":
        if not resend_key:
            res = EmailDeliveryResult(
                accepted=False,
                provider="resend",
                status="unconfigured",
                error_code="missing_resend_api_key",
            )
            _log_delivery_result(res, to_email, category)
            return res
        res = _send_via_resend(
            api_key=resend_key,
            from_name=s.EMAIL_FROM_NAME,
            from_email=sender_email,
            reply_to=reply_to,
            to_email=to_email,
            subject=subject,
            body=body,
            html_body=html_body,
            timeout_seconds=s.EMAIL_TIMEOUT_SECONDS,
            max_retries=s.EMAIL_MAX_RETRIES,
            idempotency_key=idem_key,
            category=category,
        )
        _log_delivery_result(res, to_email, category)
        return res

    if provider == "brevo_api":
        if not brevo_key:
            res = EmailDeliveryResult(
                accepted=False,
                provider="brevo_api",
                status="unconfigured",
                error_code="missing_brevo_api_key",
            )
            _log_delivery_result(res, to_email, category)
            return res
        res = _send_via_brevo_api(
            api_key=brevo_key,
            from_name=s.EMAIL_FROM_NAME,
            from_email=sender_email,
            reply_to=reply_to,
            to_email=to_email,
            subject=subject,
            body=body,
            html_body=html_body,
            timeout_seconds=s.EMAIL_TIMEOUT_SECONDS,
            max_retries=s.EMAIL_MAX_RETRIES,
            category=category,
        )
        _log_delivery_result(res, to_email, category)
        return res

    if provider != "smtp" or not s.SMTP_HOST.strip():
        res = EmailDeliveryResult(accepted=False, provider="none", status="unconfigured")
        _log_delivery_result(res, to_email, category)
        return res

    res = _send_via_smtp(
        host=s.SMTP_HOST.strip(),
        port=s.SMTP_PORT,
        user=s.SMTP_USER.strip(),
        password=s.SMTP_PASSWORD,
        from_name=s.EMAIL_FROM_NAME,
        from_email=sender_email,
        reply_to=reply_to,
        to_email=to_email,
        subject=subject,
        body=body,
        html_body=html_body,
        timeout_seconds=s.EMAIL_TIMEOUT_SECONDS,
        max_retries=s.EMAIL_MAX_RETRIES,
    )
    _log_delivery_result(res, to_email, category)
    return res


def send_transactional_email(
    to_email: str,
    subject: str,
    body: str,
    html_body: Optional[str] = None,
    *,
    category: str = "transactional",
    idempotency_key: Optional[str] = None,
) -> bool:
    """Backward-compatible boolean wrapper around send_transactional_email_detailed."""
    return send_transactional_email_detailed(
        to_email,
        subject,
        body,
        html_body=html_body,
        category=category,
        idempotency_key=idempotency_key,
    ).accepted


def record_email_audit(
    db: Session,
    *,
    category: str,
    result: EmailDeliveryResult,
    actor_user_id: Optional[str] = None,
) -> None:
    """Safely record provider acceptance or failure in AuditLog without storing PII or tokens."""
    if result.status == "unconfigured" and not get_settings().is_production:
        return
    record_audit(
        db,
        action="email_accepted" if result.accepted else "email_delivery_failed",
        target_type="email",
        target_id=category,
        actor_user_id=actor_user_id,
        outcome="success" if result.accepted else "denied",
        details={
            "provider": result.provider,
            "status": result.status,
            "confirmation_state": result.confirmation_state,
            "provider_message_id": result.provider_message_id or "",
            "http_status": result.http_status,
            "attempts": result.attempts,
            "error_code": result.error_code,
        },
    )
    db.commit()
