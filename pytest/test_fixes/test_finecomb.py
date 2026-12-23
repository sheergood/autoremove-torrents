#-*- coding:utf-8 -*-
# Fixes of version 1.6.8
import os
import time
import pytest
from autoremovetorrents.client.deluge import Deluge
from autoremovetorrents.client.qbittorrent import qBittorrent
from autoremovetorrents.condition import freespace
from autoremovetorrents.exception.connectionfailure import ConnectionFailure
from autoremovetorrents.exception.unsupportedproperty import UnsupportedProperty
from autoremovetorrents.strategy import Strategy
from autoremovetorrents.task import Task
from fixes_helpers import FakeClient, make_torrent, run_task, status_with_free_space, GiB
from test_unknown_files import plan

def removed(conf, torrents, free = 0):
    strategy = Strategy('s', conf)
    strategy.execute(status_with_free_space(free), set(torrents))
    return sorted(t.name for t in strategy.remove_list)

# ---- 1. Symbolic links

@pytest.fixture
def disk(tmp_path):
    root = os.path.realpath(str(tmp_path))
    for path in ('real/Movie/a.mkv', 'real/Movie/b.mkv', 'real/x.mkv'):
        path = os.path.join(root, path)
        os.makedirs(os.path.dirname(path), exist_ok = True)
        with open(path, 'wb') as f:
            f.write(b'x' * 8192)
    os.symlink('real', os.path.join(root, 'alias'))
    return root

def at(name, *path, **kw):
    path = os.path.join(*path)
    files = [os.path.join(path, f) for f in sorted(os.listdir(path))] if os.path.isdir(path) else [path]
    return make_torrent(name, content_path = path, files = files, **kw)

def loose(name, folder, *files):
    return make_torrent(name, content_path = None, storage_path = folder, files = [os.path.join(folder, f) for f in files])

@pytest.mark.parametrize('mine,other', [('alias', 'real'), ('real', 'alias')])
def test_save_path_through_a_link(disk, mine, other):
    folder, folder_kept = at('folder', disk, mine, 'Movie'), at('kept', disk, other, 'Movie')
    assert plan([folder, folder_kept], [folder])[:2] == ([], ['folder'])
    assert plan([folder, folder_kept], [folder, folder_kept])[0] == ['folder', 'kept'] # Both go: data too
    single, single_kept = at('single', disk, mine, 'x.mkv'), at('kept', disk, other, 'x.mkv')
    assert plan([single, single_kept], [single])[:2] == ([], ['single'])
    pack, inside = loose('pack', disk + '/' + mine + '/Movie', 'a.mkv', 'b.mkv'), at('kept', disk, other, 'Movie', 'a.mkv')
    assert plan([pack, inside], [pack])[:2] == ([], ['pack'])
    assert plan([inside, pack], [inside])[:2] == ([], ['kept'])
    pack2 = loose('pack2', disk + '/' + other + '/Movie', 'b.mkv')
    assert plan([pack, pack2], [pack])[:2] == ([], ['pack'])
    unrelated = at('unrelated', disk, other, 'x.mkv')
    assert plan([folder, unrelated], [folder])[0] == ['folder']

# A cross-seed made of links to the files of another torrent
def test_kept_torrent_made_of_links(disk):
    os.makedirs(disk + '/links/Movie')
    os.symlink(disk + '/real/Movie/a.mkv', disk + '/links/Movie/a.mkv')
    original, links = at('original', disk, 'real', 'Movie'), at('links', disk, 'links', 'Movie')
    assert plan([original, links], [original])[:2] == ([], ['original'])
    assert plan([original, links], [links])[0] == ['links'] # Only deletes the links
    packed = loose('packed', disk + '/links/Movie', 'a.mkv')
    assert plan([original, packed], [original])[:2] == ([], ['original'])
    pack = loose('pack', disk + '/real/Movie', 'a.mkv')
    assert plan([pack, links], [pack])[:2] == ([], ['pack'])
    # Removing the original alone frees nothing
    rule = {'free_space': {'min': 1e6, 'path': disk, 'action': 'remove-old-seeds'}}
    for copies in ((original, links), (links, original)):
        task = Task.__new__(Task)
        task._torrents = set(copies)
        task._mark_shared_files()
        original.resolve_shared()
        assert set(original.share_group) == {original, links}
    assert removed(rule, [original]) == []

# Files deleted through a link to a folder are the real files
def test_removed_torrent_with_a_linked_folder(disk):
    os.makedirs(disk + '/links/Show')
    os.symlink(disk + '/real/Movie', disk + '/links/Show/S1')
    mine = make_torrent('mine', content_path = disk + '/links/Show', files = [disk + '/links/Show/S1/a.mkv'])
    for kept in (at('kept', disk, 'real', 'Movie'), loose('kept', disk + '/real/Movie', 'a.mkv')):
        assert plan([mine, kept], [mine])[:2] == ([], ['mine'])

def test_linked_copies_free_their_space_once(disk):
    a, b = at('a', disk, 'real', 'Movie', create_time = 1), at('b', disk, 'alias', 'Movie', create_time = 2)
    task = Task.__new__(Task)
    task._torrents = {a, b}
    task._mark_shared_files()
    assert set(a.share_group) == {a, b} == set(b.share_group)

# Paths of a client on another machine are compared as text, as before
def test_paths_that_are_not_on_this_machine():
    a, b = make_torrent('a', content_path = 'D:\\dl\\Show'), make_torrent('b', content_path = 'd:/DL/show/x.mkv')
    assert plan([a, b], [a])[:2] == ([], ['a'])
    c, d = make_torrent('c', content_path = '/nowhere/Show'), make_torrent('d', content_path = '/nowhere/Show 2')
    assert plan([c, d], [c])[0] == ['c']

# ---- 2. Deluge without the Label plugin

def deluge_torrent(**status):
    client = Deluge('127.0.0.1')
    client._last_refresh = time.time()
    client._torrent_cache = {'h': dict(dict(hash = 'h', name = 'keep me', trackers = [], state = 'Seeding', total_size = GiB,
        ratio = 1, total_uploaded = 1, all_time_download = 1, time_added = 1, seeding_time = 9, active_time = 2,
        finished_time = 1, upload_payload_rate = 0, download_payload_rate = 0, total_seeds = 1, num_seeds = 1,
        total_peers = 1, num_peers = 1, progress = 100, save_path = '/dl'), **status)}
    return client.torrent_properties('h')

def test_deluge_label_plugin():
    rule = {'excluded_categories': 'keep', 'remove': 'size > 0'}
    assert removed(rule, [deluge_torrent(label = 'keep')]) == []
    assert removed(rule, [deluge_torrent(label = '')]) == ['keep me'] # Plugin on, no label
    with pytest.raises(UnsupportedProperty, match = 'Label plugin'):
        removed(rule, [deluge_torrent()])
    assert removed({'categories': 'keep', 'remove': 'size > 0'}, [deluge_torrent()]) == []
    assert removed({'remove': 'size > 0'}, [deluge_torrent()]) == ['keep me'] # No category filter: not needed

# ---- 3. Subcategories

@pytest.mark.parametrize('category,is_removed', [('keep', False), ('keep/movies', False), ('Keep/Movies/4k', False),
    ('keepers', True), ('other/keep', True), ('', True)])
def test_excluded_category_covers_its_subcategories(category, is_removed):
    torrent = make_torrent('t', category = [category] if category else [])
    assert removed({'excluded_categories': 'keep', 'remove': 'size > 0'}, [torrent]) == (['t'] if is_removed else [])

# Choosing torrents to remove stays exact: an update must not remove more than before
def test_category_does_not_choose_its_subcategories():
    torrents = [make_torrent('a', category = ['TL']), make_torrent('b', category = ['TL/movies'])]
    assert removed({'categories': 'TL', 'remove': 'size > 0'}, torrents) == ['a']

# ---- 4. Stopped = Paused

@pytest.mark.parametrize('state', ['stoppedUP', 'stoppedDL', 'pausedUP', 'pausedDL'])
def test_stopped_means_paused(state):
    torrents = [make_torrent('stopped', status = qBittorrent._judge_status(state)), make_torrent('seeding')]
    assert removed({'excluded_status': 'Stopped', 'remove': 'size > 0'}, torrents) == ['seeding']
    assert removed({'status': 'stopped', 'remove': 'size > 0'}, torrents) == ['stopped']

# ---- 5. free_space on a drive that isn't mounted

def free_rule(path):
    return {'free_space': {'min': 25, 'path': str(path), 'action': 'remove-old-seeds'}}

@pytest.fixture
def no_space(monkeypatch):
    monkeypatch.setattr(freespace, 'disk_usage_', lambda path: {'total': 0, 'used': 0, 'free': 0})

def test_free_space_of_an_unmounted_drive(tmp_path, no_space):
    mount_point = tmp_path / 'disk'
    mount_point.mkdir()
    torrents = [make_torrent('t%d' % i, content_path = '%s/t%d' % (mount_point, i)) for i in range(4)]
    assert removed(free_rule(mount_point), torrents) == []
    # A torrent on another disk doesn't make an empty mount point trustworthy
    assert removed(free_rule(mount_point), torrents + [make_torrent('other', content_path = __file__)]) == []

def test_free_space_with_missing_torrents_on_a_mounted_drive(tmp_path, no_space):
    (tmp_path / 'new.mkv.!qB').write_bytes(b'x' * 8192)
    dead = make_torrent('dead', content_path = str(tmp_path / 'dead'))
    new = make_torrent('new', content_path = str(tmp_path / 'new.mkv'), create_time = 5)
    assert 'dead' in removed(free_rule(tmp_path), [dead, new])
    other = make_torrent('other', content_path = __file__, files = [__file__])
    assert 'other' in removed(free_rule(tmp_path), [dead, other])

# The client's paths aren't visible here (e.g. it runs in a container), or path is /
def test_free_space_without_visible_torrents(tmp_path, no_space):
    torrents = [make_torrent('t%d' % i, content_path = '/nowhere/t%d' % i) for i in range(4)]
    assert len(removed(free_rule(tmp_path), torrents)) == 3
    assert len(removed(free_rule('/'), torrents)) == 3

# ---- 6. Torrents added during the run

RULE = {'s': {'categories': 'rm', 'remove': 'size > 0'}}

def late(monkeypatch, *arrivals):
    calls = []
    def torrents_list(self):
        calls.append(1)
        for torrent in arrivals[len(calls) - 2:len(calls) - 1] if len(calls) > 1 else ():
            FakeClient.torrents[torrent.hash] = torrent
        return list(FakeClient.torrents)
    monkeypatch.setattr(FakeClient, 'torrents_list', torrents_list)
    return calls

def test_cross_seed_added_during_the_run(monkeypatch):
    old = make_torrent('old', content_path = '/dl/Movie', category = ['rm'])
    unrelated = make_torrent('unrelated', content_path = '/dl/Other', category = ['rm'])
    late(monkeypatch, make_torrent('something', content_path = '/dl/New', category = ['rm']),
        make_torrent('copy', content_path = '/dl/Movie', category = ['rm']))
    run_task(monkeypatch, [old, unrelated], RULE, remove = True, delete_data = True)
    # The new ones aren't removed in this run, and protect their files
    assert sorted(FakeClient.removed) == [(['old'], False), (['unrelated'], True)]

def test_list_is_only_read_again_to_delete_data(monkeypatch):
    calls = late(monkeypatch)
    run_task(monkeypatch, [make_torrent('old', category = ['rm'])], RULE, remove = True)
    assert len(calls) == 1 and FakeClient.removed == [(['old'], False)]

def test_nothing_is_deleted_when_the_list_cannot_be_read_again(monkeypatch):
    calls = []
    def torrents_list(self):
        calls.append(1)
        if len(calls) > 1:
            raise ConnectionFailure('timed out')
        return list(FakeClient.torrents)
    monkeypatch.setattr(FakeClient, 'torrents_list', torrents_list)
    with pytest.raises(ConnectionFailure):
        run_task(monkeypatch, [make_torrent('old', category = ['rm'])], RULE, remove = True, delete_data = True)
    assert FakeClient.removed == []

# ---- 7. Equal torrents

@pytest.mark.parametrize('action', ['remove-old-seeds', 'remove-new-seeds', 'remove-big-seeds', 'remove-small-seeds',
    'remove-active-seeds', 'remove-inactive-seeds', 'remove-slow-upload-seeds', 'remove-fast-upload-seeds'])
@pytest.mark.parametrize('rule', [{'maximum_number': {'limit': 4}}, {'seed_size': {'limit': 45}},
    {'remote_free_space': {'min': 15, 'path': '/dl'}}])
def test_equal_torrents_are_always_removed_in_the_same_order(action, rule):
    name = list(rule)[0]
    answers = set()
    for _ in range(20):
        torrents = [make_torrent('t%d' % i, create_time = 1000) for i in range(6)]
        answers.add(tuple(removed({name: dict(rule[name], action = action)}, torrents)))
    assert len(answers) == 1 and len(answers.pop()) == 2

def test_equal_torrents_oldest_first():
    torrents = [make_torrent('t%d' % i, create_time = 100 - i) for i in range(6)]
    assert removed({'maximum_number': {'limit': 4, 'action': 'remove-big-seeds'}}, torrents) == ['t4', 't5']
