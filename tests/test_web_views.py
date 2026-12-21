"""
Tests for web views (dashboard, submit_logs).
"""
from datetime import UTC, datetime, timedelta

import pytest
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.utils import timezone

from main.core.models import SubmitLog

User = get_user_model()


@pytest.fixture
def admin_user(db):
    user = User.objects.create_superuser(
        username='testadmin',
        email='testadmin@example.com',
        password='testpass123',
        is_active=True,
        is_staff=True,
    )
    return user


@pytest.fixture
def auth_client(client, admin_user):
    client.force_login(admin_user)
    return client


@pytest.mark.django_db
class TestDashboardView:
    def test_redirect_unauthenticated(self, client):
        url = reverse('web:dashboard_view')
        response = client.get(url)
        assert response.status_code == 302
        assert '/account/login/' in response['Location']

    def test_dashboard_authenticated(self, auth_client):
        url = reverse('web:dashboard_view')
        response = auth_client.get(url)
        assert response.status_code == 200

    def test_dashboard_uses_correct_template(self, auth_client):
        url = reverse('web:dashboard_view')
        response = auth_client.get(url)
        assert 'web/dashboard.html' in [t.name for t in response.templates]


@pytest.mark.django_db
class TestSubmitLogsView:
    def test_redirect_unauthenticated(self, client):
        url = reverse('web:submit_logs_view')
        response = client.get(url)
        assert response.status_code == 302

    def test_submit_logs_authenticated(self, auth_client):
        url = reverse('web:submit_logs_view')
        response = auth_client.get(url)
        assert response.status_code == 200

    def test_submit_logs_search_param(self, auth_client):
        url = reverse('web:submit_logs_view')
        response = auth_client.get(url, {'search': 'test-msg'})
        assert response.status_code == 200

    def test_submit_logs_status_filter(self, auth_client):
        url = reverse('web:submit_logs_view')
        for status_filter in ['success', 'fail', 'unknown', '']:
            response = auth_client.get(url, {'status_filter': status_filter})
            assert response.status_code == 200


@pytest.mark.django_db
class TestGlobalManageView:
    def test_gateway_state_check(self, auth_client):
        url = reverse('web:global_manage')
        response = auth_client.get(
            url,
            {'s': 'gw_state'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_USER_AGENT='Mozilla/5.0 TestAgent',
        )
        assert response.status_code == 200
        data = response.json()
        assert 'status' in data

    @pytest.mark.parametrize(('grouping', 'size', 'last'), [
        ('daily', 30, '2026-01-05'),
        ('weekly', 12, '2026-W02'),
        ('monthly', 12, '2026-01'),
        ('yearly', 3, '2026'),
    ])
    def test_timeline_has_empty_buckets_and_counts_every_status(self, auth_client, monkeypatch, grouping, size, last):
        now = datetime(2026, 1, 5, 12, tzinfo=UTC)
        monkeypatch.setattr(timezone, 'now', lambda: now)
        SubmitLog.objects.bulk_create([
            SubmitLog(msgid=status, destination_addr='15550000001', status=status, uid='test-user',
                      created_at=now - timedelta(hours=1), status_at=now)
            for status in ['ESME_ROK', 'ESME_RDELIVERYFAILURE', 'OTHER']
        ])

        with timezone.override('UTC'):
            response = auth_client.get(reverse('web:global_manage'),
                                       {'s': 'submit_log_timeline', 'grouping': grouping},
                                       HTTP_X_REQUESTED_WITH='XMLHttpRequest')

        assert response.status_code == 200
        data = response.json()
        assert len(data['labels']) == size
        assert data['labels'][-1] == last
        for name in ('success', 'failed', 'unknown'):
            assert data[name] == [0] * (size - 1) + [1]


@pytest.mark.django_db
class TestSignIn:
    def test_superuser_from_createsuperuser_can_sign_in(self, client):
        """Sign-in refuses unverified emails; a CLI-created admin used to be locked out."""
        User.objects.create_superuser(username='cliadmin', email='cli@example.com', password='cli-pass-123')
        response = client.post(reverse('users:signin_view'), {'username': 'cliadmin', 'password': 'cli-pass-123'})
        assert response.status_code == 302
