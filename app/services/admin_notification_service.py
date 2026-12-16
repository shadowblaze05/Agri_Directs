from flask import current_app

from .email_delivery_service import send_email


def send_notification_email(recipients, subject, body):
    """Send a non-critical account notification without interrupting its workflow."""
    recipients = list(dict.fromkeys(
        recipient.strip() for recipient in recipients
        if isinstance(recipient, str) and recipient.strip()
    ))
    if not recipients:
        current_app.logger.error(
            "Notification email was not sent: no recipient email is configured."
        )
        return False
    return send_email(recipients, subject, body)


def notify_superadmin(subject, body):
    """Send administrator reports only to the configured official address."""
    official_email = str(
        current_app.config.get("AGRI_DIRECT_OFFICIAL_EMAIL") or ""
    ).strip()
    if not official_email:
        current_app.logger.error(
            "Super-admin notification was not sent: no official email is configured."
        )
        return False
    return send_notification_email([official_email], subject, body)
