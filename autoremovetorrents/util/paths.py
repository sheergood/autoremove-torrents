# -*- coding:utf-8 -*-
# Compare paths reported by a torrent client, which may run on another system than this program
# (e.g. a Windows client checked from Linux). Keys are only for comparing, never for opening files.
import collections
import functools
import os
import posixpath
import re

_WINDOWS_PATH = re.compile(r'^(?:[A-Za-z]:[\\/]|\\\\)')

# A normalized form of the path: '/' separators, no trailing slash or '..';
# Windows paths (D:\x, \\server\share) are also lower-cased since they are case-insensitive
def path_key(path):
    if _WINDOWS_PATH.match(path):
        path = path.replace('\\', '/').lower()
    return posixpath.normpath(path)

# Is `path` the same as `folder`, or inside it? (both are path keys)
def is_inside(path, folder):
    return path == folder or path.startswith(folder.rstrip('/') + '/')

# Is one of the two paths the same as, or inside, the other? (both are path keys)
def is_nested(a, b):
    return is_inside(a, b) or is_inside(b, a)

# The mounts of this machine: {id: (parent id, disk, folder on that disk, mount point)}. Empty if not on Linux.
# https://docs.kernel.org/filesystems/proc.html (3.5 /proc/<pid>/mountinfo)
@functools.lru_cache(maxsize = None)
def _mounts():
    mounts = {}
    try:
        for line in _read_mountinfo().splitlines():
            fields = line.split(' ')
            root, mount_point = (re.sub(r'\\([0-7]{3})', lambda m: chr(int(m.group(1), 8)), f) for f in fields[3:5])
            mounts[fields[0]] = (fields[1], fields[2], root, mount_point)
    except (OSError, ValueError, IndexError):
        return {}
    return mounts

@functools.lru_cache(maxsize = None)
def _mount_points():
    return set(mount[3] for mount in _mounts().values())

def _read_mountinfo():
    with open('/proc/self/mountinfo', encoding = 'utf-8', errors = 'surrogateescape') as f:
        return f.read()

# Where a path really is: the disk, and the path on that disk. A folder that is mounted in two places (bind mount)
# has one location.
@functools.lru_cache(maxsize = None)
def _location(path):
    mounts = _mounts()
    if len(mounts) == 0:
        return path
    folder, name = posixpath.split(path)
    if folder != path and path not in _mount_points():
        return posixpath.join(_location(folder), name)
    # Follow the mounts from / like the system does
    current = None
    for id_, mount in mounts.items():
        if mount[3] == '/':
            current = id_
    if current is None:
        return path
    seen = set()
    while current not in seen:
        seen.add(current)
        inside = [(len(m[3]), id_) for id_, m in mounts.items()
            if m[0] == current and id_ not in seen and is_inside(path, m[3])]
        if len(inside) > 0:
            current = min(inside)[1]
    _, disk, root, mount_point = mounts[current]
    return posixpath.normpath('/<%s>/%s/%s' % (disk, root, posixpath.relpath(path, mount_point)))

# The keys of a path: as the client writes it, and where it really is on this machine, with symbolic links and
# bind mounts resolved. Two save paths can be the same folder under different names (/home/user/movies is a link
# to, or a second mount of, /data/movies). Paths that don't exist on this machine are still told apart by both.
# Remembered during a run; forget_links() starts over.
@functools.lru_cache(maxsize = None)
def path_keys(path):
    key = path_key(path)
    if _WINDOWS_PATH.match(path) and os.name != 'nt': # Can't exist here
        return (key, key)
    try:
        return (key, _location(path_key(os.path.realpath(path))))
    except (OSError, ValueError):
        return (key, key)

def forget_links():
    for function in (_mounts, _mount_points, _location, path_keys, link_targets):
        function.cache_clear()

# The location of a file itself: of the link, if it is a symbolic link. This is what deleting the file takes away.
def entry_key(path):
    if _WINDOWS_PATH.match(path) and os.name != 'nt':
        return path_key(path)
    folder, name = posixpath.split(path_key(path))
    return posixpath.join(path_keys(folder)[1], name) if folder and name else path_keys(path)[1]

# Everything that must stay for the file to be readable: the file itself, and for a symbolic link also the links and
# the file it leads to
def needed_keys(path):
    keys = [entry_key(path), path_keys(path)[1]]
    for _ in range(40): # The system's own limit is 40 too
        try:
            path = os.path.join(os.path.dirname(path), os.readlink(path))
        except (OSError, ValueError): # Not a link, or not on this machine
            break
        keys.append(entry_key(path))
    return keys

# is_inside / is_nested for the results of path_keys: true if either form says so
def keys_inside(path, folder):
    return is_inside(path[0], folder[0]) or is_inside(path[1], folder[1])

def keys_nested(a, b):
    return is_nested(a[0], b[0]) or is_nested(a[1], b[1])

# The symbolic links and mounts inside a folder on this machine. Empty when the folder isn't here.
Link = collections.namedtuple('Link', ('path', 'target', 'is_folder')) # target: location as in path_keys

@functools.lru_cache(maxsize = None)
def link_targets(folder):
    links = []
    for root, folders, names in os.walk(folder):
        for name in folders + names:
            path = os.path.join(root, name)
            if os.path.islink(path):
                links.append(Link(path, path_keys(path)[1], os.path.isdir(path)))
    if os.path.isdir(folder):
        real = path_key(os.path.realpath(folder))
        links.extend(Link(mount[3], path_keys(mount[3])[1], os.path.isdir(mount[3])) for mount in _mounts().values()
            if mount[3] != real and is_inside(mount[3], real))
    return links

# Parent folder of a path key
def parent_key(path):
    return posixpath.dirname(path)
