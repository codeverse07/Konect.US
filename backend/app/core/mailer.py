import smtplib
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from html import escape
from typing import Optional

import httpx

from app.core.config import get_settings


def _build_mime_message(
    *,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: Optional[str],
    from_email: str,
    from_name: str = "Konect.US",
) -> EmailMessage:
    domain = from_email.split("@")[-1] if "@" in from_email else "konect.us"
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((from_name, from_email))
    msg["To"] = to_email
    msg["Reply-To"] = formataddr((from_name, from_email))
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=domain)
    msg["X-Entity-Ref-ID"] = make_msgid(domain=domain).strip("<>")

    msg.set_content(text_body, subtype="plain", charset="utf-8")
    if html_body:
        msg.add_alternative(html_body, subtype="html", charset="utf-8")
    return msg


def render_transactional_html(
    *,
    greeting: str,
    intro: str,
    action_label: str,
    action_url: str,
    code_label: str,
    code_value: str,
    footer_note: str,
) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:24px;background-color:#f6f3ef;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#181412;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:540px;margin:0 auto;background:#ffffff;border-radius:16px;border:1px solid #eadfd6;overflow:hidden;">
    <tr>
      <td style="padding:24px 28px;border-bottom:1px solid #f0e6de;">
        <span style="font-size:18px;font-weight:700;color:#c2410c;">Konect.US</span>
      </td>
    </tr>
    <tr>
      <td style="padding:28px;">
        <p style="margin:0 0 14px;font-size:15px;font-weight:600;">{escape(greeting)}</p>
        <p style="margin:0 0 22px;font-size:14px;line-height:1.6;color:#4a3f39;">{escape(intro)}</p>
        <p style="margin:0 0 22px;">
          <a href="{escape(action_url)}" style="display:inline-block;padding:12px 22px;background-color:#ea580c;color:#ffffff;text-decoration:none;border-radius:999px;font-size:14px;font-weight:600;">
            {escape(action_label)}
          </a>
        </p>
        <p style="margin:0 0 8px;font-size:12px;color:#6b5c54;">{escape(code_label)}</p>
        <div style="padding:12px 14px;background:#faf5f0;border:1px solid #eadfd6;border-radius:10px;font-family:monospace;font-size:13px;word-break:break-all;color:#181412;">
          {escape(code_value)}
        </div>
        <p style="margin:22px 0 0;font-size:12px;line-height:1.5;color:#6b5c54;">{escape(footer_note)}</p>
      </td>
    </tr>
  </table>
</body>
</html>"""


def send_transactional_email(
    to_email: str,
    subject: str,
    body: str,
    html_body: Optional[str] = None,
) -> bool:
    """
    Sends transactional email via Resend API (if RESEND_API_KEY is configured)
    or SMTP (with full RFC-5322 Date, Message-ID, formatted From, and multipart text+HTML).
    """
    s = get_settings()

    if getattr(s, "RESEND_API_KEY", ""):
        payload = {
            "from": f"Konect.US <{s.SMTP_FROM}>",
            "to": [to_email],
            "subject": subject,
            "text": body,
        }
        if html_body:
            payload["html"] = html_body
        resp = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {s.RESEND_API_KEY}", "Content-Type": "application/json"},
            json=payload,
            timeout=15,
        )
        resp.raise_for_status()
        return True

    if not s.SMTP_HOST:
        return False

    from_addr = s.SMTP_FROM or s.SMTP_USER
    msg = _build_mime_message(
        to_email=to_email,
        subject=subject,
        text_body=body,
        html_body=html_body,
        from_email=from_addr,
    )

    if s.SMTP_PORT == 465:
        with smtplib.SMTP_SSL(s.SMTP_HOST, s.SMTP_PORT, timeout=15) as server:
            if s.SMTP_USER and s.SMTP_PASSWORD:
                server.login(s.SMTP_USER, s.SMTP_PASSWORD)
            server.send_message(msg)
    else:
        with smtplib.SMTP(s.SMTP_HOST, s.SMTP_PORT, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            if s.SMTP_USER and s.SMTP_PASSWORD:
                server.login(s.SMTP_USER, s.SMTP_PASSWORD)
            server.send_message(msg)
    return True
