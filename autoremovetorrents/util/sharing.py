# -*- coding:utf-8 -*-
# Find torrents that use the same files (cross-seeding): compare what deleting the data of one torrent takes away
# with what the other torrents need. All paths are locations (see path_keys): symbolic links and mounts on this
# machine are resolved, and a folder has one location whatever its name.
import os
from .paths import path_keys, entry_key, needed_keys, link_targets, parent_key

# folders: every file in them counts as the torrent's. files: single files.
class Use(object):
    def __init__(self, folders = (), files = ()):
        self.folders = set(folders)
        self.files = set(files)

# What deleting the torrent's data takes away. None if its files are unknown.
def taken_by(torrent):
    return _use_of(torrent, '_taken', lambda path: [entry_key(path)], only_folders = True)

# What the torrent needs to keep working: its files, and where they lead to if they are links
def needed_by(torrent):
    return _use_of(torrent, '_needed', needed_keys, only_folders = False)

def _use_of(torrent, name, keys_of, only_folders):
    if name not in torrent.__dict__:
        torrent.__dict__[name] = _find_use(torrent, keys_of, only_folders)
    return torrent.__dict__[name]

# Forget the results (after the links or the file lists were read again)
def forget_uses(torrents):
    for torrent in torrents:
        torrent.__dict__.pop('_taken', None)
        torrent.__dict__.pop('_needed', None)

def _find_use(torrent, keys_of, only_folders):
    path = getattr(torrent, 'content_path', None)
    if path and not os.path.isdir(path): # A file, or not visible from this machine
        return Use([entry_key(path)], keys_of(path))
    if not path: # No folder of its own: file by file
        files = _files_of(torrent)
        return Use(files = [key for f in files for key in keys_of(f)]) if files else None
    use = Use([path_keys(path)[1]])
    # Links in the folder: deleting through a link to a folder deletes the real files in it. Deleting a link to
    # a file only takes the link away, but the torrent needs the file behind it.
    links = [link for link in link_targets(path) if link.is_folder or not only_folders]
    if len(links) > 0:
        files = _files_of(torrent)
        if files:
            use.files.update(key for f in files for key in keys_of(f))
        else: # Unknown: anything behind the links
            return _reachable(path)
    return use

# If the client failed to return the files of the torrent: everything it could be using. None if they are known.
def possibly_used_by(torrent):
    if torrent.paths_unresolved():
        folder = getattr(torrent, 'save_path', None)
    elif not getattr(torrent, 'content_path', None) and torrent.files_error:
        folder = getattr(torrent, 'storage_path', None)
    else:
        folder = None
    return _reachable(folder) if folder else None

# Everything in a folder, and behind the links in it (and the links in there, and so on)
def _reachable(folder):
    use, queue = Use(), [folder]
    while len(queue) > 0:
        path = queue.pop()
        place = path_keys(path)[1]
        if place in use.folders:
            continue
        use.folders.add(place)
        for link in link_targets(path):
            if link.is_folder:
                queue.append(link.path)
            else:
                use.files.update(needed_keys(link.path))
    return use

def _files_of(torrent):
    try:
        return torrent.files
    except Exception:
        return None

def _ancestors(place):
    while place != parent_key(place):
        place = parent_key(place)
        yield place

# Torrents by what they need, to find the ones that would miss something
class NeededFiles(object):
    # use_of: function that returns what a torrent needs
    def __init__(self, torrents = (), use_of = needed_by):
        self._at_folder = {} # folder -> torrents that need everything in it
        self._at_file = {}   # file -> torrents that need it
        self._below = {}     # folder -> torrents that need something inside it
        for torrent in torrents:
            self.add(torrent, use_of(torrent))

    def add(self, torrent, use):
        if use is None:
            return
        for index, places in ((self._at_folder, use.folders), (self._at_file, use.files)):
            for place in places:
                index.setdefault(place, {})[torrent.hash] = torrent
        above = set()
        for place in use.folders | use.files:
            for folder in _ancestors(place):
                if folder in above:
                    break
                above.add(folder)
        for folder in above:
            self._below.setdefault(folder, {})[torrent.hash] = torrent

    # The torrents that need something of `use`, in the order they were added
    def find(self, use):
        if use is None:
            return []
        found = {}
        for place in use.folders:
            found.update(self._below.get(place, {}))
        for place in use.folders | use.files:
            found.update(self._at_file.get(place, {}))
            found.update(self._at_folder.get(place, {}))
            for folder in _ancestors(place):
                found.update(self._at_folder.get(folder, {}))
        return list(found.values())

