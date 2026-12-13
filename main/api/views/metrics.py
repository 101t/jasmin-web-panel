import hmac
from datetime import timedelta

from django.conf import settings
from django.db.models import Count
from django.http import Http404, HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from main.core.models import SubmitLog
from main.core.tasks.monitoring import connector_is_healthy


def _label(value):
    return str(value).replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')


def render_metrics(submit_counts, connectors):
    """Prometheus text format; ``connectors`` is None when jcli could not be reached."""
    lines = ['# HELP jasmin_gateway_up 1 when the panel can reach Jasmin jcli.', '# TYPE jasmin_gateway_up gauge',
             'jasmin_gateway_up %d' % (connectors is not None),
             '# HELP jasmin_submit_messages_24h Messages in the submit log over the last 24 hours, by status.',
             '# TYPE jasmin_submit_messages_24h gauge']
    lines += ['jasmin_submit_messages_24h{status="%s"} %d' % (_label(s), n) for s, n in submit_counts]
    lines += ['# HELP jasmin_connector_started 1 when the SMPP client connector is started.',
              '# TYPE jasmin_connector_started gauge']
    lines += ['jasmin_connector_started{cid="%s"} %d' % (_label(c['cid']), c['status'] == 'started')
              for c in connectors or []]
    lines += ['# HELP jasmin_connector_healthy 0 when a started SMPP client connector is not bound.',
              '# TYPE jasmin_connector_healthy gauge']
    lines += ['jasmin_connector_healthy{cid="%s"} %d' % (_label(c['cid']), connector_is_healthy(c))
              for c in connectors or []]
    return '\n'.join(lines) + '\n'


@require_GET
def metrics(request):
    """Prometheus scrape endpoint, enabled by METRICS_TOKEN (sent as ``Authorization: Bearer <token>``)."""
    if not settings.METRICS_TOKEN:
        raise Http404
    if not hmac.compare_digest(request.headers.get('Authorization', ''), 'Bearer %s' % settings.METRICS_TOKEN):
        return HttpResponse('Unauthorized\n', status=401, content_type='text/plain')
    submit_counts = SubmitLog.objects.filter(created_at__gte=timezone.now() - timedelta(hours=24)) \
        .values_list('status').annotate(n=Count('id')).order_by('status')
    from main.core.smpp import SMPPCCM
    try:
        with SMPPCCM() as smppccm:
            connectors = smppccm.get_connector_list()
    except Exception:
        connectors = None
    return HttpResponse(render_metrics(submit_counts, connectors), content_type='text/plain; version=0.0.4')
