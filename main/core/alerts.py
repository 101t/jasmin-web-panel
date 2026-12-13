import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


def send_alert(subject, text):
    """Log an operational alert and send it to ALERT_EMAILS and ALERT_WEBHOOK_URL when set."""
    logger.warning('%s: %s', subject, text)
    if settings.ALERT_EMAILS:
        from main.core.mailer import PyMail
        try:
            PyMail(subject, None, settings.ALERT_EMAILS, text).send()
        except Exception:
            logger.exception('Could not email the alert')
    if settings.ALERT_WEBHOOK_URL:
        # "text" is what Slack, Mattermost and Rocket.Chat incoming webhooks display.
        try:
            requests.post(settings.ALERT_WEBHOOK_URL, json={'text': '%s\n%s' % (subject, text), 'subject': subject},
                          timeout=10)
        except requests.RequestException:
            logger.exception('Could not post the alert to ALERT_WEBHOOK_URL')
