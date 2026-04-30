#!/usr/bin/env python3
"""
email_sender.py
Sends the daily digest via Gmail SMTP using an app password.

Setup:
  1. Enable 2FA on your Google account
  2. Go to myaccount.google.com/apppasswords → generate a password for "Mail"
  3. Add to .env:
       GMAIL_ADDRESS=you@gmail.com
       GMAIL_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx
"""

import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

log = logging.getLogger(__name__)

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587


def send_digest(subject: str, body_text: str, body_html: str = "") -> bool:
    """
    Send the digest to GMAIL_ADDRESS (sends to yourself).
    Returns True on success, False on failure.
    """
    address  = os.environ.get("GMAIL_ADDRESS", "")
    password = os.environ.get("GMAIL_APP_PASSWORD", "")

    if not address or not password:
        log.error("GMAIL_ADDRESS or GMAIL_APP_PASSWORD not set in .env")
        return False

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = address
    msg["To"]      = address

    msg.attach(MIMEText(body_text, "plain"))
    if body_html:
        msg.attach(MIMEText(body_html, "html"))

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.login(address, password)
            server.sendmail(address, address, msg.as_string())
        log.info(f"Digest sent to {address}")
        return True
    except smtplib.SMTPAuthenticationError:
        log.error("Gmail authentication failed — check GMAIL_APP_PASSWORD in .env")
        return False
    except Exception as e:
        log.error(f"Email send failed: {e}")
        return False
