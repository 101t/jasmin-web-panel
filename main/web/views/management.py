from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from rest_framework.exceptions import APIException

from main.core.models import Campaign, ConfigSnapshot
from main.core.smpp.snapshot import Snapshots, prepare_snapshot, restore_snapshot
from main.core.tools import is_read_only, staff_required
from main.core.utils import paginate
from main.web.forms import CampaignForm, ConfigSnapshotForm


def require_access(request, model, action=None):
    name = model._meta.model_name
    if not (request.user.has_perm(f'core.view_{name}') or request.user.has_perm(f'core.change_{name}')):
        raise PermissionDenied
    if action and (is_read_only(request.user) or not request.user.has_perm(f'core.{action}_{name}')):
        raise PermissionDenied


def list_page(query, request):
    page = paginate(query, per_page=25, page=request.GET.get('page'))
    return {
        'page_obj': page,
        'page_range': page.paginator.get_elided_page_range(page.number, on_each_side=2, on_ends=1),
    }


@staff_required
@require_http_methods(['GET', 'HEAD'])
def campaign_list(request):
    require_access(request, Campaign)
    search = request.GET.get('search', '').strip()
    status = request.GET.get('status', '')
    campaigns = Campaign.objects.select_related('created_by').order_by('-created', '-pk')
    if search:
        campaigns = campaigns.filter(Q(name__icontains=search) | Q(uid__icontains=search) | Q(source_addr__icontains=search))
    if status in dict(Campaign.STATUSES):
        campaigns = campaigns.filter(status=status)
    return render(request, 'web/management/campaign_list.html', {
        **list_page(campaigns, request),
        'search': search,
        'status': status,
        'statuses': Campaign.STATUSES,
        'read_only': is_read_only(request.user),
    })


@staff_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def campaign_detail(request, pk):
    require_access(request, Campaign)
    campaign = get_object_or_404(Campaign, pk=pk)
    cancellable = (Campaign.SCHEDULED, Campaign.SENDING)
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'cancel':
            require_access(request, Campaign, 'change')
            changed = Campaign.objects.filter(pk=pk, status__in=cancellable).update(
                status=Campaign.CANCELLED, modified=timezone.now(),
            )
            if changed:
                messages.success(request, _('Campaign cancelled.'))
            else:
                messages.warning(request, _('This campaign has already finished or been cancelled.'))
        elif action == 'delete':
            require_access(request, Campaign, 'delete')
            if campaign.status in (Campaign.DONE, Campaign.CANCELLED):
                campaign.delete()
                messages.success(request, _('Campaign deleted.'))
                return redirect('web:campaign_list')
            messages.error(request, _('Cancel the campaign or wait for it to finish before deleting it.'))
        else:
            raise PermissionDenied
        return redirect('web:campaign_detail', pk=pk)
    return render(request, 'web/management/campaign_detail.html', {
        'campaign': campaign,
        'recipient_count': len(campaign.recipient_list()),
        'scheduled': campaign.status == Campaign.SCHEDULED,
        'cancellable': campaign.status in cancellable,
        'read_only': is_read_only(request.user),
    })


@staff_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def campaign_form(request, pk=None):
    require_access(request, Campaign, 'change' if pk is not None else 'add')
    campaign = get_object_or_404(Campaign, pk=pk) if pk is not None else None
    if campaign and campaign.status != Campaign.SCHEDULED:
        messages.warning(request, _('Only scheduled campaigns can be edited.'))
        return redirect('web:campaign_detail', pk=pk)

    form = CampaignForm(request.POST if request.method == 'POST' else None, instance=campaign)
    if request.method == 'POST' and form.is_valid():
        if campaign:
            changed = Campaign.objects.filter(pk=pk, status=Campaign.SCHEDULED).update(
                **form.cleaned_data, modified=timezone.now(),
            )
            if changed:
                messages.success(request, _('Campaign updated.'))
            else:
                messages.warning(request, _('The campaign changed status before the update could be saved.'))
        else:
            campaign = form.save(commit=False)
            campaign.created_by = request.user
            campaign.save()
            messages.success(request, _('Campaign queued.'))
        return redirect('web:campaign_detail', pk=campaign.pk)
    return render(request, 'web/management/form.html', {
        'form': form,
        'title': _('Edit campaign') if campaign else _('New campaign'),
        'submit_label': _('Save changes') if campaign else _('Queue campaign'),
        'back_url': 'web:campaign_list',
        'scheduled_timezone': timezone.get_current_timezone_name(),
    })


@staff_required
@require_http_methods(['GET', 'HEAD'])
def snapshot_list(request):
    require_access(request, ConfigSnapshot)
    search = request.GET.get('search', '').strip()
    snapshots = ConfigSnapshot.objects.defer('data').select_related('created_by').order_by('-created', '-pk')
    if search:
        snapshots = snapshots.filter(Q(name__icontains=search) | Q(note__icontains=search))
    return render(request, 'web/management/snapshot_list.html', {
        **list_page(snapshots, request),
        'search': search,
        'read_only': is_read_only(request.user),
    })


@never_cache
@staff_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def snapshot_detail(request, pk):
    require_access(request, ConfigSnapshot)
    snapshot = get_object_or_404(ConfigSnapshot, pk=pk)
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'delete':
            require_access(request, ConfigSnapshot, 'delete')
            snapshot.delete()
            messages.success(request, _('Snapshot deleted from the panel.'))
            return redirect('web:snapshot_list')
        if action != 'restore':
            raise PermissionDenied
        require_access(request, ConfigSnapshot, 'change')
        try:
            backup = restore_snapshot(snapshot, request.user)
        except APIException as exc:
            messages.error(request, _('Restore failed: %s') % exc)
        else:
            messages.success(request, _('Snapshot restored. The previous configuration is saved as %s.') % backup.name)
        return redirect('web:snapshot_detail', pk=pk)

    if request.GET.get('confirm') == 'delete':
        require_access(request, ConfigSnapshot, 'delete')
        return render(request, 'web/management/snapshot_delete.html', {'snapshot': snapshot})

    previous = ConfigSnapshot.objects.filter(
        Q(created__lt=snapshot.created) | Q(created=snapshot.created, pk__lt=snapshot.pk),
    ).order_by('-created', '-pk').first()
    context = {'snapshot': snapshot, 'previous': previous, 'read_only': is_read_only(request.user)}
    if previous:
        context['previous_diff'] = ConfigSnapshot.diff(previous.listings(), snapshot.listings(), previous.name, snapshot.name)
    if request.method == 'GET' and request.GET.get('compare') == 'live':
        try:
            with Snapshots() as connection:
                live = connection.capture()
        except APIException as exc:
            context['live_error'] = _('Could not read the live configuration: %s') % exc
        else:
            context.update(live_compared=True, live_diff=ConfigSnapshot.diff(live, snapshot.listings(), 'live', snapshot.name))
    return render(request, 'web/management/snapshot_detail.html', context)


@staff_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def snapshot_form(request, pk=None):
    require_access(request, ConfigSnapshot, 'change' if pk is not None else 'add')
    snapshot = get_object_or_404(ConfigSnapshot, pk=pk) if pk is not None else None
    form = ConfigSnapshotForm(request.POST if request.method == 'POST' else None, instance=snapshot)
    if request.method == 'POST' and form.is_valid():
        record = form.save(commit=False)
        if snapshot:
            record.save(update_fields=['note', 'modified'])
            messages.success(request, _('Snapshot note updated.'))
            return redirect('web:snapshot_detail', pk=pk)
        record.created_by = request.user
        try:
            with Snapshots() as connection:
                prepare_snapshot(connection, record)
        except APIException as exc:
            form.add_error(None, _('Could not save the configuration from Jasmin: %s') % exc)
        else:
            record.save()
            messages.success(request, _('Configuration snapshot saved.'))
            return redirect('web:snapshot_detail', pk=record.pk)
    return render(request, 'web/management/form.html', {
        'form': form,
        'title': _('Edit snapshot note') if snapshot else _('Take a configuration snapshot'),
        'submit_label': _('Save changes') if snapshot else _('Take snapshot'),
        'back_url': 'web:snapshot_list',
    })
