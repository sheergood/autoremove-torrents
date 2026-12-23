#-*- coding:utf-8 -*-
# Fixes of version 1.6.10 (see also test_simulation.py)
import os
import pytest
import autoremovetorrents.task as task_module
from autoremovetorrents.task import Task
from fixes_helpers import FakeClient, make_torrent, run_task, GiB
from test_finecomb import disk, at, loose, removed # noqa: F401 (fixture)
from test_unknown_files import plan

# Both torrents reach the same files through links of their own
def test_two_links_to_the_same_folder(disk): # noqa: F811
    for name in ('L1', 'L2'):
        os.makedirs('%s/%s/Show' % (disk, name))
        os.symlink(disk + '/real/Movie', '%s/%s/Show/S1' % (disk, name))
    a, b = [make_torrent(n, content_path = '%s/%s/Show' % (disk, n), files = ['%s/%s/Show/S1/a.mkv' % (disk, n)])
        for n in ('L1', 'L2')]
    assert plan([a, b], [a])[:2] == ([], ['L1'])

# A link file that is reached through two folder names
def test_link_file_with_two_names(disk): # noqa: F811
    os.symlink(disk + '/real/x.mkv', disk + '/real/Movie/link.mkv')
    folder, kept = at('folder', disk, 'real', 'Movie'), at('kept', disk, 'alias', 'Movie', 'link.mkv')
    assert plan([folder, kept], [folder])[:2] == ([], ['folder'])
    assert plan([folder, kept], [kept])[:2] == ([], ['kept'])

# Links to links: every step must stay
def test_chain_of_links(disk): # noqa: F811
    os.symlink('x.mkv', disk + '/real/step.mkv')
    os.symlink('real/step.mkv', disk + '/top.mkv')
    kept, step, target = at('kept', disk, 'top.mkv'), at('step', disk, 'alias', 'step.mkv'), at('target', disk, 'real', 'x.mkv')
    assert plan([kept, step, target], [step, target])[:2] == ([], ['step', 'target'])
    assert plan([kept, step, target], [kept])[0] == ['kept'] # Only takes its own link away

# ---- Removing without data keeps the files

COPIES = {'s1': {'categories': 'A', 'remove': 'size > 0', 'delete_data': False},
    's2': {'categories': 'B', 'remove': 'size > 0', 'delete_data': True}}

def copies(*more):
    return [make_torrent('a', content_path = '/dl/M', category = ['A']),
        make_torrent('b', content_path = '/dl/M', category = ['B'])] + list(more)

def test_data_kept_by_one_strategy_is_not_deleted_by_another(monkeypatch):
    run_task(monkeypatch, copies(make_torrent('other', content_path = '/dl/O', category = ['B'])), COPIES, remove = True)
    assert FakeClient.removed == [(['a', 'b'], False), (['other'], True)]

# ... and is not counted as freed space: the rule picks something else
def test_kept_data_frees_no_space(monkeypatch):
    rules = {'s1': COPIES['s1'], 'disk': {'remote_free_space': {'min': 5, 'path': '/dl', 'action': 'remove-old-seeds'}}}
    task, _ = run_task(monkeypatch, copies(make_torrent('other', content_path = '/dl/O', create_time = 9)), rules,
        remove = True, delete_data = True)
    assert FakeClient.removed == [(['a'], False), (['other'], True)]

# ---- A torrent that can't be removed keeps its files

def test_failed_removal_protects_the_files(monkeypatch):
    stuck = make_torrent('stuck', content_path = None, storage_path = '/dl', files = ['/dl/1', '/dl/2'])
    copy1, copy2 = make_torrent('copy1', content_path = '/dl/1'), make_torrent('copy2', content_path = '/dl/2')
    kept, other = make_torrent('kept', content_path = '/dl/2', category = ['K']), make_torrent('other', content_path = '/dl/O')
    remove = Task._remove_torrents
    def refuse(self):
        FakeClient.fail = {'stuck'}
        return remove(self)
    monkeypatch.setattr(task_module.Task, '_remove_torrents', refuse)
    task, result = run_task(monkeypatch, [stuck, copy1, copy2, kept, other],
        {'s': {'excluded_categories': 'K', 'remove': 'size > 0'}}, remove = True, delete_data = True)
    # 'stuck' and 'copy2' are removed without data because of 'kept'. 'stuck' fails, so 'copy1' must keep its data too
    assert FakeClient.removed == [(['copy2', 'stuck'], False), (['copy1'], False), (['other'], True)]
    assert result is False

# ---- Trackers

@pytest.mark.parametrize('value,matches', [('http://tracker.x.org:2710/', True), ('http://tracker.x.org:9999/', False),
    ('http://tracker.x.org/', True), ('tracker.x.org/announce?passkey=A', True), ('tracker.x.org/announce?passkey=B', False),
    ('tracker.x.org/announce', True)])
def test_tracker_port_and_query(value, matches):
    torrent = make_torrent('t', tracker = ['http://tracker.x.org:2710/announce?passkey=A'])
    assert removed({'trackers': value, 'remove': 'size > 0'}, [torrent]) == (['t'] if matches else [])
