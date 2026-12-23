#-*- coding:utf-8 -*-
# Fixes of version 1.6.9
import os
import pytest
from autoremovetorrents.condition import freespace
from autoremovetorrents.exception.unsupportedproperty import UnsupportedProperty
from autoremovetorrents.task import Task
from autoremovetorrents.util import paths
from autoremovetorrents.util.datacheck import SpaceCounter
from fixes_helpers import make_torrent, GiB
from test_finecomb import disk, at, loose, removed, deluge_torrent, free_rule, no_space # noqa: F401 (fixtures)
from test_unknown_files import plan

# ---- 1. Bind mounts

@pytest.fixture
def mounts(monkeypatch):
    # (id, parent, disk, folder on the disk, mount point)
    def use(*lines):
        text = ''.join('%d %d %s %s %s rw,relatime shared:1 - ext4 /dev/x rw\n' % line for line in lines)
        monkeypatch.setattr(paths, '_read_mountinfo', lambda: text)
        paths.forget_links()
    yield use
    paths.forget_links()

ROOT = (1, 0, '8:1', '/', '/')

def location(path):
    return paths.path_keys(path)[1]

def test_bind_mount_of_the_same_folder(mounts):
    mounts(ROOT, (2, 1, '8:1', '/nowhere/real', '/nowhere/alias'))
    assert location('/nowhere/alias/Movie') == location('/nowhere/real/Movie') != location('/nowhere/other/Movie')
    x, kept = make_torrent('x', content_path = '/nowhere/real/Movie'), make_torrent('kept', content_path = '/nowhere/alias/Movie')
    assert plan([x, kept], [x])[:2] == ([], ['x'])
    assert plan([kept, x], [kept])[:2] == ([], ['kept'])
    packs = loose('pack', '/nowhere/real', 'a', 'b'), loose('kept', '/nowhere/alias', 'b')
    assert plan(packs, packs[:1])[:2] == ([], ['pack'])
    parent = make_torrent('parent', content_path = '/nowhere')
    assert plan([parent, kept], [parent])[:2] == ([], ['parent'])
    task = Task.__new__(Task)
    task._torrents = {x, kept}
    task._mark_shared_files()
    assert set(x.share_group) == {x, kept} # Free their space once

def test_mounted_disk_and_other_mounts(mounts):
    mounts(ROOT, (2, 1, '8:2', '/', '/nowhere/disk'), (3, 1, '8:2', '/torrents', '/nowhere/dl'),
        (4, 1, '8:3', '/', '/nowhere/disk2'), (5, 1, '8:2', '/my\\040files', '/nowhere/my\\040files'))
    assert location('/nowhere/dl/a') == location('/nowhere/disk/torrents/a')
    assert location('/nowhere/disk2/torrents/a') != location('/nowhere/disk/torrents/a')
    assert location('/nowhere/my files/a') == location('/nowhere/disk/my files/a')
    assert location('/nowhere/disk/a') != location('/a')

def test_mount_hidden_by_a_later_mount(mounts):
    mounts(ROOT, (2, 1, '8:2', '/', '/nowhere/a/b'), (3, 1, '8:3', '/', '/nowhere/a'), (4, 3, '8:4', '/', '/nowhere/a'))
    assert location('/nowhere/a/b/x') == '/<8:4>/b/x'

# The mount inside a removed torrent's folder leads to the kept torrent
def test_mount_inside_a_torrent(mounts, disk):
    os.makedirs(disk + '/Show/S1')
    mounts(ROOT, (2, 1, '8:1', disk + '/real/Movie', disk + '/Show/S1'))
    show, kept = make_torrent('show', content_path = disk + '/Show'), at('kept', disk, 'real', 'Movie')
    assert plan([show, kept], [show])[:2] == ([], ['show'])
    assert plan([show, kept], [kept])[:2] == ([], ['kept'])

@pytest.mark.parametrize('text', ['', 'garbage\n', None])
def test_without_a_mount_table(monkeypatch, text):
    def read():
        if text is None:
            raise FileNotFoundError('/proc')
        return text
    monkeypatch.setattr(paths, '_read_mountinfo', read)
    paths.forget_links()
    assert location('/nowhere/a/') == '/nowhere/a'
    paths.forget_links()

# ---- 2. A kept torrent with a link to a folder around the removed files

def test_link_to_a_folder_around_the_files(disk):
    os.makedirs(disk + '/links/Show')
    os.symlink(disk + '/real/Movie', disk + '/links/Show/S1')
    kept = make_torrent('kept', content_path = disk + '/links/Show', files = [disk + '/links/Show/S1/a.mkv'])
    a, b = at('a', disk, 'real', 'Movie', 'a.mkv'), at('b', disk, 'real', 'Movie', 'b.mkv')
    assert plan([a, kept], [a])[:2] == ([], ['a'])
    assert plan([b, kept], [b])[0] == ['b'] # In the same folder, but not used by `kept`
    pack = loose('pack', disk + '/real/Movie', 'a.mkv')
    assert plan([pack, kept], [pack])[:2] == ([], ['pack'])
    kept.set_files_loader(lambda: None) # Unknown: may use it
    assert plan([b, kept], [b])[:2] == ([], ['b'])

# ---- 3. Deluge custom names and unmounted drives

def test_custom_name_is_not_a_missing_drive(tmp_path, no_space): # noqa: F811
    def torrent(files = None):
        t = deluge_torrent(name = 'custom', save_path = str(tmp_path), total_size = 30 * GiB)
        def resolve(t):
            if files is None:
                raise IOError('timed out')
            t.content_path = str(tmp_path / files)
        t.set_paths_resolver(resolve)
        return t
    (tmp_path / 'Real').mkdir()
    assert removed(free_rule(tmp_path), [torrent('Real')]) == ['custom']
    assert removed(free_rule(tmp_path), [torrent()]) == ['custom'] # Not certain: works like before
    assert removed(free_rule(tmp_path), [torrent('Gone')]) == []
    guess = make_torrent('old client', content_path = str(tmp_path / 'custom'), path_is_guess = True)
    assert removed(free_rule(tmp_path), [guess]) == ['old client']

# ---- 4. Ports in trackers, / after categories

@pytest.mark.parametrize('value,matches', [
    ('tracker.x.org', True), ('tracker.x.org:2710', True), ('Tracker.X.org:2710/announce', True), ('tracker.x.org/', True),
    ('tracker.x.org/ann', True), ('tracker.x.org:80', False), ('tracker.x.org/other', False), ('x.org', False),
    ('x.org:2710', False), ('tracker.x.org.evil:2710', False), ('** [DHT] **', False), ('[bad', False),
    ('tracker.x.org:port', False), ('http://tracker.x.org:2710/announce', True), ('http://tracker.x.org/', True)])
def test_tracker_values(value, matches):
    torrent = make_torrent('t', tracker = ['http://tracker.x.org:2710/announce/key', '** [DHT] **x'])
    assert removed({'excluded_trackers': value, 'remove': 'size > 0'}, [torrent]) == ([] if matches else ['t'])
    assert removed({'trackers': value, 'remove': 'size > 0'}, [torrent]) == (['t'] if matches else [])

def test_default_port():
    torrent = make_torrent('t', tracker = ['https://tracker.x.org/announce'])
    assert removed({'excluded_trackers': 'tracker.x.org:443', 'remove': 'size > 0'}, [torrent]) == []

def test_slash_after_a_category():
    torrents = [make_torrent('a', category = ['keep']), make_torrent('b', category = ['keep/x']), make_torrent('c')]
    assert removed({'excluded_categories': 'keep/', 'remove': 'size > 0'}, torrents) == ['c']
    assert removed({'categories': 'keep/', 'remove': 'size > 0'}, torrents) == ['a']

# ---- 5. Deluge and stalled torrents

def test_deluge_stalled():
    torrent = deluge_torrent(label = '')
    for status in ('StalledUpload', 'StalledDownload'):
        with pytest.raises(UnsupportedProperty, match = 'stalled'):
            removed({'excluded_status': status, 'remove': 'size > 0'}, [torrent])
        assert removed({'status': status, 'remove': 'size > 0'}, [torrent]) == []
    assert removed({'excluded_status': 'Uploading', 'remove': 'size > 0'}, [torrent]) == []

# ---- 6. The space of files that are still used through links

@pytest.mark.parametrize('original', ['loose', 'folder', 'single'])
@pytest.mark.parametrize('copy', ['loose', 'folder'])
def test_space_and_plan_agree_about_links(disk, original, copy):
    os.makedirs(disk + '/links/Movie')
    os.symlink(disk + '/real/Movie/a.mkv', disk + '/links/Movie/a.mkv')
    original = {'loose': lambda: loose('o', disk + '/real/Movie', 'a.mkv'), 'folder': lambda: at('o', disk, 'real', 'Movie'),
        'single': lambda: at('o', disk, 'real', 'Movie', 'a.mkv')}[original]()
    copy = loose('c', disk + '/links/Movie', 'a.mkv') if copy == 'loose' else at('c', disk, 'links', 'Movie')
    other = at('other', disk, 'real', 'x.mkv')
    task = Task.__new__(Task)
    task._torrents = {original, copy, other}
    task._mark_shared_files()
    assert SpaceCounter().would_free(original) == 0 and SpaceCounter().would_free(other) > 0
    assert plan([original, copy, other], [original, other])[:2] == (['other'], ['o'])
    both = SpaceCounter()
    both.mark_gone([copy])
    assert both.would_free(original) > 0
