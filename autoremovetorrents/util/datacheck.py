# -*- coding:utf-8 -*-
# Check, on the machine running autoremove-torrents, whether a removed torrent's files are really gone.
# Only works when the client's paths are visible here (e.g. autoremove-torrents runs on the seedbox itself).
import os

# Return (number of files, total bytes) under path that have other hard links,
# e.g. copies imported into a Sonarr/Radarr library. Deleting the torrent won't free that space.
def hardlinked_files(path, max_files = 100000):
    count, size, seen = 0, 0, 0
    for file_path in _walk_files(path):
        seen += 1
        if seen > max_files:
            break
        try:
            st = os.lstat(file_path)
        except OSError:
            continue
        if st.st_nlink > 1:
            count += 1
            size += st.st_size
    return count, size

# Return up to `limit` files that still exist under path, and the total number of them
def remaining_files(path, limit = 5, max_count = 10000):
    files = []
    total = 0
    for file_path in _walk_files(path):
        total += 1
        if len(files) < limit:
            files.append(file_path)
        if total >= max_count:
            break
    return files, total

# Bytes that removing the torrent (with its data) actually frees on the disk `device` (any disk if None).
# Measured on the torrent's own files when they are visible here: space really used on disk, not counting
# files with other hard links (e.g. a Sonarr/Radarr library copy), missing files or files on other disks.
# A torrent that shares its files with another torrent (cross-seeding) frees nothing.
# When the files aren't visible from this machine, the torrent's size is used.
# ignore_shared: measure the files even if other torrents use them too (used when all of them are removed)
def freed_bytes(torrent, device = None, ignore_shared = False):
    cache = torrent.__dict__.setdefault('_freed_cache', {})
    key = (device, ignore_shared)
    if key not in cache:
        cache[key] = _freed_bytes(torrent, device, ignore_shared)
    return cache[key]

def _freed_bytes(torrent, device, ignore_shared):
    size = getattr(torrent, 'size', 0) or 0
    if getattr(torrent, 'shares_files', False) and not ignore_shared:
        return 0
    places = [getattr(torrent, k, None) for k in ('root_path', 'content_path', 'storage_path')]
    if not any(p and os.path.exists(p) for p in places):
        return size
    try:
        torrent.resolve_paths() # Exact files where the client needs a request for them
    except Exception:
        pass
    try:
        files = torrent.files
    except Exception:
        files = None
    if not files:
        content = getattr(torrent, 'content_path', None)
        if content and os.path.isfile(content):
            files = [content]
        else:
            return size # Can't tell which files are the torrent's
    freed = 0
    for path in files:
        try:
            st = os.lstat(path)
        except OSError:
            continue # Missing: nothing to free
        if st.st_nlink > 1 or (device is not None and st.st_dev != device):
            continue
        freed += st.st_blocks * 512 if hasattr(st, 'st_blocks') else st.st_size
    return freed

# Counts the space freed by torrents that are removed with their data. Torrents sharing their files
# (cross-seeding, see Task._mark_shared_files) free that space once, when the last of them is removed.
class SpaceCounter(object):
    def __init__(self, device = None):
        self._device = device
        self._gone = set()      # hashes of torrents being removed (with or without their data)
        self._credited = set()  # groups whose space was already counted

    # Note torrents as being removed, without measuring anything. A torrent removed without its data
    # frees nothing itself, but no longer keeps a cross-seed's files in use.
    def mark_gone(self, torrents):
        self._gone.update(t.hash for t in torrents)

    # Space that removing `torrent` (with its data) frees, given what is already gone
    def would_free(self, torrent):
        try:
            torrent.resolve_shared() # Torrents without their own folder: find out now if they share files
        except Exception:
            pass
        if getattr(torrent, 'share_unknown', False):
            return 0 # Its file list couldn't be read, so it may not be removed (see Task._plan_removal)
        group = getattr(torrent, 'share_group', None)
        if not getattr(torrent, 'shares_files', False) or not group:
            return freed_bytes(torrent, self._device)
        key = frozenset(m.hash for m in group)
        if key in self._credited or not all(h in self._gone or h == torrent.hash for h in key):
            return 0 # Another torrent still needs these files, or their space was already counted
        return max(freed_bytes(m, self._device, ignore_shared = True) for m in group)

    # Count `torrent` as removed with its data; returns the space it frees
    def credit(self, torrent):
        freed = self.would_free(torrent)
        self._gone.add(torrent.hash)
        group = getattr(torrent, 'share_group', None)
        if getattr(torrent, 'shares_files', False) and group and freed > 0:
            self._credited.add(frozenset(m.hash for m in group))
        return freed

def _walk_files(path):
    if os.path.isfile(path) or os.path.islink(path):
        yield path
        return
    for root, _, names in os.walk(path):
        for name in names:
            yield os.path.join(root, name)
