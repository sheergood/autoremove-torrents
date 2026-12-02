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

def _walk_files(path):
    if os.path.isfile(path) or os.path.islink(path):
        yield path
        return
    for root, _, names in os.walk(path):
        for name in names:
            yield os.path.join(root, name)
