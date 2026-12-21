import logging

from django.db.models import F, Q
from django.utils import timezone

from config.celery import app
from main.core.models import Campaign, UsersModel

logger = logging.getLogger(__name__)
PROGRESS_EVERY = 50


@app.task
def dispatch_due_campaigns():
    for pk in Campaign.objects.filter(
            Q(scheduled_at__isnull=True) | Q(scheduled_at__lte=timezone.now()),
            status=Campaign.SCHEDULED).values_list('pk', flat=True):
        send_campaign.delay(pk)


@app.task
def send_campaign(pk):
    from main.web.helpers import send_http
    # Claim the campaign: only one worker run moves it from scheduled to sending.
    if not Campaign.objects.filter(pk=pk, status=Campaign.SCHEDULED).update(status=Campaign.SENDING):
        return
    campaign = Campaign.objects.filter(pk=pk, status=Campaign.SENDING).first()
    if campaign is None:
        return
    username = password = None
    if campaign.uid:
        user = UsersModel.objects.filter(uid=campaign.uid).first()
        if user and user.password:
            username, password = user.username, user.password
    sent = failed = 0
    last_error = ''
    for i, number in enumerate(campaign.recipient_list(), 1):
        status, text = send_http(campaign.source_addr, number, campaign.message, username, password)
        if status == 200:
            sent += 1
        else:
            failed += 1
            last_error = '%s: %s' % (number, text)
        if i % PROGRESS_EVERY == 0:
            Campaign.objects.filter(pk=pk).update(sent=F('sent') + sent, failed=F('failed') + failed)
            sent = failed = 0
            if not Campaign.objects.filter(pk=pk, status=Campaign.SENDING).exists():
                return
    Campaign.objects.filter(pk=pk).update(sent=F('sent') + sent, failed=F('failed') + failed)
    Campaign.objects.filter(pk=pk, status=Campaign.SENDING).update(status=Campaign.DONE)
    if last_error:
        Campaign.objects.filter(pk=pk).update(last_error=last_error[:1000])
