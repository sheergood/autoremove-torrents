#-*- coding:utf-8 -*-
# Data is never deleted while it isn't certain that no kept torrent uses the same files
import pytest
import requests
from autoremovetorrents.client.deluge import Deluge
from autoremovetorrents.exception.connectionfailure import ConnectionFailure
from autoremovetorrents.strategy import Strategy
from autoremovetorrents.task import Task
from autoremovetorrents.torrent import Torrent
from autoremovetorrents import logger
from fixes_helpers import make_torrent, status_with_free_space, GiB
from test_clients_units import qb, B

def fail():
    raise ConnectionFailure('timed out')

def plan(torrents, remove, client = None):
    task = Task.__new__(Task)
    task._logger = logger.Logger.register('test')
    task._torrents, task._remove = set(torrents), set(remove)
    task._delete_data, task._delete_data_of, task._client, task._success = True, {}, client, True
    task._warned = set()
    groups = task._plan_removal()
    names = lambda group: sorted(t.name for t in group.values())
    return names(groups[True]), names(groups[False]), task

def pack(name = 'pack', files = ('/dl/e1.mkv', '/dl/e2.mkv'), storage = '/dl'):
    return make_torrent(name, content_path = None, storage_path = storage, files = list(files))

def single(name = 'kept', path = '/dl/e1.mkv'):
    return make_torrent(name, content_path = path, files = [path])

# ---- The file list can't be read

def test_own_file_list_fails():
    a, kept = pack(), single()
    a.set_files_loader(fail)
    with_data, without_data, task = plan([a, kept], [a])
    assert (with_data, without_data) == ([], [])
    assert a not in task._remove and task._success is False # exit code 1; the next run tries again

@pytest.mark.parametrize('removed', [pack(), make_torrent('folder', content_path = '/dl/Show', files = ['/dl/Show/a.mkv'])])
def test_kept_torrents_file_list_fails(removed):
    kept = pack('kept')
    kept.set_files_loader(fail)
    assert plan([removed, kept], [removed])[:2] == ([], [])

# The failure only matters where files could be shared
def test_other_folders_are_not_affected():
    a, kept = pack(), single(path = '/other/x.mkv')
    a.set_files_loader(fail)
    assert plan([a, kept], [a])[0] == ['pack']
    assert plan([a], [a])[0] == ['pack']
    broken = pack('broken', storage = '/other')
    broken.set_files_loader(fail)
    folder = make_torrent('folder', content_path = '/dl/Show')
    assert plan([folder, broken], [folder])[0] == ['folder']

def test_removal_without_data_needs_no_check():
    a, kept = pack(), single()
    a.set_files_loader(fail)
    task = Task.__new__(Task)
    task._logger = logger.Logger.register('test')
    task._torrents, task._remove, task._client, task._success = {a, kept}, {a}, None, True
    task._delete_data, task._delete_data_of, task._warned = False, {}, set()
    assert list(task._plan_removal()[False].values()) == [a] and task._success

# A torrent that stays because of a failed list protects its files like any other kept torrent
def test_skipped_torrent_protects_its_files():
    a, copy, kept = pack('a'), single('copy', '/dl/Show'), pack('kept', storage = '/dl/Show/S1', files = ['/dl/Show/S1/x'])
    a = make_torrent('a', content_path = '/dl/Show/S1')
    kept.set_files_loader(fail)
    unrelated = single('unrelated', '/data/z.mkv')
    with_data, without_data, task = plan([a, copy, kept, unrelated], [a, copy, unrelated])
    assert (with_data, without_data) == (['unrelated'], [])

def test_second_pass_checks_against_skipped_torrents():
    # 'skipped' is only unsure because of 'kept'; 'copy' has the same file as 'skipped' and is certain
    skipped = pack('skipped', files = ['/dl/e1.mkv'])
    skipped.set_files_loader(fail)
    kept, copy = single('kept', '/dl/z.mkv'), single('copy', '/dl/e1.mkv')
    with_data, without_data, _ = plan([skipped, kept, copy], [skipped, copy])
    assert with_data == [] and without_data == []

def test_failed_list_is_asked_once_more_before_removing():
    calls = []
    def flaky():
        calls.append(1)
        if len(calls) == 1:
            fail()
        return ['/dl/e1.mkv', '/dl/e2.mkv']
    a, kept = pack(), single()
    a.set_files_loader(flaky)
    assert a.files is None and a.files is None and a.files_error and len(calls) == 1 # not asked again and again
    assert plan([a, kept], [a])[:2] == ([], ['pack'])
    assert len(calls) == 2

# A low-disk rule moves on to another torrent instead of picking the unreadable one forever
def test_free_space_rule_skips_unreadable_torrent():
    bad, kept, good = pack('bad'), single(), single('good', '/data/z.mkv')
    bad.set_files_loader(fail)
    bad.last_activity, good.last_activity, kept.last_activity = 9000, 5000, 1
    task = Task.__new__(Task); task._torrents = [bad, kept, good]; task._mark_shared_files()
    strategy = Strategy('disk', {'remote_free_space': {'min': 5, 'path': '/dl', 'action': 'remove-inactive-seeds'}})
    strategy.execute(status_with_free_space(0), {bad, kept, good}, going_away = set(), freeing = set(), deletes_data = True)
    assert [t.name for t in strategy.remove_list] == ['good']

# ---- Nested folders

@pytest.mark.parametrize('removed, kept', [
    # A folder torrent, and a kept torrent without its own folder saved inside that folder
    (make_torrent('a', content_path = '/dl/Show'), pack('b', ['/dl/Show/S1/e1.mkv', '/dl/Show/S1/e2.mkv'], '/dl/Show/S1')),
    # Two torrents without their own folder, saved in nested folders
    (pack('a', ['/dl/S1/e1.mkv', '/dl/z.mkv']), pack('b', ['/dl/S1/e1.mkv', '/dl/S1/e2.mkv'], '/dl/S1')),
    (pack('a', ['/dl/S1/e1.mkv', '/dl/S1/e2.mkv'], '/dl/S1'), pack('b', ['/dl/S1/e1.mkv', '/dl/z.mkv'])),
])
def test_nested_folders_are_protected_and_grouped(removed, kept):
    assert plan([removed, kept], [removed])[:2] == ([], ['a'])
    task = Task.__new__(Task); task._torrents = [removed, kept]; task._mark_shared_files()
    removed.resolve_shared()
    assert set(removed.share_group) == {removed, kept}

def test_nested_folders_without_common_files():
    a, b = pack('a', ['/dl/x.mkv', '/dl/z.mkv']), pack('b', ['/dl/S1/e1.mkv', '/dl/S1/e2.mkv'], '/dl/S1')
    assert plan([a, b], [a])[0] == ['a']

# ---- Clients

def test_qbittorrent_file_list_errors(requests_mock):
    client = qb(requests_mock)
    url = B + '/api/v2/torrents/files'
    for answer in ({'status_code': 500}, {'status_code': 403}, {'text': '<html>'}, {'exc': requests.exceptions.ReadTimeout}):
        requests_mock.get(url, **answer)
        torrent = Torrent()
        torrent.set_files_loader(lambda: client._files('h', '/dl'))
        assert torrent.files is None and torrent.files_error, answer
    requests_mock.get(url, status_code = 404)             # no longer in the client: has no files, not an error
    torrent = Torrent()
    torrent.set_files_loader(lambda: client._files('h', '/dl'))
    assert torrent.files is None and not torrent.files_error

def deluge_pair(failing):
    # 'b' has a custom name, so only the file lists show that both use the folder 'Show'
    client = Deluge.__new__(Deluge)
    files = {'files': [{'path': 'Show/e1.mkv'}, {'path': 'Show/e2.mkv'}]}
    def call(method, *args):
        if method in failing:
            fail()
        return {h: files for h in args[0]['id']} if method == 'core.get_torrents_status' else files
    client._call = call
    pair = []
    for hash_, name in (('a', 'Show'), ('b', 'Custom name')):
        torrent = make_torrent(name, content_path = '/dl/' + name, save_path = '/dl')
        torrent.hash = hash_
        torrent.set_paths_resolver(lambda t, h = hash_: client._resolve_paths(t, h, '/dl'))
        pair.append(torrent)
    return client, pair

def test_deluge_paths_unknown():
    client, (a, b) = deluge_pair([])
    assert plan([a, b], [a], client)[:2] == ([], ['Show'])                  # protected
    for failing in (['core.get_torrents_status'], ['core.get_torrents_status', 'core.get_torrent_status']):
        client, (a, b) = deluge_pair(failing)
        assert plan([a, b], [a], client)[:2] == ([], [])                    # unknown: not removed now
    client, (a, b) = deluge_pair(['core.get_torrents_status', 'core.get_torrent_status'])
    assert plan([a, b], [a, b], client)[0] == ['Custom name', 'Show']       # nothing is kept: nothing to protect
