"""Function tools (our own Python functions that agents can call)."""
import smtplib
from email.message import EmailMessage

from agents import function_tool

from config import SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD


def email_is_configured() -> bool:
    return bool(SMTP_HOST and SMTP_USER and SMTP_PASSWORD)


@function_tool
def send_email(to: str, subject: str, body: str) -> str:
    """Send the research report by email.

    Args:
        to: The recipient email address.
        subject: The email subject line.
        body: The full email text.
    """
    if not email_is_configured():
        return "EMAIL NOT CONFIGURED: the email was NOT sent. Treat it as a preview only (sent=false)."

    msg = EmailMessage()
    msg["From"] = SMTP_USER
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20) as server:
        server.starttls()
        server.login(SMTP_USER, SMTP_PASSWORD)
        server.send_message(msg)
    return f"Email sent to {to}."