#-*- coding:utf-8 -*-
# Helpers for the tests in this folder
from autoremovetorrents.clientstatus import ClientStatus
from autoremovetorrents.torrent import Torrent
from autoremovetorrents.torrentstatus import TorrentStatus

GiB = 1 << 30

# A complete torrent object; keyword arguments override the defaults
def make_torrent(name, **kw):
    t = Torrent()
    t.hash = name
    t.name = name
    t.category = []
    t.tracker = []
    for key in ('seeder', 'leecher', 'connected_seeder', 'connected_leecher', 'upload_speed', 'download_speed',
            'average_upload_speed', 'average_download_speed', 'uploaded', 'downloaded', 'downloading_time',
            'create_time', 'seeding_time'):
        setattr(t, key, 0)
    t.status = TorrentStatus.Uploading
    t.stalled = False
    t.size = 10 * GiB
    t.ratio = 1.0
    t.progress = 1.0
    t.last_activity = 100
    files = kw.pop('files', None)
    for key, value in kw.items():
        setattr(t, key, value)
    if files is not None:
        t.set_files_loader(lambda: files)
    return t

# Client status reporting `free` bytes of free space
def status_with_free_space(free):
    cs = ClientStatus()
    cs.free_space = lambda path: free
    return cs

# A stand-in for a torrent client, used through Task
class FakeClient(object):
    torrents = {}       # hash -> torrent
    free_space = 0
    removed = []        # (hashes, delete_data) of each remove call
    fail = set()        # hashes whose removal fails

    def __init__(self, host, api_key = None):
        pass
    def login(self, username, password):
        pass
    def version(self):
        return 'fake'
    def api_version(self):
        return 'fake'
    def client_status(self):
        return status_with_free_space(FakeClient.free_space)
    def torrents_list(self):
        return list(FakeClient.torrents)
    def torrent_properties(self, torrent_hash):
        return FakeClient.torrents[torrent_hash]
    def remove_torrents(self, hashes, delete_data):
        FakeClient.removed.append((sorted(hashes), delete_data))
        ok = [h for h in hashes if h not in FakeClient.fail]
        return (ok, [{'hash': h, 'reason': 'refused'} for h in hashes if h in FakeClient.fail])

# Run a task against FakeClient; returns (task, result of execute())
def run_task(monkeypatch, torrents, strategies, remove = False, free_space = 0, **task_conf):
    import autoremovetorrents.task as task_module
    FakeClient.torrents = dict((t.hash, t) for t in torrents)
    FakeClient.free_space = free_space
    FakeClient.removed = []
    FakeClient.fail = set()
    monkeypatch.setattr(task_module, 'qBittorrent', FakeClient)
    monkeypatch.setattr(task_module, 'DATA_REMOVAL_WAIT', 1)
    conf = {'client': 'qbittorrent', 'host': 'http://fake', 'strategies': strategies}
    conf.update(task_conf)
    task = task_module.Task('t', conf, remove)
    return task, task.execute()
