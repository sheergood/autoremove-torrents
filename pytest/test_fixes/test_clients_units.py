#-*- coding:utf-8 -*-
# qBittorrent and Deluge client behaviour with simulated servers, plus the filters
import socket
import pytest
from deluge_client import client as deluge_lib
from autoremovetorrents.client.deluge import Deluge
from autoremovetorrents.client.qbittorrent import qBittorrent
from autoremovetorrents.exception.connectionfailure import ConnectionFailure
from autoremovetorrents.exception.invalidconfig import InvalidConfig
from autoremovetorrents.exception.loginfailure import LoginFailure
from autoremovetorrents.exception.remotefailure import RemoteFailure
from autoremovetorrents.filter.category import CategoryFilter
from autoremovetorrents.filter.tracker import TrackerFilter
from autoremovetorrents.torrentstatus import TorrentStatus
from fixes_helpers import make_torrent

B = 'http://qb.local'
HTML = '<!DOCTYPE html><html><title>Sign in</title></html>'

def qb(requests_mock, version = '2.16.2', **kw):
    requests_mock.get(B + '/api/v2/app/webapiVersion', text = version)
    return qBittorrent(B, **kw)

# ---- qBittorrent: login
@pytest.mark.parametrize('status, body', [(200, 'Ok.'), (200, ''), (204, '')])
def test_qbittorrent_login_success(requests_mock, status, body):
    client = qb(requests_mock)
    requests_mock.post(B + '/api/v2/auth/login', status_code = status, text = body)
    client.login('u', 'p')   # 204 with an empty body is qBittorrent 5.2+

@pytest.mark.parametrize('status, body, error', [
    (200, 'Fails.', LoginFailure),
    (401, 'Unauthorized', LoginFailure),
    (403, 'banned', LoginFailure),
    (200, HTML, ConnectionFailure),        # a login portal or a wrong page, not qBittorrent
    (502, 'Bad Gateway', ConnectionFailure),
    (503, '', ConnectionFailure),
])
def test_qbittorrent_login_failures(requests_mock, status, body, error):
    client = qb(requests_mock)
    requests_mock.post(B + '/api/v2/auth/login', status_code = status, text = body)
    with pytest.raises(error):
        client.login('u', 'p')

def test_qbittorrent_gateway_error_at_start(requests_mock):
    requests_mock.get(B + '/api/v2/app/webapiVersion', status_code = 502, text = 'Bad Gateway')
    with pytest.raises(ConnectionFailure):
        qBittorrent(B)

def test_qbittorrent_api_key(requests_mock):
    client = qb(requests_mock, api_key = 'secret')
    version = requests_mock.get(B + '/api/v2/app/version', text = 'v5.3.1')
    client.login('', '')
    assert version.last_request.headers['Authorization'] == 'Bearer secret'
    for status, body, error in ((403, '', LoginFailure), (401, '', LoginFailure), (200, HTML, ConnectionFailure)):
        requests_mock.get(B + '/api/v2/app/version', status_code = status, text = body)
        with pytest.raises(error):
            client.login('', '')

@pytest.mark.parametrize('host', ['127.0.0.1:8080', 'localhost'])
def test_qbittorrent_host_needs_a_scheme(host):
    with pytest.raises(InvalidConfig):
        qBittorrent(host)

def test_qbittorrent_host_trailing_slash(requests_mock):
    requests_mock.get(B + '/api/v2/app/webapiVersion', text = '2.9.3')
    assert qBittorrent(B + '/')._host == B

def test_qbittorrent_logout_after_login(requests_mock):
    client = qb(requests_mock)
    requests_mock.post(B + '/api/v2/auth/login', status_code = 204)
    logout = requests_mock.post(B + '/api/v2/auth/logout')
    client.close()
    assert logout.call_count == 0          # never logged in
    client.login('u', 'p'); client.close()
    assert logout.call_count == 1

# ---- qBittorrent: torrents
def info(**kw):
    t = {'hash': 'h1', 'name': 'T', 'category': 'IPT', 'state': 'uploading', 'size': 100, 'ratio': 1.5,
        'progress': 1.0, 'uploaded': 150, 'downloaded': 100, 'added_on': 1000, 'seeding_time': 60, 'time_active': 100,
        'upspeed': 5, 'dlspeed': 0, 'num_complete': 7, 'num_seeds': 2, 'num_incomplete': 3, 'num_leechs': 1,
        'last_activity': 1500, 'content_path': '/dl/T', 'save_path': '/dl'}
    t.update(kw)
    return t

def properties_of(requests_mock, **kw):
    client = qb(requests_mock)
    requests_mock.get(B + '/api/v2/torrents/info', json = [info(**kw)])
    assert client.torrents_list() == ['h1']
    return client.torrent_properties('h1')

def test_qbittorrent_values_come_from_the_torrent_list(requests_mock):
    t = properties_of(requests_mock)
    assert requests_mock.call_count == 2   # API check + one torrent list; nothing per torrent
    assert (t.seeder, t.connected_seeder, t.leecher, t.connected_leecher) == (7, 2, 3, 1)
    assert (t.seeding_time, t.downloading_time, t.create_time) == (60, 40, 1000)
    assert t.average_upload_speed == 1.5 and t.average_download_speed == 2.5
    assert t.category == ['IPT'] and t.content_path == '/dl/T'

def test_qbittorrent_unknown_swarm_counts_fall_back_to_connected_peers(requests_mock):
    t = properties_of(requests_mock, num_complete = -1, num_incomplete = -1)
    assert (t.seeder, t.leecher) == (2, 1)

def test_qbittorrent_trackers_are_loaded_only_when_used(requests_mock):
    t = properties_of(requests_mock)
    trackers = requests_mock.get(B + '/api/v2/torrents/trackers', json = [{'url': '** [DHT] **'}, {'url': 'https://t.example/announce'}])
    t.describe(load_trackers = False)
    assert trackers.call_count == 0
    assert t.tracker == ['** [DHT] **', 'https://t.example/announce'] and trackers.call_count == 1
    assert t.tracker and trackers.call_count == 1

@pytest.mark.parametrize('state, status', [
    ('stoppedUP', TorrentStatus.Paused), ('pausedDL', TorrentStatus.Paused), ('forcedUP', TorrentStatus.Uploading),
    ('stalledUP', TorrentStatus.Uploading), ('metaDL', TorrentStatus.Downloading), ('forcedMetaDL', TorrentStatus.Downloading),
    ('missingFiles', TorrentStatus.Error), ('checkingResumeData', TorrentStatus.Checking), ('queuedUP', TorrentStatus.Queued),
    ('moving', TorrentStatus.Unknown), ('somethingNew', TorrentStatus.Unknown),
])
def test_qbittorrent_states(state, status):
    assert qBittorrent._judge_status(state) == status

@pytest.mark.parametrize('torrent, expected', [
    ({'name': 'X', 'content_path': '/dl/X', 'save_path': '/dl'}, '/dl/X'),
    ({'name': 'a.mkv', 'content_path': '/dl/a.mkv', 'save_path': '/dl'}, '/dl/a.mkv'),
    ({'name': 'Pack', 'content_path': '/dl', 'save_path': '/dl/'}, None),                    # no folder of its own
    ({'name': 'X', 'content_path': '/tmp/inc', 'save_path': '/dl', 'download_path': '/tmp/inc'}, None),
    ({'name': 'magnet', 'content_path': '', 'save_path': '/dl'}, None),                      # no metadata yet
    ({'name': 'Old', 'save_path': '/dl'}, '/dl/Old'),                                        # older qBittorrent
    ({'name': '', 'save_path': '/dl'}, None),
    # A Windows client checked from Linux: trailing backslash, other separators or letter case
    ({'name': 'Pack', 'content_path': 'D:\\dl', 'save_path': 'D:\\dl\\'}, None),
    ({'name': 'Pack', 'content_path': 'D:\\dl', 'save_path': 'd:/DL'}, None),
    ({'name': 'X', 'content_path': 'D:\\dl\\X', 'save_path': 'D:\\dl\\'}, 'D:\\dl\\X'),
])
def test_qbittorrent_content_path(torrent, expected):
    assert qBittorrent._content_path(torrent) == expected

def test_qbittorrent_file_list_base_folder(requests_mock):
    client = qb(requests_mock)
    files = requests_mock.get(B + '/api/v2/torrents/files')
    for content_path, names, expected in (
            ('/dl/Pack', ['Pack/a.mkv', 'Pack/b.nfo'], ['/dl/Pack/a.mkv', '/dl/Pack/b.nfo']),
            ('/dl/Pack/movie.rar', ['Pack/movie.rar'], ['/dl/Pack/movie.rar']),
            ('/dl/a.mkv', ['a.mkv'], ['/dl/a.mkv']),
            ('/dl', ['e1.mkv', 'e2.mkv'], ['/dl/e1.mkv', '/dl/e2.mkv'])):
        requests_mock.get(B + '/api/v2/torrents/files', json = [{'name': n} for n in names])
        assert client._files('h', content_path) == expected
    assert files is not None

# ---- qBittorrent: removal
def test_qbittorrent_removal_is_confirmed(requests_mock):
    client = qb(requests_mock)
    delete = requests_mock.post(B + '/api/v2/torrents/delete')
    requests_mock.get(B + '/api/v2/torrents/info', json = [{'hash': 'still-here'}])
    ok, failed = client.remove_torrents(['gone', 'still-here'], True)
    assert 'deleteFiles=true' in delete.last_request.text
    assert ok == ['gone'] and [f['hash'] for f in failed] == ['still-here']

def test_qbittorrent_removal_check_is_batched(requests_mock):
    client = qb(requests_mock)
    listing = requests_mock.get(B + '/api/v2/torrents/info', json = [])
    assert client._existing_hashes(['%040x' % i for i in range(250)]) == set()
    assert listing.call_count == 3 and max(len(r.url) for r in listing.request_history) < 8000

LOG_MESSAGES = [
    'Failed to remove torrent content. Torrent: "%s". Error: "Permission denied"',                      # 5.x
    'Removed torrent but failed to delete its content and/or partfile. Torrent: "%s". Error: "x"',     # 4.5 - 4.6
    "'%s' was removed from the transfer list but the files couldn't be deleted. Error: x",            # 4.1 - 4.4
    u'Torrent: „%s“. Fehler: x', u'Torrent : « %s ». Erreur', u'Торрент: «%s».',
    u'Torrent(%s)のコンテンツ', u'Torrent："%s"。', u'Torrent：「%s」。',
]

@pytest.mark.parametrize('message', LOG_MESSAGES)
def test_qbittorrent_log_message_names_the_torrent(message):
    assert qBittorrent._quoted_name_pattern('Ubuntu').search(message % 'Ubuntu')

@pytest.mark.parametrize('name, message', [
    ('Ubuntu', 'Torrent: "Ubuntu-24.04". Error'), ('Ubuntu', 'Torrent: "Ubuntu.iso". Error'),
    ('1080p', 'Torrent: "[Show] Episode 01 [1080p].mkv". Error'), ('1080p', 'Torrent: "Movie (1080p)". Error'),
    ('Show', 'Torrent: "[Show] Episode 01". Error'),
])
def test_qbittorrent_log_message_of_another_torrent(name, message):
    assert not qBittorrent._quoted_name_pattern(name).search(message)

def test_qbittorrent_remote_free_space(requests_mock):
    client = qb(requests_mock, version = '2.16.2')
    requests_mock.get(B + '/api/v2/sync/maindata', json = {'server_state': {'free_space_on_disk': 5}})
    requests_mock.get(B + '/api/v2/app/getFreeSpaceAtPath', text = '1234')
    assert client.remote_free_space('/data') == 1234
    requests_mock.get(B + '/api/v2/app/getFreeSpaceAtPath', text = '-1')
    assert client.remote_free_space('/unmounted') is None      # never another disk's free space
    requests_mock.get(B + '/api/v2/app/getFreeSpaceAtPath', status_code = 404)
    assert client.remote_free_space('/data') == 5
    old = qb(requests_mock, version = '2.9.3')
    assert old.remote_free_space('/data') == 5

def test_qbittorrent_non_json_reply(requests_mock):
    client = qb(requests_mock)
    requests_mock.get(B + '/api/v2/transfer/info', text = HTML)
    with pytest.raises(RemoteFailure):
        client.client_status()

# ---- Deluge
@pytest.mark.parametrize('address, expected', [
    ('127.0.0.1', ('127.0.0.1', 58846)), ('127.0.0.1:1234', ('127.0.0.1', 1234)), ('deluge://h:5', ('h', 5)),
    ('host/', ('host', 58846)), ('[::1]:9', ('::1', 9)),
])
def test_deluge_host(address, expected):
    assert Deluge._split_host(address) == expected

@pytest.mark.parametrize('address', ['host:abc', 'https://host:443/deluge'])
def test_deluge_bad_port(address):
    with pytest.raises(InvalidConfig):
        Deluge._split_host(address)

def test_deluge_ipv6_is_refused():
    with pytest.raises(ConnectionFailure):
        Deluge('[::1]:58846').login('u', 'p')

def test_deluge_states():
    assert Deluge._judge_status('Seeding') == TorrentStatus.Uploading
    assert Deluge._judge_status('some_libtorrent_state') == TorrentStatus.Unknown

class StubRPC(object):
    deluge_version = 2
    connected = True
    def __init__(self, torrents = None):
        self.calls = []
        self.torrents = torrents or {}
        self.fail_remove = None
    def call(self, method, *args, **kwargs):
        self.calls.append(method)
        if method == 'core.get_torrents_status':
            ids = args[0].get('id')
            return dict((h, t) for h, t in self.torrents.items() if ids is None or h in ids)
        if method == 'core.remove_torrents':
            for h in args[0]:
                self.torrents.pop(h, None)
            if self.fail_remove is not None:
                raise self.fail_remove
            return []
        if method == 'core.get_free_space':
            return -1
        raise AssertionError(method)
    def reconnect(self):
        self.calls.append('<reconnect>')
    def disconnect(self):
        self.connected = False

def deluge_with(stub):
    client = Deluge('127.0.0.1:58846')
    client._client = stub
    return client

def deluge_torrent(**kw):
    t = {'hash': 'h1', 'name': 'T', 'state': 'Seeding', 'total_size': 100, 'ratio': 1.5, 'total_uploaded': 150,
        'all_time_download': 100, 'time_added': 1000.0, 'seeding_time': 60, 'active_time': 100, 'finished_time': 60,
        'upload_payload_rate': 0, 'download_payload_rate': 0, 'total_seeds': 7, 'num_seeds': 2, 'total_peers': 3,
        'num_peers': 1, 'progress': 100.0, 'trackers': [{'url': 'https://t.example/a'}], 'time_since_transfer': 0,
        'download_location': '/dl'}
    t.update(kw)
    return t

def deluge_properties(**kw):
    client = deluge_with(StubRPC({'h1': deluge_torrent(**kw)}))
    client.torrents_list()
    return client.torrent_properties('h1')

def test_deluge_values():
    t = deluge_properties()
    assert t.last_activity == 0            # 0 = active right now, not 'never'
    assert t.downloading_time == 40 and t.progress == 1.0 and t.stalled is False
    assert t.category == [] and t.content_path == '/dl/T'

def test_deluge_unknown_values():
    t = deluge_properties(total_seeds = -1, total_peers = -1, time_since_transfer = -1, ratio = -1.0, total_uploaded = 0, label = 'tv')
    assert (t.seeder, t.leecher) == (2, 1) and t.last_activity is None and t.ratio == 0.0 and t.category == ['tv']

def test_deluge_missing_path_has_unknown_free_space():
    assert deluge_with(StubRPC()).remote_free_space('/nonexistent') is None

@pytest.mark.parametrize('paths, content, root', [
    (['Pack/a.mkv', 'Pack/b.nfo'], '/dl/Pack', None),
    (['Pack/movie.rar'], '/dl/Pack/movie.rar', '/dl/Pack'),
    (['a.mkv'], '/dl/a.mkv', None),
    (['e1.mkv', 'e2.mkv'], None, None),    # loose files
])
def test_deluge_real_paths_from_the_file_list(paths, content, root):
    t = make_torrent('t', content_path = '/dl/Display Name')
    Deluge._apply_files(t, '/dl', paths)
    assert t.content_path == content and getattr(t, 'root_path', None) == root
    assert t.files == ['/dl/' + p for p in paths]

@pytest.mark.parametrize('error, expected', [
    (deluge_lib.ConnectionLostException(), ConnectionFailure),
    (deluge_lib.CallTimeoutException(), ConnectionFailure),
    (deluge_lib.InvalidHeaderException('x'), ConnectionFailure),
    (socket.timeout('timed out'), ConnectionFailure),
    (type('BadLoginError', (deluge_lib.RemoteException,), {})('Password does not match\ntraceback'), RemoteFailure),
])
def test_deluge_error_kinds(error, expected):
    stub = StubRPC()
    def failing(method, *args, **kwargs):
        raise error
    stub.call = failing
    with pytest.raises(expected):
        deluge_with(stub)._call('core.get_session_status', [])

def test_deluge_removal_is_confirmed_after_a_lost_connection():
    stub = StubRPC({'a': {}, 'b': {}})
    stub.fail_remove = deluge_lib.ConnectionLostException()    # removed, but the reply never arrived
    ok, failed = deluge_with(stub).remove_torrents(['a', 'b'], True)
    assert stub.calls == ['core.remove_torrents', '<reconnect>', 'core.get_torrents_status']
    assert ok == ['a', 'b'] and failed == []

def test_deluge_reports_torrents_that_are_still_there():
    stub = StubRPC({'a': {}, 'b': {}})
    def call(method, *args, **kwargs):
        if method == 'core.remove_torrents':
            stub.torrents.pop('a')
            return [('b', 'Error removing torrent')]
        return StubRPC.call(stub, method, *args, **kwargs)
    stub.call = call
    ok, failed = deluge_with(stub).remove_torrents(['a', 'b'], False)
    assert ok == ['a'] and failed == [{'hash': 'b', 'reason': 'Error removing torrent'}]

# ---- filters
TRACKER = 'https://Tracker.Example.com:443/announce?passkey=abc'

@pytest.mark.parametrize('value, matches', [
    ('tracker.example.com', True), ('Tracker.Example.Com', True), ('https://tracker.example.com/', True),
    ('http://tracker.example.com', True), ('https://tracker.example.com:443/announce', True),
    ('https://tracker.example.com/other', False), ('https://other.example.com/', False), ('example.com', False),
])
def test_tracker_filter(value, matches):
    torrent = make_torrent('t', tracker = ['** [DHT] **', TRACKER])
    kept = TrackerFilter(True, [], [value]).apply({torrent})
    assert (kept == set()) == matches
    assert (TrackerFilter(False, [value], []).apply({torrent}) == {torrent}) == matches

def test_category_filter_ignores_case():
    torrent = make_torrent('t', category = ['tv'])
    assert CategoryFilter(False, ['TV'], []).apply({torrent}) == {torrent}
    assert CategoryFilter(True, [], ['Tv']).apply({torrent}) == set()
