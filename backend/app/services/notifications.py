"""Alert notifications: e-mail via Resend when configured, always logged + pushed over WS."""
from __future__ import annotations

import logging

import httpx

from ..config import get_settings

log = logging.getLogger("assay.notify")


def send_email(to: str, subject: str, html: str) -> bool:
    s = get_settings()
    if not s.resend_api_key:
        log.info("E-mail (not sent, RESEND_API_KEY unset) to %s: %s", to, subject)
        return False
    try:
        r = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {s.resend_api_key}"},
            json={"from": s.email_from, "to": [to], "subject": subject, "html": html},
            timeout=10,
        )
        r.raise_for_status()
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("Resend e-mail failed: %s", exc)
        return False
