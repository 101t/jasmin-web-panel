from datetime import datetime, time, timedelta

from django.conf import settings
from django.db.models import Count, Q
from django.db.models.functions import TruncDate, TruncMonth, TruncWeek, TruncYear
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from main.core.models import SubmitLog
from main.core.tools import is_read_only, require_get_ajax, staff_required
from main.core.utils import get_client_ip, is_online


def submit_counts():
    # Match the categories used by the submit log filters.
    return {
        'total': Count('id'),
        'success': Count('id', filter=Q(status__in=['ESME_ROK', 'ESME_RINVNUMDESTS'])),
        'failed': Count('id', filter=Q(status='ESME_RDELIVERYFAILURE')),
    }


def submit_timeline(grouping, now):
    today = timezone.localtime(now).date()
    if grouping == 'daily':
        periods = [today - timedelta(days=offset) for offset in range(29, -1, -1)]
        trunc, date_format = TruncDate, '%Y-%m-%d'
    elif grouping == 'weekly':
        monday = today - timedelta(days=today.weekday())
        periods = [monday - timedelta(weeks=offset) for offset in range(11, -1, -1)]
        trunc, date_format = TruncWeek, '%G-W%V'
    elif grouping == 'monthly':
        month_index = today.year * 12 + today.month - 1
        periods = [today.replace(year=index // 12, month=index % 12 + 1, day=1)
                   for index in range(month_index - 11, month_index + 1)]
        trunc, date_format = TruncMonth, '%Y-%m'
    else:
        periods = [today.replace(year=year, month=1, day=1) for year in range(today.year - 2, today.year + 1)]
        trunc, date_format = TruncYear, '%Y'

    start = timezone.make_aware(datetime.combine(periods[0], time.min))
    counts = (
        SubmitLog.objects.filter(created_at__gte=start, created_at__lte=now)
        .order_by().annotate(period=trunc('created_at')).values('period').annotate(**submit_counts())
    )
    by_period = {
        (row['period'].date() if isinstance(row['period'], datetime) else row['period']): row
        for row in counts
    }

    timeline = {'labels': [], 'success': [], 'failed': [], 'unknown': []}
    for period in periods:
        row = by_period.get(period, {})
        success = row.get('success', 0)
        failed = row.get('failed', 0)
        timeline['labels'].append(period.strftime(date_format))
        timeline['success'].append(success)
        timeline['failed'].append(failed)
        timeline['unknown'].append(row.get('total', 0) - success - failed)
    return timeline


@staff_required
def dashboard_view(request):
    stats = SubmitLog.objects.aggregate(**submit_counts())
    stats['unknown'] = stats['total'] - stats['success'] - stats['failed']

    return render(request, 'web/dashboard.html', {
        'ip_address': get_client_ip(request),
        'submit_stats': stats,
        'timeline': submit_timeline('daily', timezone.now()),
        'can_send': not is_read_only(request.user),
    })


@require_get_ajax
def global_manage(request):
    command = request.GET.get('s')
    if command == 'gw_state':
        status, message = is_online(host=settings.TELNET_HOST, port=settings.TELNET_PORT)
        return JsonResponse({'status': status, 'message': message})
    if command == 'submit_log_timeline':
        grouping = request.GET.get('grouping', 'daily')
        return JsonResponse({'status': 'success', **submit_timeline(grouping, timezone.now())})
    return JsonResponse({})
