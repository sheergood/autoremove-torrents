# -*- coding:utf-8 -*-
# Compare paths reported by a torrent client, which may run on another system than this program
# (e.g. a Windows client checked from Linux). Keys are only for comparing, never for opening files.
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

# The keys of a path: as the client writes it, and with the symbolic links on this machine resolved.
# Two save paths can be the same folder under different names (/data/movies and /home/user/movies -> /data/movies).
# Where the client's paths don't exist on this machine, both keys are the same.
# Remembered during a run; forget_links() starts over.
@functools.lru_cache(maxsize = None)
def path_keys(path):
    key = path_key(path)
    if _WINDOWS_PATH.match(path) and os.name != 'nt': # Can't exist here
        return (key, key)
    try:
        return (key, path_key(os.path.realpath(path)))
    except (OSError, ValueError):
        return (key, key)

def forget_links():
    path_keys.cache_clear()
    link_targets.cache_clear()
    holds_links.cache_clear()

# is_inside / is_nested for the results of path_keys: true if either form says so
def keys_inside(path, folder):
    return is_inside(path[0], folder[0]) or is_inside(path[1], folder[1])

def keys_nested(a, b):
    return is_nested(a[0], b[0]) or is_nested(a[1], b[1])

# What the symbolic links inside a folder on this machine point to (e.g. a cross-seed made of links to another
# torrent's files): a list of (path key, is it a folder). Empty when the folder isn't visible here.
@functools.lru_cache(maxsize = None)
def link_targets(folder):
    targets = []
    for root, folders, names in os.walk(folder):
        for name in folders + names:
            path = os.path.join(root, name)
            if os.path.islink(path):
                targets.append((path_key(os.path.realpath(path)), os.path.isdir(path)))
    return targets

# Are there symbolic links directly in this folder? (doesn't read its subfolders: it may be the whole download folder)
@functools.lru_cache(maxsize = None)
def holds_links(folder):
    try:
        with os.scandir(folder) as entries:
            return any(entry.is_symlink() for entry in entries)
    except (OSError, ValueError):
        return False

# Parent folder of a path key
def parent_key(path):
    return posixpath.dirname(path)
