"""Periodic checks: SMPP connector health and SMS pumping (artificially inflated traffic)."""
import logging
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db.models import Count
from django.db.models.functions import Substr
from django.utils import timezone

from config.celery import app
from main.core.alerts import send_alert
from main.core.models import SubmitLog

logger = logging.getLogger(__name__)


def connector_is_healthy(connector):
    """A stopped connector is fine (someone stopped it); a started one must be bound to the SMSC."""
    return connector['status'] != 'started' or connector['session'].upper().startswith('BOUND')


@app.task
def check_connectors():
    """Alert when a started SMPP client connector loses its bind, and when it is back."""
    from main.core.smpp import SMPPCCM
    with SMPPCCM() as smppccm:
        connectors = smppccm.get_connector_list()
    for connector in connectors:
        healthy = connector_is_healthy(connector)
        key = 'connector_healthy:%s' % connector['cid']
        was_healthy = cache.get(key, True)
        cache.set(key, healthy, None)
        if was_healthy and not healthy:
            send_alert('SMPP connector %s is down' % connector['cid'],
                       'Connector %(cid)s is started but its session is %(session)s.' % connector)
        elif healthy and not was_healthy:
            send_alert('SMPP connector %s is back' % connector['cid'],
                       'Connector %(cid)s session: %(session)s.' % connector)


def find_spikes(now=None):
    """Users and destination prefixes sending far more than usual in the last window.

    Usual = the average per window over the 24 hours before it. A spike needs at least
    PUMPING_MIN_MESSAGES messages and PUMPING_SPIKE_FACTOR times the usual volume.
    """
    now = now or timezone.now()
    window = timedelta(minutes=settings.PUMPING_WINDOW_MINUTES)
    windows_per_day = max((timedelta(hours=24) - window) / window, 1)
    logs = SubmitLog.objects.annotate(prefix=Substr('destination_addr', 1, settings.PUMPING_PREFIX_LENGTH))
    recent = logs.filter(created_at__gte=now - window)
    before = logs.filter(created_at__gte=now - timedelta(hours=24), created_at__lt=now - window)
    spikes = []
    for field in ('uid', 'prefix'):
        usual = dict(before.values_list(field).annotate(n=Count('id')))
        for value, count in recent.values_list(field).annotate(n=Count('id')):
            average = usual.get(value, 0) / windows_per_day
            if count >= settings.PUMPING_MIN_MESSAGES and count > settings.PUMPING_SPIKE_FACTOR * max(average, 1):
                spikes.append({'kind': field, 'value': value, 'count': count, 'usual': round(average, 1)})
    return spikes


@app.task
def detect_sms_pumping():
    """Alert on traffic spikes; with PUMPING_AUTO_DISABLE, also disable the Jasmin user sending them."""
    for spike in find_spikes():
        # One alert per user or prefix per hour while the spike lasts.
        if not cache.add('pumping_alerted:%(kind)s:%(value)s' % spike, 1, 3600):
            continue
        action = ''
        if spike['kind'] == 'uid' and settings.PUMPING_AUTO_DISABLE:
            from main.core.smpp import Users
            try:
                with Users() as users:
                    users.disable(spike['value'])
                action = ' The user was disabled; enable it again from the Users page once checked.'
            except Exception as e:
                action = ' Disabling the user failed: %s' % e
        what = 'user %(value)s' % spike if spike['kind'] == 'uid' else 'destinations starting with %(value)s' % spike
        send_alert('Possible SMS pumping: %s' % what,
                   '%d messages in the last %d minutes, usually %s.%s' % (
                       spike['count'], settings.PUMPING_WINDOW_MINUTES, spike['usual'], action))
