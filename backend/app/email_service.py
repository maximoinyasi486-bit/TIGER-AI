"""SMTP delivery for account verification messages. Credentials come only from env."""
from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage


class EmailDeliveryUnavailable(RuntimeError):
    pass


class EmailDeliveryError(RuntimeError):
    pass


def send_verification_email(recipient: str, confirmation_url: str) -> None:
    host = os.getenv("TIGER_AI_SMTP_HOST", "").strip()
    sender = os.getenv("TIGER_AI_SMTP_FROM", "").strip()
    if not host or not sender:
        raise EmailDeliveryUnavailable("SMTP is not configured")
    try:
        port = int(os.getenv("TIGER_AI_SMTP_PORT", "587"))
        timeout = float(os.getenv("TIGER_AI_SMTP_TIMEOUT_SECONDS", "10"))
        username = os.getenv("TIGER_AI_SMTP_USERNAME", "")
        password = os.getenv("TIGER_AI_SMTP_PASSWORD", "")
        use_ssl = os.getenv("TIGER_AI_SMTP_USE_SSL", "").lower() in {"1", "true", "yes"} or port == 465
        use_starttls = os.getenv("TIGER_AI_SMTP_STARTTLS", "true" if port == 587 else "false").lower() in {"1", "true", "yes"}
        if not 1 <= port <= 65535 or not 1 <= timeout <= 30 or (use_ssl and use_starttls):
            raise ValueError("invalid SMTP settings")
        message = EmailMessage()
        message["Subject"] = "Verify your TIGER AI email"
        message["From"] = sender
        message["To"] = recipient
        message.set_content(
            "Confirm your email address for TIGER AI. This link expires shortly and can be used once.\n\n"
            + confirmation_url
            + "\n\nIf you did not request this message, you can ignore it."
        )
        context = ssl.create_default_context()
        if use_ssl:
            with smtplib.SMTP_SSL(host, port, timeout=timeout, context=context) as client:
                if username:
                    client.login(username, password)
                client.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=timeout) as client:
                client.ehlo()
                if use_starttls:
                    client.starttls(context=context)
                    client.ehlo()
                if username:
                    client.login(username, password)
                client.send_message(message)
    except EmailDeliveryUnavailable:
        raise
    except Exception as error:
        # Never include the SMTP exception: providers may echo credentials or message data.
        raise EmailDeliveryError("SMTP delivery failed") from error
