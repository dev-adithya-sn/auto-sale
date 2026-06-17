"""Transactional email delivery.

Pluggable sender that supports several providers via the EMAIL_PROVIDER config
value. Defaults to "console", which just logs the message so the app works
end-to-end in development without any credentials configured.

Providers:
  - console  : print the email to stdout (default, no setup)
  - smtp     : send via SMTP using the stdlib (smtplib) — no extra dependency
  - resend   : send via the Resend HTTP API (uses requests)
  - sendgrid : send via the SendGrid HTTP API (uses requests)
"""

import smtplib
import ssl
from email.message import EmailMessage

import requests

from backend.config import (
    EMAIL_PROVIDER,
    DEFAULT_FROM_EMAIL,
    RESEND_API_KEY,
    SENDGRID_API_KEY,
    SMTP_HOST,
    SMTP_PORT,
    SMTP_USERNAME,
    SMTP_PASSWORD,
    SMTP_USE_TLS,
)


def send_email(to_email, subject, body, from_email=None):
    """Send a plain-text email.

    Returns a dict like {"sent": True, "provider": "..."} on success or
    {"sent": False, "error": "..."} on failure. Never raises.
    """
    to_email = (to_email or "").strip()
    if not to_email:
        return {"sent": False, "error": "no recipient email"}

    from_addr = (from_email or DEFAULT_FROM_EMAIL).strip()
    provider = (EMAIL_PROVIDER or "console").lower()

    try:
        if provider == "resend":
            return _send_resend(to_email, subject, body, from_addr)
        if provider == "sendgrid":
            return _send_sendgrid(to_email, subject, body, from_addr)
        if provider == "smtp":
            return _send_smtp(to_email, subject, body, from_addr)
        return _send_console(to_email, subject, body, from_addr)
    except Exception as exc:  # never let a delivery error break the pipeline
        return {"sent": False, "error": str(exc), "provider": provider}


def _send_console(to_email, subject, body, from_addr):
    print(
        "\n===== EMAIL (console provider) =====\n"
        f"From:    {from_addr}\n"
        f"To:      {to_email}\n"
        f"Subject: {subject}\n"
        "------------------------------------\n"
        f"{body}\n"
        "====================================\n"
    )
    return {"sent": True, "provider": "console"}


def _send_smtp(to_email, subject, body, from_addr):
    if not SMTP_HOST:
        return {"sent": False, "error": "SMTP_HOST not configured", "provider": "smtp"}

    msg = EmailMessage()
    msg["From"] = from_addr
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as server:
        if SMTP_USE_TLS:
            server.starttls(context=ssl.create_default_context())
        if SMTP_USERNAME:
            server.login(SMTP_USERNAME, SMTP_PASSWORD)
        server.send_message(msg)

    return {"sent": True, "provider": "smtp"}


def _send_resend(to_email, subject, body, from_addr):
    if not RESEND_API_KEY:
        return {"sent": False, "error": "RESEND_API_KEY not configured", "provider": "resend"}

    resp = requests.post(
        "https://api.resend.com/emails",
        headers={
            "Authorization": f"Bearer {RESEND_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "from": from_addr,
            "to": [to_email],
            "subject": subject,
            "text": body,
        },
        timeout=30,
    )
    if resp.status_code >= 400:
        return {"sent": False, "error": f"resend {resp.status_code}: {resp.text}", "provider": "resend"}
    return {"sent": True, "provider": "resend", "id": resp.json().get("id")}


def _send_sendgrid(to_email, subject, body, from_addr):
    if not SENDGRID_API_KEY:
        return {"sent": False, "error": "SENDGRID_API_KEY not configured", "provider": "sendgrid"}

    resp = requests.post(
        "https://api.sendgrid.com/v3/mail/send",
        headers={
            "Authorization": f"Bearer {SENDGRID_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "personalizations": [{"to": [{"email": to_email}]}],
            "from": {"email": from_addr},
            "subject": subject,
            "content": [{"type": "text/plain", "value": body}],
        },
        timeout=30,
    )
    if resp.status_code >= 400:
        return {"sent": False, "error": f"sendgrid {resp.status_code}: {resp.text}", "provider": "sendgrid"}
    return {"sent": True, "provider": "sendgrid"}
