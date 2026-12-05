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

# Bytes that removing the torrent (with its data) actually frees on disk: its size minus files that
# have other hard links (e.g. a Sonarr/Radarr library copy). Only measurable when the files are visible here.
def freed_bytes(torrent):
    cached = torrent.__dict__.get('_freed_bytes')
    if cached is not None:
        return cached
    size = getattr(torrent, 'size', 0) or 0
    path = getattr(torrent, 'content_path', None)
    if path and os.path.exists(path):
        _, linked = hardlinked_files(path)
        size = max(size - linked, 0)
    torrent.__dict__['_freed_bytes'] = size
    return size

def _walk_files(path):
    if os.path.isfile(path) or os.path.islink(path):
        yield path
        return
    for root, _, names in os.walk(path):
        for name in names:
            yield os.path.join(root, name)
