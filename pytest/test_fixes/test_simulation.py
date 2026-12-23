#-*- coding:utf-8 -*-
# Random torrents in folders with symbolic links and mounts: delete what the plan says, for real, and check that
# every torrent that must keep its files still has all of them.
import os
import random
import subprocess
import pytest
from autoremovetorrents import logger
from autoremovetorrents.task import Task
from autoremovetorrents.util.datacheck import SpaceCounter
from fixes_helpers import make_torrent

FILES = ['real/' + f for f in ('a', 'b', 'A/a', 'A/b', 'A/S1/a', 'A/S1/b', 'B/a', 'B/b')] + \
    ['L/Show/x', 'M/Show/x', 'F/Pack/x', 'F/loose/x']
FILE_LINKS = ['F/Pack/l1', 'F/Pack/l2', 'F/loose/l1', 'real/B/l1'] # They lead to random files
FOLDER_LINKS = {'sym': 'real', 'L/Show/S1': 'real/A/S1', 'L/upA': 'real/A'}
MOUNTS = {'bind': 'real', 'bindS': 'real/A/S1', 'M/Show/S1': 'real/A/S1'}
FOLDERS = ['real', 'real/A', 'real/A/S1', 'real/B', 'F/Pack', 'F/loose', 'L/Show', 'M/Show']

class Disk(object):
    def __init__(self, root, links, mounts):
        self.root, self.links, self.mounted = root, links, []
        self.folders = list(FOLDERS)
        for folder in FOLDERS + (list(MOUNTS) if mounts else []):
            os.makedirs(self.path(folder), exist_ok = True)
        if links:
            for link, target in FOLDER_LINKS.items():
                os.symlink(self.path(target), self.path(link))
            self.folders += ['sym', 'sym/A', 'sym/A/S1', 'sym/B', 'L/Show/S1', 'L/upA', 'L/upA/S1']
        if mounts:
            for folder, target in MOUNTS.items():
                command = ['mount', '--bind', self.path(target), self.path(folder)]
                try:
                    subprocess.check_call(command, stderr = subprocess.DEVNULL)
                except (OSError, subprocess.CalledProcessError):
                    self.close()
                    pytest.skip('needs the right to mount')
                self.mounted.append(self.path(folder))
            self.folders += ['bind', 'bind/A', 'bind/A/S1', 'bind/B', 'bindS', 'M/Show/S1']

    def path(self, name):
        return os.path.join(self.root, name)

    def close(self):
        for folder in reversed(self.mounted):
            subprocess.check_call(['umount', folder])

    def reset(self, rnd):
        for link in FILE_LINKS:
            if os.path.lexists(self.path(link)):
                os.unlink(self.path(link))
        for name in FILES:
            if not os.path.exists(self.path(name)):
                with open(self.path(name), 'wb') as f:
                    f.write(b'x' * 4096)
        for link in FILE_LINKS:
            if self.links and rnd.random() < .6:
                os.symlink(self.path(rnd.choice(FILES[:8])), self.path(link))

    def files(self, folder):
        return sorted(os.path.join(root, f) for root, _, names in os.walk(self.path(folder), followlinks = True)
            for f in names)

    def torrent(self, name, rnd):
        kind = rnd.choice(('folder', 'single', 'loose'))
        folder = rnd.choice(self.folders)
        files = self.files(folder)
        if kind == 'single':
            path = rnd.choice(files)
            return make_torrent(name, content_path = path, files = [path])
        files = rnd.sample(files, rnd.randint(min(2, len(files)), len(files)))
        if kind == 'folder':
            torrent = make_torrent(name, content_path = self.path(folder), files = files)
        else:
            torrent = make_torrent(name, content_path = None, storage_path = self.path(folder), files = files)
        return torrent

def fail():
    raise IOError('HTTP 500')

def new_task(torrents, remove, without_data = ()):
    task = Task.__new__(Task)
    task._logger = logger.Logger.register('simulation')
    task._torrents, task._remove = set(torrents), set(remove)
    task._delete_data, task._delete_data_of = True, dict((t.hash, False) for t in without_data)
    task._client, task._success, task._warned = None, True, set()
    return task

@pytest.mark.parametrize('seed', range(3))
@pytest.mark.parametrize('links,mounts', [(False, False), (True, False), (False, True), (True, True)])
def test_no_torrent_loses_files(tmp_path, links, mounts, seed):
    logger.Logger.console_handler.setLevel(100)
    rnd = random.Random(seed)
    disk = Disk(os.path.realpath(str(tmp_path)) + '/disk', links, mounts)
    deleted = 0
    try:
        for _ in range(120):
            disk.reset(rnd)
            torrents = [disk.torrent('t%d' % i, rnd) for i in range(rnd.randint(2, 5))]
            files = dict((t.hash, t.files) for t in torrents)

            # The space count agrees with the plan
            one = rnd.choice(torrents)
            task = new_task(torrents, [one])
            task._mark_shared_files()
            if SpaceCounter().would_free(one) > 0:
                assert one.hash in task._plan_removal()[True], (one.__dict__, torrents)

            removed = rnd.sample(torrents, rnd.randint(1, len(torrents)))
            without_data = [t for t in removed if rnd.random() < .15]
            for torrent in torrents:
                if rnd.random() < .1: # The client can't list its files
                    torrent.set_files_loader(fail)
            task = new_task(torrents, removed, without_data)
            taken = task._plan_removal()[True]
            for hash_ in taken:
                for path in files[hash_]:
                    if os.path.lexists(path):
                        os.unlink(path)
            for torrent in torrents:
                if torrent not in task._remove or torrent in without_data:
                    lost = [f for f in files[torrent.hash] if not os.path.exists(f)]
                    assert lost == [], (files[torrent.hash], [files[h] for h in taken])
            deleted += len(taken)
    finally:
        disk.close()
    assert deleted > 60 # Not just too careful to delete anything
