"""Two-factor sign-in, roles, API tokens, headers, and the Jasmin features: route simulator,
config snapshots, campaigns, connector health, SMS pumping detection and metrics."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token

from main.core.models import Campaign, ConfigSnapshot, SubmitLog
from main.core.models.campaign import parse_recipients
from main.core.smpp.simulate import filter_matches, simulate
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
        token = Token.objects.create(user=viewer)
        response = client.post(reverse('api:groups_list'), {'gid': 'g9'}, HTTP_AUTHORIZATION='Token %s' % token.key)
        assert response.status_code == 403  # authenticated (not 401), but read-only
        bad = client.post(reverse('api:groups_list'), {'gid': 'g9'}, HTTP_AUTHORIZATION='Token wrong')
        assert bad.status_code == 403 and 'Invalid token' in bad.content.decode()

    def test_token_created_and_revoked_from_settings(self, client, admin_user):
        client.force_login(admin_user)
        client.post(reverse('users:settings_view'), {'action': 'token_create'})
        assert Token.objects.filter(user=admin_user).exists()
        client.post(reverse('users:settings_view'), {'action': 'token_revoke'})
        assert not Token.objects.filter(user=admin_user).exists()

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
    for name in ('admin:core_campaign_changelist', 'admin:core_campaign_add', 'admin:core_configsnapshot_changelist'):
        assert client.get(reverse(name)).status_code == 200
    assert 'Config Snapshots' in client.get(reverse('web:dashboard_view')).content.decode()
