#-*- coding:utf-8 -*-
# Free space accounting, cross-seed protection and the removal checks
import os
import pytest
from autoremovetorrents.strategy import Strategy
from autoremovetorrents.task import Task
from autoremovetorrents.util.datacheck import SpaceCounter, freed_bytes
from autoremovetorrents.util.paths import path_key, is_inside
from fixes_helpers import make_torrent, status_with_free_space, run_task, FakeClient, GiB

MiB = 1 << 20
SEED_WINDOW = {'remove': 'seeding_time > 10800'}

def disk_guard(min_mib, action = 'remove-inactive-seeds'):
    return {'remote_free_space': {'min': min_mib / 1024.0, 'path': '/x', 'action': action}}

def write(path, size):
    os.makedirs(os.path.dirname(str(path)), exist_ok = True)
    with open(str(path), 'wb') as f:
        f.write(os.urandom(size))
    return str(path)

def file_torrent(name, path, **kw):
    return make_torrent(name, content_path = path, files = [path], size = os.path.getsize(path), **kw)

def names(torrents):
    return sorted(t.name for t in torrents)

# ---- what removing a torrent frees
def test_freed_bytes_uses_only_the_torrents_own_files(tmp_path):
    rar = write(tmp_path / 'A' / 'movie.rar', 200 * 1024)
    extracted = write(tmp_path / 'A' / 'movie.mkv', 500 * 1024)      # not part of the torrent
    os.link(extracted, str(tmp_path / 'library.mkv'))
    torrent = make_torrent('a', content_path = str(tmp_path / 'A'), files = [rar], size = 200 * 1024)
    assert 150 * 1024 < freed_bytes(torrent) < 300 * 1024

def test_freed_bytes_skips_hard_links_and_missing_files(tmp_path):
    linked = write(tmp_path / 'linked.mkv', 300 * 1024)
    os.link(linked, str(tmp_path / 'library.mkv'))
    assert freed_bytes(file_torrent('linked', linked)) == 0
    missing = make_torrent('missing', content_path = str(tmp_path / 'gone.bin'), storage_path = str(tmp_path),
        files = [str(tmp_path / 'gone.bin')])
    assert freed_bytes(missing) == 0

def test_freed_bytes_falls_back_to_size_when_files_are_not_visible():
    assert freed_bytes(make_torrent('remote', content_path = '/nonexistent/x', size = 12345)) == 12345

def test_freed_bytes_only_counts_the_measured_disk(tmp_path):
    f = write(tmp_path / 'f.bin', 100 * 1024)
    torrent = file_torrent('a', f)
    assert freed_bytes(torrent, os.stat(f).st_dev) > 0
    assert freed_bytes(torrent, os.stat(f).st_dev + 12345) == 0

# ---- cross-seeds: the space is freed once, when the last copy goes
def cross_seed_pair(tmp_path):
    shared = write(tmp_path / 'shared.mkv', 6 * MiB)
    a, b = file_torrent('A', shared), file_torrent('B', shared)
    task = Task.__new__(Task); task._torrents = {a, b}; task._mark_shared_files()
    return a, b

def test_cross_seed_space_is_counted_once(tmp_path):
    a, b = cross_seed_pair(tmp_path)
    assert a.shares_files and b.shares_files and set(a.share_group) == {a, b}
    counter = SpaceCounter()
    assert counter.would_free(a) == 0                 # B still needs the files
    counter.mark_gone([a, b])
    assert counter.credit(a) >= 6 * MiB
    assert counter.credit(b) == 0                     # already counted

def test_cross_seed_removed_without_data_no_longer_blocks_the_space(tmp_path):
    a, b = cross_seed_pair(tmp_path)
    counter = SpaceCounter()
    counter.mark_gone([a])                            # A is removed without its data
    assert counter.credit(b) >= 6 * MiB               # B deletes the files

def test_nested_and_unrelated_paths_are_grouped_correctly(tmp_path):
    pack = make_torrent('pack', content_path = str(tmp_path / 'Show'))
    episode = make_torrent('episode', content_path = str(tmp_path / 'Show' / 'e1.mkv'))
    other = make_torrent('other', content_path = str(tmp_path / 'Show 2'))
    magnet = make_torrent('magnet', content_path = None)   # no metadata yet
    task = Task.__new__(Task); task._torrents = {pack, episode, other, magnet}; task._mark_shared_files()
    assert set(pack.share_group) == {pack, episode}
    assert not getattr(other, 'shares_files', False) and not getattr(magnet, 'shares_files', False)

def test_loose_file_torrents_are_grouped_on_demand(tmp_path):
    e1 = write(tmp_path / 'dl' / 'e1.mkv', MiB)
    e2 = write(tmp_path / 'dl' / 'e2.mkv', MiB)
    folder = str(tmp_path / 'dl')
    loads = []
    pack = make_torrent('pack', content_path = None, storage_path = folder, size = 2 * MiB)
    pack.set_files_loader(lambda: loads.append('pack') or [e1, e2])
    single = file_torrent('single', e1)
    alone = file_torrent('alone', write(tmp_path / 'dl' / 'z.mkv', MiB))
    task = Task.__new__(Task); task._torrents = {pack, single, alone}; task._mark_shared_files()
    assert loads == []                                # nothing is requested until it is needed
    counter = SpaceCounter()
    assert counter.would_free(pack) == 0              # 'single' still uses e1.mkv
    assert set(pack.share_group) == {pack, single}
    assert counter.would_free(alone) >= MiB

# A pack of loose files overlapping two single-file torrents is one group of three,
# whichever torrent is asked about first
@pytest.mark.parametrize('order', [(0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0)])
def test_loose_file_group_does_not_depend_on_order(order):
    def build():
        pack = make_torrent('pack', content_path = None, storage_path = '/dl', files = ['/dl/e1.mkv', '/dl/e2.mkv'])
        single1 = make_torrent('single1', content_path = '/dl/e1.mkv', storage_path = '/dl', files = ['/dl/e1.mkv'])
        single2 = make_torrent('single2', content_path = '/dl/e2.mkv', storage_path = '/dl', files = ['/dl/e2.mkv'])
        other = make_torrent('other', content_path = '/dl/z.mkv', storage_path = '/dl', files = ['/dl/z.mkv'])
        task = Task.__new__(Task); task._torrents = [pack, single1, single2, other]; task._mark_shared_files()
        return [pack, single1, single2], other
    torrents, other = build()
    torrents[order[0]].resolve_shared()                # only the first one is asked about
    for torrent in torrents:
        assert set(torrent.share_group) == set(torrents)
    assert not getattr(other, 'shares_files', False)

    # 'pack' leaves through another condition and 'single2' stays: e2.mkv is still in use,
    # so removing 'single1' must not be counted as freeing the whole pack
    torrents, other = build()
    pack, single1, single2 = torrents
    counter = SpaceCounter()
    counter.mark_gone([pack])
    assert counter.would_free(single1) == 0
    counter.mark_gone([single1])
    assert counter.would_free(single2) > 0             # the last one frees the space

# Chains are followed: a - b share one file, b - c another
def test_loose_file_chain_is_one_group():
    a = make_torrent('a', content_path = None, storage_path = '/dl', files = ['/dl/1.mkv', '/dl/2.mkv'])
    b = make_torrent('b', content_path = None, storage_path = '/dl', files = ['/dl/2.mkv', '/dl/3.mkv'])
    c = make_torrent('c', content_path = None, storage_path = '/dl', files = ['/dl/3.mkv', '/dl/4.mkv'])
    d = make_torrent('d', content_path = None, storage_path = '/dl', files = ['/dl/9.mkv'])
    task = Task.__new__(Task); task._torrents = [a, b, c, d]; task._mark_shared_files()
    a.resolve_shared()
    assert set(a.share_group) == set(c.share_group) == {a, b, c}
    d.resolve_shared()
    assert not getattr(d, 'shares_files', False)

@pytest.mark.parametrize('mine, other, shared', [
    ('/dl/Show', '/dl/Show', True),
    ('/dl/Show', '/dl/Show/e1.mkv', True),
    ('/dl/Show/e1.mkv', '/dl/Show', True),
    ('/dl/Show', '/dl/Show 2', False),
    ('/dl/Show', '/dl/Other', False),
    (r'D:\T\Pack', r'D:\T\Pack\Sub\e1.mkv', True),      # Windows client checked from anywhere
    (r'D:\Downloads\X', r'd:\downloads\x', True),
    (r'D:\T\Pack', r'D:\T\Pack 2', False),
])
def test_shared_content_paths(mine, other, shared):
    result = Task._shares_files(make_torrent('a', content_path = mine), [make_torrent('b', content_path = other)])
    assert (result is not None) == shared

@pytest.mark.parametrize('mine, other, shared', [
    (dict(content_path = None, storage_path = '/dl', files = ['/dl/e1.mkv', '/dl/e2.mkv']), dict(content_path = '/dl/e1.mkv'), True),
    (dict(content_path = None, storage_path = '/dl', files = ['/dl/e1.mkv']), dict(content_path = '/dl/x.mkv'), False),
    (dict(content_path = None, storage_path = '/dl', files = ['/dl/e1.mkv']), dict(content_path = None, storage_path = '/dl', files = ['/dl/e1.mkv', '/dl/e3.mkv']), True),
    (dict(content_path = None, storage_path = '/dl', files = ['/dl/e1.mkv']), dict(content_path = None, storage_path = '/dl', files = ['/dl/e9.mkv']), False),
    (dict(content_path = '/dl/e1.mkv'), dict(content_path = None, storage_path = '/dl', files = ['/dl/e1.mkv']), True),
    (dict(content_path = '/dl/e1.mkv'), dict(content_path = None, storage_path = '/dl', files = ['/dl/e2.mkv']), False),
])
def test_shared_loose_files(mine, other, shared):
    assert (Task._shares_files(make_torrent('a', **mine), [make_torrent('b', **other)]) is not None) == shared

def test_path_keys():
    assert path_key('/dl/Show/') == '/dl/Show'
    assert path_key('D:\\Torrents\\Pack\\') == 'd:/torrents/pack'
    assert is_inside(path_key('D:\\Movie'), path_key('D:\\'))
    assert not is_inside('/dl/Show 2', '/dl/Show')

# ---- free space and count limits don't remove more than needed
def test_space_already_freed_by_another_condition_is_counted():
    strategy = Strategy('s', {'ratio': 2, 'remote_free_space': {'min': 10, 'path': '/x', 'action': 'remove-old-seeds'}})
    strategy.execute(status_with_free_space(5 * GiB), {make_torrent('high_ratio', ratio = 5, create_time = 2),
        make_torrent('old', create_time = 1), make_torrent('new', create_time = 3)})
    assert names(strategy.remove_list) == ['high_ratio']

def test_space_already_freed_by_another_strategy_is_counted(monkeypatch):
    torrents = [make_torrent('seeded', seeding_time = 20000), make_torrent('idle', last_activity = 9999), make_torrent('fresh')]
    strategies = {'seed_window': SEED_WINDOW, 'disk_guard': disk_guard(10 * 1024)}
    task, _ = run_task(monkeypatch, torrents, strategies, free_space = 5 * GiB, delete_data = True)
    assert names(task.get_removed_torrents()) == ['seeded']

def test_torrents_removed_without_data_free_nothing(monkeypatch):
    torrents = [make_torrent('seeded', seeding_time = 20000), make_torrent('idle', last_activity = 9999), make_torrent('fresh')]
    strategies = {'seed_window': dict(SEED_WINDOW, delete_data = False), 'disk_guard': disk_guard(10 * 1024)}
    task, _ = run_task(monkeypatch, torrents, strategies, free_space = 5 * GiB, delete_data = True)
    assert names(task.get_removed_torrents()) == ['idle', 'seeded']

def test_healthy_disk_measures_nothing():
    loads = []
    torrents = set()
    for i in range(50):
        t = make_torrent('t%d' % i, content_path = '/', create_time = i)
        t.set_files_loader(lambda: loads.append(1) or [])
        torrents.add(t)
    strategy = Strategy('s', {'remote_free_space': {'min': 250, 'path': '/x', 'action': 'remove-old-seeds'}})
    strategy.execute(status_with_free_space(1024 * GiB), torrents)
    assert strategy.remove_list == set() and loads == []

def test_hard_linked_torrent_is_not_removed_to_free_space(tmp_path):
    linked = write(tmp_path / 'linked.mkv', 1024)
    os.link(linked, str(tmp_path / 'library.mkv'))
    strategy = Strategy('s', {'remote_free_space': {'min': 10, 'path': '/x', 'action': 'remove-old-seeds'}})
    strategy.execute(status_with_free_space(5 * GiB), {file_torrent('hardlinked', linked, create_time = 1),
        make_torrent('normal', create_time = 2)})
    assert names(strategy.remove_list) == ['normal']

def test_unknown_free_space_removes_nothing():
    for free in (None, -1):
        strategy = Strategy('s', {'remote_free_space': {'min': 10, 'path': '/x', 'action': 'remove-old-seeds'}})
        strategy.execute(status_with_free_space(free), {make_torrent('a')})
        assert strategy.remove_list == set()

def test_count_limit_ignores_torrents_already_removed(monkeypatch):
    torrents = [make_torrent('seeded', seeding_time = 20000, create_time = 5), make_torrent('x1', create_time = 1),
        make_torrent('x2', create_time = 2)]
    strategies = {'a': SEED_WINDOW, 'b': {'maximum_number': {'limit': 2, 'action': 'remove-old-seeds'}}}
    task, _ = run_task(monkeypatch, torrents, strategies)
    assert names(task.get_removed_torrents()) == ['seeded']

def test_cross_seeds_rotated_together_free_their_space(tmp_path, monkeypatch):
    shared = write(tmp_path / 'shared.mkv', 6 * MiB)
    other = write(tmp_path / 'other.mkv', 4 * MiB)
    torrents = [file_torrent('A', shared, seeding_time = 20000), file_torrent('B', shared, seeding_time = 20000),
        file_torrent('C', other, last_activity = 999)]
    task, _ = run_task(monkeypatch, torrents, {'seed_window': SEED_WINDOW, 'disk_guard': disk_guard(5)}, delete_data = True)
    assert names(task.get_removed_torrents()) == ['A', 'B']

def test_single_cross_seed_copy_is_not_removed_to_free_space(tmp_path, monkeypatch):
    shared = write(tmp_path / 'shared.mkv', 6 * MiB)
    other = write(tmp_path / 'other.mkv', 4 * MiB)
    torrents = [file_torrent('A', shared, seeding_time = 20000, last_activity = 50), file_torrent('B', shared, last_activity = 1),
        file_torrent('C', other, last_activity = 999)]
    task, _ = run_task(monkeypatch, torrents, {'seed_window': SEED_WINDOW, 'disk_guard': disk_guard(3)}, delete_data = True)
    assert names(task.get_removed_torrents()) == ['A', 'C']

# ---- the removal itself
def test_cross_seed_is_removed_without_its_data(tmp_path, monkeypatch):
    shared = write(tmp_path / 'shared.mkv', MiB)
    torrents = [file_torrent('remove_me', shared, ratio = 5), file_torrent('keep_me', shared, ratio = 0)]
    task, ok = run_task(monkeypatch, torrents, {'s': {'ratio': 1}}, remove = True, delete_data = True)
    assert ok is True and FakeClient.removed == [(['remove_me'], False)]

def test_both_cross_seed_copies_removed_delete_the_data(tmp_path, monkeypatch):
    shared = write(tmp_path / 'shared.mkv', MiB)
    torrents = [file_torrent('a', shared, ratio = 5), file_torrent('b', shared, ratio = 5)]
    run_task(monkeypatch, torrents, {'s': {'ratio': 1}}, remove = True, delete_data = True)
    assert FakeClient.removed == [(['a', 'b'], True)]

def test_delete_data_per_strategy(monkeypatch):
    torrents = [make_torrent('keep_files', category = ['archive'], ratio = 5, content_path = None),
        make_torrent('delete_files', category = ['tv'], ratio = 5, content_path = None)]
    strategies = {'a': {'categories': 'archive', 'ratio': 1, 'delete_data': False}, 'b': {'categories': 'tv', 'ratio': 1}}
    run_task(monkeypatch, torrents, strategies, remove = True, delete_data = True)
    assert sorted(FakeClient.removed) == [(['delete_files'], True), (['keep_files'], False)]

def test_refused_removal_fails_the_task(monkeypatch):
    import autoremovetorrents.task as task_module
    torrents = [make_torrent('a', ratio = 5, content_path = None)]
    FakeClient.torrents = {'a': torrents[0]}; FakeClient.removed = []; FakeClient.fail = {'a'}
    monkeypatch.setattr(task_module, 'qBittorrent', FakeClient)
    task = task_module.Task('t', {'client': 'qbittorrent', 'host': 'http://fake', 'strategies': {'s': {'ratio': 1}}}, True)
    assert task.execute() is False

def test_view_mode_removes_nothing(monkeypatch):
    task, ok = run_task(monkeypatch, [make_torrent('a', ratio = 5, content_path = None)], {'s': {'ratio': 1}}, remove = False)
    assert ok is True and FakeClient.removed == [] and names(task.get_removed_torrents()) == ['a']

class LogClient(object):
    def __init__(self, errors):
        self._errors = errors
    def data_removal_errors(self, context, torrent_names):
        return dict((n, m) for n, m in self._errors.items() if n in torrent_names)

def check_removed(monkeypatch, torrents, records, errors):
    import autoremovetorrents.task as task_module
    from autoremovetorrents import logger
    monkeypatch.setattr(task_module, 'DATA_REMOVAL_WAIT', 1)
    task = Task.__new__(Task)
    task._client = LogClient(errors); task._success = True; task._logger = logger.Logger.register('test')
    task._check_data_removed(torrents, records, object())
    return task._success

def test_extra_files_left_in_the_folder_are_not_a_failure(tmp_path, monkeypatch):
    extra = write(tmp_path / 'Pack' / 'extracted.mkv', 10)
    torrent = make_torrent('Pack')
    records = {'Pack': {'paths': [os.path.dirname(extra)], 'own': [str(tmp_path / 'Pack' / 'a.mkv')]}}
    errors = {'Pack': 'Removed torrent but failed to delete its content and/or partfile. Torrent: "Pack". Error: "Directory not empty"'}
    assert check_removed(monkeypatch, {'Pack': torrent}, records, errors) is True

def test_own_files_left_with_an_error_is_a_failure(tmp_path, monkeypatch):
    stuck = write(tmp_path / 'stuck.mkv', 10)
    records = {'h': {'paths': [stuck], 'own': [stuck]}}
    errors = {'X': 'Failed to remove torrent content. Torrent: "X". Error: "Permission denied"'}
    assert check_removed(monkeypatch, {'h': make_torrent('X')}, records, errors) is False

def test_same_named_torrents_do_not_hide_an_error(tmp_path, monkeypatch):
    stuck = write(tmp_path / 'b' / 'X.mkv', 10)
    torrents = {'h1': make_torrent('X'), 'h2': make_torrent('X')}
    records = {'h1': {'paths': [str(tmp_path / 'a')], 'own': [str(tmp_path / 'a' / 'X.mkv')]},
        'h2': {'paths': [os.path.dirname(stuck)], 'own': [stuck]}}
    errors = {'X': 'Failed to remove torrent content. Torrent: "X". Error: "Permission denied"'}
    assert check_removed(monkeypatch, torrents, records, errors) is False
