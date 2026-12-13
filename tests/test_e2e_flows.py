"""End-to-end flows through the Django stack: sign-in to logout, every page, roles across every
gateway endpoint, API audit logging, and real HTTP delivery (campaigns to a stub Jasmin HTTP API,
alerts to a stub webhook and SMTP). Jasmin's jcli is faked; tests/integration covers the real one."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token

from main.core import middleware
from main.core.models import ActivityLog, Campaign, ConfigSnapshot, EmailServer
from main.core.tasks import campaigns as campaign_tasks
from main.users import totp

User = get_user_model()
AJAX = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
PASSWORD = 'StrongPassword123!'
MANAGE_ENDPOINTS = ('groups', 'users', 'filters', 'httpccm', 'smppccm', 'morouter', 'mtrouter')
WRITE_ACTIONS = ('add', 'edit', 'delete', 'enable', 'disable', 'start', 'stop', 'restart', 'flush',
                 'smpp_unbind', 'smpp_ban', 'unknown_action')


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


@pytest.fixture
def admin_user(db):
    return User.objects.create_superuser(username='boss', email='boss@example.com', password=PASSWORD)


@pytest.fixture
def viewer(db):
    user = User.objects.create_user(username='viewer', email='viewer@example.com', password=PASSWORD,
                                    is_staff=True, is_active=True, is_email=True)
    user.groups.add(Group.objects.get(name='Viewer'))
    return user


@pytest.fixture
def member(db):
    """Signed-up user, not staff: may use their profile but nothing of the gateway."""
    return User.objects.create_user(username='member', email='member@example.com', password=PASSWORD,
                                    is_active=True, is_email=True)


@pytest.fixture
def sync_audit(monkeypatch):
    """Run the activity-log writer inline instead of on its thread pool."""
    monkeypatch.setattr(middleware._ACTIVITY_EXECUTOR, 'submit', lambda fn, *args: fn(*args))
    monkeypatch.setattr(middleware.connection, 'close', lambda: None)  # the test DB connection must stay open


class _Fake:
    """Stands in for any jcli manager: every method returns an empty listing."""
    def __init__(self, *a, **kw):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __getattr__(self, name):
        return lambda *a, **kw: {}


class StubServer:
    """A real HTTP server on 127.0.0.1 that records requests and answers with a fixed status."""
    def __init__(self, status=200, body=b'Success "msgid"'):
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get('Content-Length', 0))
                outer.requests.append({'path': self.path, 'headers': dict(self.headers),
                                       'body': self.rfile.read(length).decode()})
                self.send_response(status)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def stub():
    servers = []

    def make(**kw):
        servers.append(StubServer(**kw))
        return servers[-1]
    yield make
    for s in servers:
        s.close()


# --- existing usage: sign-in to logout, every page ---

@pytest.mark.django_db
class TestJourney:
    PAGES = [('web:dashboard_view', 200), ('web:groups_view', 200), ('web:users_view', 200),
             ('web:filters_view', 200), ('web:httpccm_view', 200), ('web:smppccm_view', 200),
             ('web:morouter_view', 200), ('web:mtrouter_view', 200), ('web:send_message_view', 200),
             ('web:submit_logs_view', 200), ('users:profile_view', 200), ('users:settings_view', 200),
             ('users:activity_log_view', 200), ('admin:core_campaign_changelist', 200),
             ('admin:core_configsnapshot_changelist', 200), ('admin:core_campaign_add', 200)]

    def test_staff_signs_in_sees_every_page_and_logs_out(self, client, admin_user):
        response = client.post(reverse('users:signin_view'), {'username': 'boss@example.com', 'password': PASSWORD})
        assert response.status_code == 302  # e-mail works as the username too
        for name, status in self.PAGES:
            assert client.get(reverse(name)).status_code == status, name
        assert client.get(reverse('users:logout_view')).status_code == 405  # logout is POST only (CSRF)
        assert client.post(reverse('users:logout_view')).status_code == 302
        assert client.get(reverse('web:dashboard_view')).status_code == 302  # back to the sign-in page

    def test_anonymous_is_sent_to_sign_in_everywhere(self, client, db):
        for name, _ in self.PAGES:
            response = client.get(reverse(name))
            assert response.status_code == 302 and 'login' in response['Location'], name

    def test_member_has_no_gateway_access(self, client, member):
        client.force_login(member)
        assert client.get(reverse('users:profile_view')).status_code == 200
        assert client.get(reverse('web:users_view')).status_code in (302, 403)
        for endpoint in MANAGE_ENDPOINTS:
            assert client.post(reverse('web:%s_view_manage' % endpoint), {'s': 'list'}, **AJAX).status_code == 403
        client.post(reverse('users:settings_view'), {'action': 'token_create'})
        assert not Token.objects.filter(user=member).exists()  # API tokens are for staff
        assert client.get(reverse('api:groups_list')).status_code == 403

    def test_sign_in_ignores_offsite_next(self, client, admin_user):
        url = reverse('users:signin_view') + '?next=https://evil.example/'
        response = client.post(url, {'username': 'boss', 'password': PASSWORD})
        assert response['Location'] == '/'
        response = client.post(reverse('users:signin_view'), {'username': 'boss', 'password': PASSWORD,
                                                               'next': '/users/'})
        assert response['Location'] == '/users/'

    def test_lockout_is_per_ip_not_per_forwarded_header(self, client, admin_user, settings):
        settings.LOGIN_MAX_ATTEMPTS = 2
        url = reverse('users:signin_view')
        for i in range(2):
            client.post(url, {'username': 'boss', 'password': 'wrong'}, HTTP_X_FORWARDED_FOR='10.0.0.%d' % i)
        locked = client.post(url, {'username': 'boss', 'password': PASSWORD}, HTTP_X_FORWARDED_FOR='10.9.9.9')
        assert locked.status_code == 429
        # Another address is not locked out by someone else's failures.
        assert client.post(url, {'username': 'boss', 'password': PASSWORD},
                           REMOTE_ADDR='192.0.2.7').status_code == 302

    def test_unknown_user_counts_towards_lockout(self, client, db, settings):
        settings.LOGIN_MAX_ATTEMPTS = 1
        url = reverse('users:signin_view')
        client.post(url, {'username': 'ghost', 'password': 'x'})
        assert client.post(url, {'username': 'ghost', 'password': 'x'}).status_code == 429

    def test_sign_in_works_while_redis_is_down(self, client, admin_user, settings):
        settings.CACHES = {'default': {'BACKEND': 'django.core.cache.backends.redis.RedisCache',
                                       'LOCATION': 'redis://127.0.0.1:1/0'}}
        assert client.post(reverse('users:signin_view'), {'username': 'boss', 'password': PASSWORD}).status_code == 302
        client.logout()
        assert client.post(reverse('users:signin_view'), {'username': 'boss', 'password': 'bad'}).status_code == 200

    def test_security_headers(self, client, db):
        response = client.get(reverse('users:signin_view'))
        assert response['X-Frame-Options'] == 'DENY'
        assert response['X-Content-Type-Options'] == 'nosniff'
        assert "object-src 'none'" in response['Content-Security-Policy']


# --- two-factor, full cycle ---

@pytest.mark.django_db
class TestTwoFactorCycle:
    def _code(self, secret, shift=0):
        return totp.code_at(secret, int(timezone.now().timestamp()) // 30 + shift)

    def test_setup_sign_in_and_disable(self, client, admin_user, settings):
        settings.LOGIN_MAX_ATTEMPTS = 3
        client.force_login(admin_user)
        url = reverse('users:settings_view')
        client.post(url, {'action': 'totp_setup'})
        secret = client.session['totp_pending']
        page = client.get(url).content.decode()
        assert secret in page and 'otpauth://totp/' in page  # the key to scan is shown
        client.post(url, {'action': 'totp_enable', 'otp': self._code(secret)})
        admin_user.refresh_from_db()
        assert admin_user.totp_secret == secret
        assert 'totp_pending' not in client.session
        client.post(reverse('users:logout_view'))

        signin = reverse('users:signin_view')
        # Right password but wrong code: refused and counted against the lockout.
        for _ in range(3):
            assert client.post(signin, {'username': 'boss', 'password': PASSWORD, 'otp': '000000'}).status_code == 200
        assert client.post(signin, {'username': 'boss', 'password': PASSWORD,
                                    'otp': self._code(secret)}).status_code == 429
        cache.clear()
        assert client.post(signin, {'username': 'boss', 'password': PASSWORD,
                                    'otp': self._code(secret)}).status_code == 302

        # Disabling needs a valid code.
        client.post(url, {'action': 'totp_disable', 'otp': '123'})
        admin_user.refresh_from_db()
        assert admin_user.totp_secret == secret
        client.post(url, {'action': 'totp_disable', 'otp': self._code(secret, 1)})
        admin_user.refresh_from_db()
        assert admin_user.totp_secret == ''

    def test_secret_is_encrypted_at_rest(self, admin_user):
        from django.db import connection
        admin_user.totp_secret = totp.new_secret()
        admin_user.save()
        with connection.cursor() as cursor:
            cursor.execute('SELECT totp_secret FROM users_user WHERE id = %s', [admin_user.pk])
            stored = cursor.fetchone()[0]
        assert stored != admin_user.totp_secret and admin_user.totp_secret not in stored

    def test_enable_without_setup_does_nothing(self, client, admin_user):
        client.force_login(admin_user)
        client.post(reverse('users:settings_view'), {'action': 'totp_enable', 'otp': '123456'})
        admin_user.refresh_from_db()
        assert admin_user.totp_secret == ''


# --- read-only role across every gateway endpoint ---

@pytest.mark.django_db
class TestViewerEverywhere:
    @pytest.mark.parametrize('endpoint', MANAGE_ENDPOINTS)
    def test_every_write_action_is_refused(self, client, viewer, endpoint):
        client.force_login(viewer)
        for action in WRITE_ACTIONS:
            response = client.post(reverse('web:%s_view_manage' % endpoint), {'s': action}, **AJAX)
            assert response.status_code == 403, (endpoint, action)
        assert client.post(reverse('web:%s_view_manage' % endpoint), **AJAX).status_code == 403  # no "s"

    def test_superuser_in_viewer_group_keeps_write_access(self, client, admin_user, monkeypatch):
        admin_user.groups.add(Group.objects.get(name='Viewer'))
        monkeypatch.setattr('main.web.views.content.groups.Groups', _Fake)
        client.force_login(admin_user)
        assert client.post(reverse('web:groups_view_manage'), {'s': 'add', 'gid': 'g1'}, **AJAX).status_code != 403

    def test_viewer_api_reads_but_cannot_write_by_any_method(self, client, viewer, monkeypatch):
        monkeypatch.setattr('main.api.views.groups.Groups', _Fake)
        auth = {'HTTP_AUTHORIZATION': 'Token %s' % Token.objects.create(user=viewer).key}
        assert client.get(reverse('api:groups_list'), **auth).status_code == 200
        detail = reverse('api:groups_detail', args=['g1'])
        for method in ('post', 'put', 'patch', 'delete'):
            url = reverse('api:groups_list') if method == 'post' else detail
            assert getattr(client, method)(url, **auth).status_code == 403, method
        assert client.put(reverse('api:groups_enable', args=['g1']), **auth).status_code == 403

    def test_viewer_cannot_use_admin_to_send_campaigns(self, client, viewer):
        client.force_login(viewer)
        assert client.get(reverse('admin:core_campaign_add')).status_code == 403


# --- API audit log (the middleware writes from a thread pool; run inline here) ---

@pytest.mark.django_db
class TestApiAuditLog:
    def test_token_write_is_logged_with_secrets_redacted(self, client, admin_user, sync_audit, monkeypatch):
        monkeypatch.setattr('main.api.views.groups.Groups', _Fake)
        auth = {'HTTP_AUTHORIZATION': 'Token %s' % Token.objects.create(user=admin_user).key}
        client.post(reverse('api:groups_list'), data=json.dumps({'gid': 'g1', 'password': 'hunter2'}),
                    content_type='application/json', HTTP_USER_AGENT='curl/8', **auth)
        log = ActivityLog.objects.get()
        assert (log.user, log.service, log.method, log.path) == (admin_user, 'api', 'POST', '/api/groups/')
        params = json.loads(log.params)
        assert params['gid'] == 'g1' and params['password'] == '***REDACTED***'

    def test_nested_and_list_payload_secrets_are_redacted(self, client, admin_user, sync_audit, monkeypatch):
        monkeypatch.setattr('main.api.views.groups.Groups', _Fake)
        auth = {'HTTP_AUTHORIZATION': 'Token %s' % Token.objects.create(user=admin_user).key}
        for payload in ({'user': {'uid': 'u1', 'password': 'hunter2'}}, [{'uid': 'u1', 'password': 'hunter2'}]):
            client.post(reverse('api:groups_list'), data=json.dumps(payload), content_type='application/json', **auth)
        assert ActivityLog.objects.count() == 2
        for log in ActivityLog.objects.all():
            assert 'hunter2' not in log.params

    def test_form_encoded_write_is_logged(self, client, admin_user, sync_audit, monkeypatch):
        monkeypatch.setattr('main.api.views.groups.Groups', _Fake)
        client.force_login(admin_user)
        client.post(reverse('api:groups_list'), {'gid': 'g1', 'api_key': 'k'})
        params = json.loads(ActivityLog.objects.get().params)
        assert params['api_key'] == '***REDACTED***'

    def test_reads_and_refused_logins_are_not_logged(self, client, admin_user, sync_audit, monkeypatch):
        monkeypatch.setattr('main.api.views.groups.Groups', _Fake)
        client.post(reverse('api:groups_list'), {'gid': 'g1'}, HTTP_AUTHORIZATION='Token nope')
        client.force_login(admin_user)
        client.get(reverse('api:groups_list'))
        assert not ActivityLog.objects.exists()

    def test_web_manage_write_is_logged(self, client, admin_user, sync_audit, monkeypatch):
        monkeypatch.setattr('main.web.views.content.users.Users', _Fake)
        client.force_login(admin_user)
        client.post(reverse('web:users_view_manage'), {'s': 'disable', 'uid': 'u1', 'password': 'pw'}, **AJAX)
        log = ActivityLog.objects.get()
        assert log.service == 'disable' and 'pw' not in json.loads(log.params).values()


# --- campaigns delivered over real HTTP to a stub Jasmin HTTP API ---

@pytest.mark.django_db
class TestCampaignDelivery:
    def _campaign(self, **kw):
        return Campaign.objects.create(**dict(dict(name='c', source_addr='Shop', message='Hi there',
                                                   recipients='+3361000001\n+3361000002'), **kw))

    def test_campaign_posts_each_number_with_credentials_in_body(self, settings, stub):
        server = stub()
        settings.HTTP_HOST, settings.HTTP_PORT = 'http://127.0.0.1', server.port
        settings.HTTP_USERNAME, settings.HTTP_PASSWORD = 'panel', 'panelpw'
        campaign = self._campaign()
        campaign_tasks.send_campaign(campaign.pk)
        campaign.refresh_from_db()
        assert (campaign.status, campaign.sent, campaign.failed) == (Campaign.DONE, 2, 0)
        assert [r['path'] for r in server.requests] == ['/send', '/send']  # no credentials in the URL
        sent = [parse_qs(r['body']) for r in server.requests]
        assert [s['to'][0] for s in sent] == ['+3361000001', '+3361000002']
        assert sent[0]['username'] == ['panel'] and sent[0]['password'] == ['panelpw']
        assert sent[0]['from'] == ['Shop'] and sent[0]['content'] == ['Hi there']

    def test_campaign_uses_the_stored_jasmin_user(self, settings, stub, admin_user):
        from main.core.models import GroupsModel, UsersModel
        server = stub()
        settings.HTTP_HOST, settings.HTTP_PORT = 'http://127.0.0.1', server.port
        UsersModel.objects.create(uid='u1', gid=GroupsModel.objects.create(gid='g1'), username='alice',
                                  password='alicepw', user=admin_user)
        campaign_tasks.send_campaign(self._campaign(uid='u1', recipients='+3361000001').pk)
        body = parse_qs(server.requests[0]['body'])
        assert body['username'] == ['alice'] and body['password'] == ['alicepw']

    def test_rejections_are_counted_and_reported(self, settings, stub):
        server = stub(status=412, body=b'Error "No route found"')
        settings.HTTP_HOST, settings.HTTP_PORT = 'http://127.0.0.1', server.port
        campaign = self._campaign()
        campaign_tasks.send_campaign(campaign.pk)
        campaign.refresh_from_db()
        assert (campaign.status, campaign.sent, campaign.failed) == (Campaign.DONE, 0, 2)
        assert 'No route found' in campaign.last_error

    def test_unreachable_gateway_marks_failures(self, settings):
        settings.HTTP_HOST, settings.HTTP_PORT = 'http://127.0.0.1', 1  # nothing listens on port 1
        campaign = self._campaign(recipients='+3361000001')
        campaign_tasks.send_campaign(campaign.pk)
        campaign.refresh_from_db()
        assert (campaign.status, campaign.failed) == (Campaign.DONE, 1)

    def test_cancelled_mid_run_stops(self, monkeypatch):
        numbers = '\n'.join('+33610%05d' % i for i in range(campaign_tasks.PROGRESS_EVERY * 3))
        campaign = self._campaign(recipients=numbers)
        calls = []

        def send(*args):
            calls.append(args)
            if len(calls) == 10:
                Campaign.objects.filter(pk=campaign.pk).update(status=Campaign.CANCELLED)
            return 200, 'Success'
        monkeypatch.setattr('main.web.helpers.send_http', send)
        campaign_tasks.send_campaign(campaign.pk)
        campaign.refresh_from_db()
        assert len(calls) == campaign_tasks.PROGRESS_EVERY  # stops at the next progress check
        assert (campaign.status, campaign.sent) == (Campaign.CANCELLED, campaign_tasks.PROGRESS_EVERY)

    def test_cancelled_and_done_are_never_resent(self, monkeypatch):
        sent = []
        monkeypatch.setattr('main.web.helpers.send_http', lambda *a: sent.append(a) or (200, 'ok'))
        for status in (Campaign.CANCELLED, Campaign.DONE, Campaign.SENDING):
            campaign = self._campaign(name=status)
            Campaign.objects.filter(pk=campaign.pk).update(status=status)
        campaign_tasks.dispatch_due_campaigns()
        assert sent == []

    def test_admin_add_validates_and_locks_once_sending(self, client, admin_user):
        client.force_login(admin_user)
        url = reverse('admin:core_campaign_add')
        data = {'name': 'c', 'source_addr': 'Shop', 'message': 'Hi', 'recipients': '+3361; DROP TABLE'}
        assert client.post(url, data).status_code == 200  # form error, nothing saved
        assert not Campaign.objects.exists()
        data['recipients'] = '+3361000001'
        assert client.post(url, dict(data, status='done', sent='999')).status_code == 302
        campaign = Campaign.objects.get()
        assert (campaign.status, campaign.sent, campaign.created_by) == (Campaign.SCHEDULED, 0, admin_user)
        Campaign.objects.filter(pk=campaign.pk).update(status=Campaign.SENDING)
        change = reverse('admin:core_campaign_change', args=[campaign.pk])
        client.post(change, dict(data, recipients='+3361999999'))
        campaign.refresh_from_db()
        assert campaign.recipients == '+3361000001'  # read-only once sending


# --- alerts delivered to a real webhook server and SMTP ---

@pytest.mark.django_db
class TestAlertDelivery:
    def test_webhook_receives_json(self, settings, stub):
        from main.core.alerts import send_alert
        server = stub(body=b'ok')
        settings.ALERT_WEBHOOK_URL = 'http://127.0.0.1:%d/hook' % server.port
        settings.ALERT_EMAILS = []
        send_alert('Connector down', 'smpp1 unbound')
        request = server.requests[0]
        assert request['path'] == '/hook' and 'application/json' in request['headers']['Content-Type']
        assert json.loads(request['body']) == {'text': 'Connector down\nsmpp1 unbound', 'subject': 'Connector down'}

    def test_failing_webhook_and_mail_do_not_raise(self, settings):
        from main.core.alerts import send_alert
        settings.ALERT_WEBHOOK_URL = 'http://127.0.0.1:1/hook'
        settings.ALERT_EMAILS = ['ops@example.com']  # and no email server configured
        send_alert('subject', 'text')

    def test_email_goes_through_the_active_email_server(self, settings, monkeypatch):
        from main.core.alerts import send_alert
        sent = []

        class FakeSMTP:
            def __init__(self, host, port, timeout=None):
                sent.append(('connect', host, port))

            def __getattr__(self, name):
                return lambda *a, **kw: sent.append((name,) + a)
        monkeypatch.setattr('smtplib.SMTP', FakeSMTP)
        monkeypatch.setattr('smtplib.SMTP_SSL', FakeSMTP)
        EmailServer.objects.create(server='smtp.example.com', port=587, username='u', password='p', active=True)
        settings.ALERT_WEBHOOK_URL = ''
        settings.ALERT_EMAILS = ['ops@example.com']
        send_alert('Connector down', 'smpp1 unbound')
        assert sent[0] == ('connect', 'smtp.example.com', 587)
        mail = [c for c in sent if c[0] in ('sendmail', 'send_message')]
        assert mail and 'ops@example.com' in str(mail[0])


# --- config snapshots through the admin ---

class FakeSnapshots(_Fake):
    saved, loaded = [], []
    live = {'user -l': 'u1', 'group -l': 'g1'}

    def capture(self):
        return dict(self.live)

    def save_profile(self, name):
        self.saved.append(name)

    def load_profile(self, name):
        self.loaded.append(name)


@pytest.mark.django_db
class TestSnapshotAdmin:
    @pytest.fixture(autouse=True)
    def fake_jcli(self, monkeypatch):
        FakeSnapshots.saved, FakeSnapshots.loaded = [], []
        monkeypatch.setattr('main.core.smpp.snapshot.Snapshots', FakeSnapshots)

    def test_take_view_and_restore(self, client, admin_user):
        client.force_login(admin_user)
        assert client.post(reverse('admin:core_configsnapshot_add'), {'note': 'before change'}).status_code == 302
        snapshot = ConfigSnapshot.objects.get()
        assert FakeSnapshots.saved == [snapshot.name] and snapshot.created_by == admin_user
        FakeSnapshots.live = {'user -l': 'u1\nu2', 'group -l': 'g1'}
        page = client.get(reverse('admin:core_configsnapshot_change', args=[snapshot.pk])).content.decode()
        assert '-u2' in page  # restoring would remove u2
        client.post(reverse('admin:core_configsnapshot_changelist'),
                    {'action': 'restore', '_selected_action': [snapshot.pk]})
        assert FakeSnapshots.loaded == [snapshot.name]
        backup = ConfigSnapshot.objects.exclude(pk=snapshot.pk).get()
        assert backup.name in FakeSnapshots.saved and 'Before restoring' in backup.note

    def test_snapshots_taken_in_the_same_second_get_distinct_profiles(self, client, admin_user):
        client.force_login(admin_user)
        for _ in range(3):
            assert client.post(reverse('admin:core_configsnapshot_add'), {'note': 'x'}).status_code == 302
        assert ConfigSnapshot.objects.count() == 3
        assert len(set(FakeSnapshots.saved)) == 3  # no Jasmin profile overwritten

    def test_restore_right_after_a_snapshot_keeps_both(self, client, admin_user):
        client.force_login(admin_user)
        client.post(reverse('admin:core_configsnapshot_add'), {'note': 'x'})
        snapshot = ConfigSnapshot.objects.get()
        client.post(reverse('admin:core_configsnapshot_changelist'),
                    {'action': 'restore', '_selected_action': [snapshot.pk]})
        assert FakeSnapshots.loaded == [snapshot.name]
        assert ConfigSnapshot.objects.count() == 2 and len(set(FakeSnapshots.saved)) == 2

    def test_restore_needs_exactly_one(self, client, admin_user):
        client.force_login(admin_user)
        for name in ('snapa', 'snapb'):
            ConfigSnapshot.objects.create(name=name)
        client.post(reverse('admin:core_configsnapshot_changelist'),
                    {'action': 'restore', '_selected_action': list(ConfigSnapshot.objects.values_list('pk', flat=True))})
        assert FakeSnapshots.loaded == []


# --- metrics ---

@pytest.mark.django_db
def test_metrics_only_answers_get_and_escapes_labels(client, settings, monkeypatch):
    from main.api.views.metrics import render_metrics
    settings.METRICS_TOKEN = 's3cret'
    auth = {'HTTP_AUTHORIZATION': 'Bearer s3cret'}
    assert client.post(reverse('api:metrics'), **auth).status_code == 405
    assert client.get(reverse('api:metrics'), HTTP_AUTHORIZATION='Bearer s3cre').status_code == 401
    text = render_metrics([('ok"\n}', 1)], [{'cid': 'a"b', 'status': 'started', 'session': 'BOUND_TRX'}])
    assert 'status="ok\\"\\n}"' in text and 'cid="a\\"b"' in text
    for line in text.splitlines():  # every sample line is well formed
        assert line.startswith('#') or line.rsplit(' ', 1)[1].isdigit()
