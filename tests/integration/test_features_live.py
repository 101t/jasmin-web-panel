"""The new features against a real Jasmin gateway: config snapshot save/restore, the route
simulator on real ``mtrouter -l`` output, and campaigns through Jasmin's HTTP API.

Skipped unless JASMIN_INTEGRATION=1 (see test_jasmin_live.py); campaigns also need JASMIN_HTTP_PORT
(11401 with tests/integration/docker-compose.yml).
"""
import os
import uuid

import pytest

from main.core.exceptions import ObjectNotFoundError
from main.core.models import Campaign
from main.core.smpp import Filters, Groups, MTRouter, SMPPCCM, Users
from main.core.smpp.simulate import simulate
from main.core.smpp.snapshot import Snapshots
from main.core.tasks import campaigns

pytestmark = pytest.mark.skipif(
    os.environ.get('JASMIN_INTEGRATION') != '1',
    reason='set JASMIN_INTEGRATION=1 to run against a live Jasmin gateway',
)

RUN = uuid.uuid4().hex[:6]
GID, UID, USERNAME, PASSWORD = 'fg_%s' % RUN, 'fu_%s' % RUN, 'f%s' % RUN, 'pw%s' % RUN
CID, FID = 'fc_%s' % RUN, 'ff_%s' % RUN


def _destroy(manager, *ids):
    with manager() as m:
        for item in ids:
            try:
                m.destroy(item)
            except ObjectNotFoundError:
                pass


@pytest.fixture(scope='module', autouse=True)
def gateway_objects():
    with Groups() as groups:
        groups.create({'gid': GID})
    with Users() as users:
        users.create({'uid': UID, 'gid': GID, 'username': USERNAME, 'password': PASSWORD})
    with SMPPCCM() as smppccm:
        smppccm.create({'cid': CID, 'host': '127.0.0.1', 'port': '2775', 'username': 'x', 'password': 'y'})
    with Filters() as filters:
        filters.create({'type': 'userfilter', 'fid': FID, 'parameter': UID})
    with MTRouter() as mtrouter:
        mtrouter.create({'type': 'StaticMTRoute', 'order': '40', 'smppconnectors': CID, 'filters': FID})
        mtrouter.create({'type': 'DefaultRoute', 'order': '0', 'smppconnectors': CID})
    yield
    _destroy(MTRouter, '40', '0')
    _destroy(Filters, FID)
    _destroy(SMPPCCM, CID)
    _destroy(Users, UID)
    _destroy(Groups, GID, 'tmp_%s' % RUN)


def test_simulator_reads_the_real_routing_table():
    with MTRouter() as mtrouter:
        routes = mtrouter._list()
    taken = simulate(routes, {'uid': UID, 'destination_addr': '+33600000000'})['route']
    assert taken['order'] == '40'
    other = simulate(routes, {'uid': 'someone_else', 'destination_addr': '+33600000000'})['route']
    assert other['order'] == '0'


def test_snapshot_capture_save_and_restore():
    profile = 'snap%s' % RUN
    with Snapshots() as snapshots:
        before = snapshots.capture()
        assert GID in before['group -l'] and ('smppccm -s %s' % CID) in before
        snapshots.save_profile(profile)
    with Groups() as groups:
        groups.create({'gid': 'tmp_%s' % RUN})
    with Snapshots() as snapshots:
        assert 'tmp_%s' % RUN in snapshots.capture()['group -l']
        snapshots.load_profile(profile)
        after = snapshots.capture()
    assert 'tmp_%s' % RUN not in after['group -l']  # the restore removed what came after the snapshot
    assert GID in after['group -l'] and UID in after['user -l']


def test_loading_a_missing_profile_is_an_error():
    from main.core.exceptions import JasminError
    with Snapshots() as snapshots, pytest.raises(JasminError):
        snapshots.load_profile('nosuch%s' % RUN)


@pytest.mark.django_db
@pytest.mark.skipif(not os.environ.get('JASMIN_HTTP_PORT'), reason='set JASMIN_HTTP_PORT to Jasmin\'s HTTP API port')
def test_campaign_through_jasmins_http_api(settings, django_user_model):
    from main.core.models import GroupsModel, UsersModel
    settings.HTTP_HOST, settings.HTTP_PORT = 'http://127.0.0.1', int(os.environ['JASMIN_HTTP_PORT'])
    owner = django_user_model.objects.create(username='owner_%s' % RUN, email='o%s@example.com' % RUN)
    UsersModel.objects.create(uid=UID, gid=GroupsModel.objects.create(gid=GID), username=USERNAME,
                              password=PASSWORD, user=owner)
    good = Campaign.objects.create(name='ok', uid=UID, source_addr='Test', message='hello',
                                   recipients='+33600000001,+33600000002')
    campaigns.send_campaign(good.pk)
    good.refresh_from_db()
    assert (good.status, good.sent, good.failed) == (Campaign.DONE, 2, 0), good.last_error

    UsersModel.objects.filter(uid=UID).update(password='wrong')
    bad = Campaign.objects.create(name='bad', uid=UID, source_addr='Test', message='hello', recipients='+33600000001')
    campaigns.send_campaign(bad.pk)
    bad.refresh_from_db()
    assert (bad.status, bad.failed) == (Campaign.DONE, 1)
    assert 'Authentication failure' in bad.last_error
