"""Two-factor sign-in, roles, API tokens, headers, and the Jasmin features: route simulator,
config snapshots, campaigns, connector health, SMS pumping detection and metrics."""
from base64 import b64encode
from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace
import re

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token as LegacyToken

from main.core.exceptions import JasminError
from main.core.models import APIToken, Campaign, ConfigSnapshot, SubmitLog
from main.core.models.campaign import parse_recipients
from main.core.smpp.simulate import filter_matches, simulate
from main.core.smpp.snapshot import Snapshots
from main.core.tasks import campaigns as campaign_tasks
from main.core.tasks import monitoring
from main.users import totp

User = get_user_model()
AJAX = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
PASSWORD = 'StrongPassword123!'


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


@pytest.fixture
def admin_user(db):
    return User.objects.create_superuser(username='boss', email='boss@example.com', password=PASSWORD)


@pytest.fixture
def viewer(db):
    user = User.objects.create_user(username='viewer', email='viewer@example.com', password=PASSWORD,
                                    is_staff=True, is_active=True)
    user.groups.add(Group.objects.get(name='Viewer'))  # created by the users migration
    return user


# --- two-factor sign-in ---

def test_totp_matches_rfc6238_vector():
    secret = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'  # base32 of "12345678901234567890"
    assert totp.code_at(secret, 59 // 30) == '287082'  # RFC 6238: 94287082 at T=59, last 6 digits
    assert totp.verify(secret, '287082', now=59) == 1
    assert totp.verify(secret, '287082', now=59 + 30) == 1  # one step of clock drift
    assert totp.verify(secret, '287082', now=59 + 90) is None
    assert totp.verify(secret, '', now=59) is None


@pytest.mark.django_db
class TestTwoFactorSignIn:
    def test_code_required_and_single_use(self, client, admin_user):
        admin_user.totp_secret = totp.new_secret()
        admin_user.save()
        url = reverse('users:signin_view')
        assert client.post(url, {'username': 'boss', 'password': PASSWORD}).status_code == 200
        code = totp.code_at(admin_user.totp_secret, int(timezone.now().timestamp()) // 30)
        assert client.post(url, {'username': 'boss', 'password': PASSWORD, 'otp': code}).status_code == 302
        client.logout()
        # A code that was already used is refused (replay).
        assert client.post(url, {'username': 'boss', 'password': PASSWORD, 'otp': code}).status_code == 200

    def test_enable_from_settings(self, client, admin_user):
        client.force_login(admin_user)
        url = reverse('users:settings_view')
        client.post(url, {'action': 'totp_setup'})
        secret = client.session['totp_pending']
        client.post(url, {'action': 'totp_enable', 'otp': '000000' if totp.verify(secret, '000000') is None else 'x'})
        admin_user.refresh_from_db()
        assert admin_user.totp_secret == ''
        client.post(url, {'action': 'totp_enable', 'otp': totp.code_at(secret, int(timezone.now().timestamp()) // 30)})
        admin_user.refresh_from_db()
        assert admin_user.totp_secret == secret


# --- roles, tokens, headers ---

@pytest.mark.django_db
class TestRolesAndTokens:
    def test_viewer_cannot_change_gateway_objects(self, client, viewer):
        client.force_login(viewer)
        response = client.post(reverse('web:groups_view_manage'), {'s': 'add', 'gid': 'g9'}, **AJAX)
        assert response.status_code == 403
        assert client.post(reverse('web:send_message_view'), {'dst_addr': '123'}).status_code == 403

    def test_viewer_can_still_read(self, client, viewer, monkeypatch):
        class FakeGroups:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def list(self):
                return {'groups': []}
        monkeypatch.setattr('main.web.views.content.groups.Groups', FakeGroups)
        client.force_login(viewer)
        assert client.post(reverse('web:groups_view_manage'), {'s': 'list'}, **AJAX).status_code == 200

    def test_api_token_authenticates_and_viewer_is_read_only(self, client, viewer):
        token = APIToken.rotate(viewer)
        response = client.post(reverse('api:groups_list'), {'gid': 'g9'}, HTTP_AUTHORIZATION='Token %s' % token)
        assert response.status_code == 403  # authenticated (not 401), but read-only
        bad = client.post(reverse('api:groups_list'), {'gid': 'g9'}, HTTP_AUTHORIZATION='Token wrong')
        assert bad.status_code == 401 and 'Invalid token' in bad.content.decode()

    def test_token_created_rotated_and_revoked_from_settings(self, client, admin_user, viewer):
        client.force_login(admin_user)
        settings_url = reverse('users:settings_view')
        api_url = reverse('api:api_root')
        api = Client()
        other_key = APIToken.rotate(viewer)
        assert client.get(settings_url, {'action': 'token_create'}).status_code == 200
        assert client.post(settings_url, {'action': 'token_create', 'current_password': 'wrong'}).status_code == 302
        assert not APIToken.objects.filter(user=admin_user).exists()

        def rotate():
            response = client.post(settings_url, {'action': 'token_create', 'current_password': PASSWORD})
            assert 'no-store' in response['Cache-Control']
            return re.search(r'id="new-api-key">([0-9a-f]{64})</code>', response.content.decode()).group(1)

        issued = rotate()
        token = APIToken.objects.get(user=admin_user)
        assert token.digest == APIToken.hash_key(issued) != issued
        assert issued not in client.get(settings_url).content.decode()
        assert client.get(reverse('admin:core_apitoken_changelist')).status_code == 200
        assert issued not in client.get(reverse('admin:core_apitoken_changelist')).content.decode()
        assert api.get(api_url, HTTP_AUTHORIZATION=f'Token {issued}').status_code == 200
        assert api.get(api_url, HTTP_AUTHORIZATION=f'Token {token.digest}').status_code == 401

        replacement = rotate()
        assert issued != replacement
        assert api.get(api_url, HTTP_AUTHORIZATION=f'Token {issued}').status_code == 401
        assert api.get(api_url, HTTP_AUTHORIZATION=f'Token {replacement}').status_code == 200
        assert client.get(settings_url, {'action': 'token_revoke'}).status_code == 200
        assert APIToken.objects.filter(user=admin_user).exists()
        client.post(settings_url, {'action': 'token_revoke', 'user': viewer.pk})
        assert api.get(api_url, HTTP_AUTHORIZATION=f'Token {replacement}').status_code == 401
        assert api.get(api_url, HTTP_AUTHORIZATION=f'Token {other_key}').status_code == 200
        viewer_token = APIToken.objects.get(user=viewer)
        admin_delete = reverse('admin:core_apitoken_delete', args=[viewer_token.pk])
        assert client.post(admin_delete, {'post': 'yes'}).status_code == 302
        assert api.get(api_url, HTTP_AUTHORIZATION=f'Token {other_key}').status_code == 401

    def test_token_changes_require_csrf(self, admin_user):
        client = Client(enforce_csrf_checks=True)
        client.force_login(admin_user)
        settings_url = reverse('users:settings_view')
        assert client.post(settings_url, {'action': 'token_create', 'current_password': PASSWORD}).status_code == 403
        APIToken.rotate(admin_user)
        assert client.post(settings_url, {'action': 'token_revoke'}).status_code == 403
        assert APIToken.objects.filter(user=admin_user).exists()

    def test_two_factor_is_required_at_issue_and_cannot_be_bypassed_with_basic_auth(self, client, admin_user):
        admin_user.totp_secret = totp.new_secret()
        admin_user.save(update_fields=['totp_secret'])
        api_url = reverse('api:api_root')
        basic = b64encode(f'{admin_user.username}:{PASSWORD}'.encode()).decode()
        assert client.get(api_url, HTTP_AUTHORIZATION=f'Basic {basic}').status_code == 401

        client.force_login(admin_user)
        settings_url = reverse('users:settings_view')
        form = {'action': 'token_create', 'current_password': PASSWORD}
        assert client.post(settings_url, form).status_code == 302
        assert not APIToken.objects.filter(user=admin_user).exists()

        code = totp.code_at(admin_user.totp_secret, int(timezone.now().timestamp()) // 30)
        response = client.post(settings_url, {**form, 'otp': code})
        assert response.status_code == 200
        digest = APIToken.objects.get(user=admin_user).digest
        assert client.post(settings_url, {**form, 'otp': code}).status_code == 302
        assert APIToken.objects.get(user=admin_user).digest == digest

    def test_legacy_key_migration_preserves_client_access_and_removes_plaintext(self, client, admin_user):
        legacy = LegacyToken.objects.create(user=admin_user)
        migration = import_module('main.core.migrations.0008_api_token')
        migration.migrate_api_tokens(apps, SimpleNamespace(connection=connection))
        token = APIToken.objects.get(user=admin_user)
        assert token.created == legacy.created
        assert token.digest == APIToken.hash_key(legacy.key)
        assert not LegacyToken.objects.filter(user=admin_user).exists()
        assert client.get(reverse('api:api_root'), HTTP_AUTHORIZATION=f'Token {legacy.key}').status_code == 200

    def test_content_security_policy_header(self, client):
        assert "frame-ancestors 'none'" in client.get(reverse('users:signin_view'))['Content-Security-Policy']


# --- route simulator ---

ROUTES = [
    {'order': '0', 'type': 'DefaultRoute', 'connectors': ['smppc(default)'], 'filters': []},
    {'order': '10', 'type': 'StaticMTRoute', 'connectors': ['smppc(fr)'], 'filters': [r'<DA (dst_addr=^\+33\d+)>']},
    {'order': '20', 'type': 'StaticMTRoute', 'connectors': ['smppc(vip)'], 'filters': ['<U (uid=vip)>', '<T>']},
    {'order': '30', 'type': 'StaticMTRoute', 'connectors': ['smppc(x)'], 'filters': ['<TI (00:00,01:00)>']},
]


def test_filter_matching():
    message = {'uid': 'u1', 'gid': 'g1', 'destination_addr': '+33612', 'short_message': 'hello, world', 'tags': ['21']}
    assert filter_matches('<U (uid=u1)>', message) is True
    assert filter_matches('<UserFilter (uid=u2)>', message) is False
    assert filter_matches('<G (gid=g1)>', message) is True
    assert filter_matches('<SM (msg=^hello, w)>', message) is True
    assert filter_matches('<TG (tag=21)>', message) is True
    assert filter_matches('<Ev (pyCode=...)>', message) is None


def test_simulate_takes_first_match_by_order_and_flags_unknown():
    result = simulate(ROUTES, {'uid': 'u1', 'destination_addr': '+33612345678'})
    assert result['route']['connectors'] == ['smppc(fr)']
    assert [s['verdict'] for s in result['steps']] == ['unknown', 'no-match', 'match']
    assert simulate(ROUTES, {'uid': 'u1', 'destination_addr': '+4479'})['route']['type'] == 'DefaultRoute'
    assert simulate(ROUTES[1:], {'destination_addr': '+4479'})['route'] is None


# --- config snapshots ---

def test_snapshot_diff_shows_changed_listing():
    diff = ConfigSnapshot.diff({'user -l': '#u1 g1'}, {'user -l': '#u1 g2'}, 'old', 'new')
    assert '-#u1 g1' in diff and '+#u1 g2' in diff
    assert ConfigSnapshot.diff({'a': 'x'}, {'a': 'x'}) == ''


# --- campaigns ---

def test_recipients_parsing_and_validation():
    assert parse_recipients('+33 1, 2;2\n3') == ['+33', '1', '2', '3']
    with pytest.raises(ValidationError):
        Campaign(name='c', source_addr='S', message='m', recipients='123, not-a-number').clean()


@pytest.mark.django_db
def test_campaign_is_sent_once(monkeypatch):
    sent = []
    monkeypatch.setattr('main.web.helpers.send_http', lambda src, dst, text, u, p: sent.append(dst) or (
        (200, 'Success') if dst != '+000' else (400, 'bad')))
    campaign = Campaign.objects.create(name='c', source_addr='S', message='hi', recipients='+111\n+222\n+000')
    monkeypatch.setattr(campaign_tasks.send_campaign, 'delay', campaign_tasks.send_campaign)
    campaign_tasks.dispatch_due_campaigns()
    campaign_tasks.send_campaign(campaign.pk)  # a second run finds it already claimed
    campaign.refresh_from_db()
    assert sent == ['+111', '+222', '+000']
    assert (campaign.status, campaign.sent, campaign.failed) == ('done', 2, 1)
    assert campaign.last_error.startswith('+000')


@pytest.mark.django_db
def test_future_campaign_waits():
    Campaign.objects.create(name='later', source_addr='S', message='hi', recipients='+111',
                            scheduled_at=timezone.now() + timedelta(hours=1))
    campaign_tasks.dispatch_due_campaigns()
    assert Campaign.objects.get().status == 'scheduled'


# --- connector health and SMS pumping ---

def test_connector_alerts_on_state_changes(monkeypatch):
    alerts, state = [], {'session': 'BOUND_TRX'}

    class FakeSMPPCCM:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def get_connector_list(self):
            return [{'cid': 'c1', 'status': 'started', 'session': state['session']}]

    monkeypatch.setattr('main.core.smpp.SMPPCCM', FakeSMPPCCM)
    monkeypatch.setattr(monitoring, 'send_alert', lambda subject, text: alerts.append(subject))
    monitoring.check_connectors()
    state['session'] = 'None'
    monitoring.check_connectors()
    monitoring.check_connectors()
    state['session'] = 'BOUND_TRX'
    monitoring.check_connectors()
    assert alerts == ['SMPP connector c1 is down', 'SMPP connector c1 is back']


@pytest.mark.django_db
def test_pumping_spike_detected(settings):
    settings.PUMPING_MIN_MESSAGES = 20
    now = timezone.now()

    def log(i, uid, dst, at):
        SubmitLog.objects.create(msgid='%s-%d' % (uid, i), uid=uid, destination_addr=dst, status='ESME_ROK',
                                 created_at=at, status_at=at)
    for i in range(30):  # usual traffic spread over the day: not a spike
        log(i, 'steady', '+4479%05d' % i, now - timedelta(hours=1 + i % 20))
    for i in range(25):  # sudden burst to one premium-rate prefix
        log(i, 'burst', '+88216%04d' % i, now - timedelta(minutes=2))
    spikes = monitoring.find_spikes(now)
    assert {(s['kind'], s['value']) for s in spikes} == {('uid', 'burst'), ('prefix', '+88216')}


# --- metrics ---

@pytest.mark.django_db
def test_metrics_endpoint_requires_its_token(client, settings, monkeypatch):
    url = reverse('api:metrics')
    assert client.get(url).status_code == 404  # off without METRICS_TOKEN
    settings.METRICS_TOKEN = 's3cret'
    assert client.get(url, HTTP_AUTHORIZATION='Bearer nope').status_code == 401

    def unreachable():
        raise ConnectionError
    monkeypatch.setattr('main.core.smpp.SMPPCCM', unreachable)
    response = client.get(url, HTTP_AUTHORIZATION='Bearer s3cret')
    assert response.status_code == 200
    assert 'jasmin_gateway_up 0' in response.content.decode()


@pytest.mark.django_db
def test_new_pages_render(client, admin_user):
    client.force_login(admin_user)
    client.post(reverse('users:settings_view'), {'action': 'totp_setup'})
    page = client.get(reverse('users:settings_view')).content.decode()
    assert 'otpauth://totp/' in page and 'REST API token' in page
    assert 'simulate_form' in client.get(reverse('web:mtrouter_view')).content.decode()
    for name in ('web:campaign_list', 'web:campaign_new', 'web:snapshot_list', 'web:snapshot_new',
                 'admin:core_campaign_changelist', 'admin:core_campaign_add', 'admin:core_configsnapshot_changelist'):
        assert client.get(reverse(name)).status_code == 200
    dashboard = client.get(reverse('web:dashboard_view')).content.decode()
    assert reverse('web:campaign_list') in dashboard
    assert reverse('web:snapshot_list') in dashboard


@pytest.mark.django_db
def test_campaign_can_be_scheduled_edited_and_cancelled_from_panel(client, admin_user):
    client.force_login(admin_user)
    new_url = reverse('web:campaign_new')
    form = {'name': 'Maintenance notice', 'source_addr': 'Support', 'message': 'Hi', 'recipients': '+15551234567',
            'scheduled_at': '2030-05-01T14:30:45'}
    assert client.post(new_url, {**form, 'recipients': 'invalid'}).status_code == 200
    assert not Campaign.objects.exists()
    result = client.post(new_url, form, follow=True)
    campaign = Campaign.objects.get()
    assert result.status_code == 200
    assert campaign.created_by == admin_user
    assert timezone.localtime(campaign.scheduled_at).second == 45
    detail = reverse('web:campaign_detail', args=[campaign.pk])
    edit = reverse('web:campaign_edit', args=[campaign.pk])
    assert client.post(edit, {**form, 'message': 'Updated'})['Location'] == detail
    assert client.post(detail, {'action': 'cancel'})['Location'] == detail
    assert client.post(edit, form)['Location'] == detail
    campaign.refresh_from_db()
    assert (campaign.status, campaign.message) == (Campaign.CANCELLED, 'Updated')


@pytest.mark.django_db
def test_snapshot_restore_keeps_backup_even_if_gateway_rejects_restore(client, admin_user, monkeypatch):
    client.force_login(admin_user)
    actions = []
    readings = {'group -l': 'old configuration'}
    monkeypatch.setattr(Snapshots, '__init__', lambda self: setattr(self, 'telnet', None))
    monkeypatch.setattr(Snapshots, 'capture', lambda self: readings)
    monkeypatch.setattr(Snapshots, 'save_profile', lambda self, name: actions.append(('save', name)))

    def reject_restore(self, name):
        actions.append(('load', name))
        assert ConfigSnapshot.objects.filter(note=f'Before restoring {name}').exists()
        raise JasminError('Test gateway rejected restore')

    monkeypatch.setattr(Snapshots, 'load_profile', reject_restore)
    assert client.post(reverse('web:snapshot_new'), {'note': 'Before changes'}).status_code == 302
    snapshot = ConfigSnapshot.objects.get()
    assert snapshot.created_by == admin_user
    assert snapshot.listings() == readings
    detail = reverse('web:snapshot_detail', args=[snapshot.pk])
    readings = {'group -l': 'current configuration'}
    comparison = client.get(detail, {'compare': 'live'})
    assert '-current configuration' in comparison.content.decode()
    response = client.post(detail, {'action': 'restore'}, follow=True)
    assert 'Test gateway rejected restore' in response.content.decode()
    backup = ConfigSnapshot.objects.exclude(pk=snapshot.pk).get()
    assert backup.listings() == readings
    assert actions == [('save', snapshot.name), ('save', backup.name), ('load', snapshot.name)]


@pytest.mark.django_db
def test_panel_management_requires_permissions_and_blocks_viewer_mutations(client, viewer):
    client.force_login(viewer)
    campaign = Campaign.objects.create(name='c', source_addr='S', message='m', recipients='123')
    snapshot = ConfigSnapshot.objects.create(name='snap-test')
    assert client.get(reverse('web:campaign_list')).status_code == 403
    assert client.get(reverse('web:snapshot_list')).status_code == 403

    viewer.user_permissions.add(*Permission.objects.filter(
        content_type__app_label='core', codename__in=['change_campaign', 'change_configsnapshot'],
    ))
    campaign_detail = reverse('web:campaign_detail', args=[campaign.pk])
    snapshot_detail = reverse('web:snapshot_detail', args=[snapshot.pk])
    assert client.get(campaign_detail).status_code == 200
    assert client.get(snapshot_detail).status_code == 200
    assert client.post(campaign_detail, {'action': 'cancel'}).status_code == 403
    assert client.post(snapshot_detail, {'action': 'restore'}).status_code == 403


@pytest.mark.django_db
def test_snapshot_deletion_requires_permission_confirmation_and_csrf(admin_user, viewer):
    snapshot = ConfigSnapshot.objects.create(name='snap-to-delete')
    goal = reverse('web:snapshot_detail', args=[snapshot.pk])
    client = Client(enforce_csrf_checks=True)
    viewer.user_permissions.add(*Permission.objects.filter(
        content_type__app_label='core', codename__in=['view_configsnapshot', 'delete_configsnapshot'],
    ))
    client.force_login(viewer)
    assert client.get(goal, {'confirm': 'delete'}).status_code == 403
    client.force_login(admin_user)
    assert 'confirm=delete' in client.get(reverse('web:snapshot_list')).content.decode()
    confirmation = client.get(goal, {'confirm': 'delete'})
    assert confirmation.status_code == 200 and 'Delete snapshot' in confirmation.content.decode()
    assert ConfigSnapshot.objects.filter(pk=snapshot.pk).exists()
    assert client.post(goal, {'action': 'delete'}).status_code == 403
    result = client.post(goal, {'action': 'delete'}, HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)
    assert result['Location'] == reverse('web:snapshot_list')
    assert not ConfigSnapshot.objects.filter(pk=snapshot.pk).exists()
