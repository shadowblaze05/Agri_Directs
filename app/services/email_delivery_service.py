import smtplib
from email.utils import parseaddr

import requests
from flask import current_app
from flask_mail import Message

from ..extensions import mail


def send_email(recipients, subject, body):
    """Deliver email through Mailjet when configured, otherwise use SMTP."""
    app = current_app._get_current_object()
    if app.config.get("MAIL_SUPPRESS_SEND", True):
        app.logger.warning("Email delivery is suppressed; configure Mailjet or SMTP.")
        return False

    sender = (
        app.config.get("MAIL_DEFAULT_SENDER")
        or app.config.get("AGRI_DIRECT_OFFICIAL_EMAIL")
        or app.config.get("MAIL_USERNAME")
    )
    if not sender:
        app.logger.error("Email delivery failed because no sender is configured.")
        return False

    mailjet_api_key = app.config.get("MAILJET_API_KEY")
    mailjet_api_secret = app.config.get("MAILJET_API_SECRET")
    if mailjet_api_key or mailjet_api_secret:
        if not mailjet_api_key or not mailjet_api_secret:
            app.logger.error("Mailjet email delivery is incompletely configured.")
            return False
        sender_name, sender_email = parseaddr(sender)
        if not sender_email:
            app.logger.error("Mailjet email delivery failed because the sender is invalid.")
            return False
        messages = [
            {
                "From": {
                    "Email": sender_email,
                    "Name": sender_name or "Agri-Direct",
                },
                "To": [{"Email": recipient}],
                "Subject": subject,
                "TextPart": body,
            }
            for recipient in recipients
        ]
        try:
            response = requests.post(
                "https://api.mailjet.com/v3.1/send",
                auth=(mailjet_api_key, mailjet_api_secret),
                json={"Messages": messages},
                timeout=(3.05, 8),
            )
            response.raise_for_status()
            result = response.json()
        except requests.RequestException as error:
            status_code = (
                error.response.status_code
                if error.response is not None
                else None
            )
            app.logger.error(
                "Mailjet email delivery failed (%s, HTTP %s).",
                type(error).__name__,
                status_code,
            )
            return False
        except ValueError as error:
            app.logger.error(
                "Mailjet email delivery returned invalid JSON (%s).",
                type(error).__name__,
            )
            return False
        results = result.get("Messages") if isinstance(result, dict) else None
        if (
            not isinstance(results, list)
            or len(results) != len(messages)
            or any(
                not isinstance(message_result, dict)
                or message_result.get("Status") != "success"
                for message_result in results
            )
        ):
            app.logger.error("Mailjet did not accept all requested emails.")
            return False
        return True

    message = Message(
        subject=subject,
        recipients=recipients,
        body=body,
        sender=sender,
    )
    try:
        mail.send(message)
    except (smtplib.SMTPException, OSError) as error:
        app.logger.error("SMTP email delivery failed (%s).", type(error).__name__)
        return False
    return True
