# -*- coding:utf-8 -*-
# Compare paths reported by a torrent client, which may run on another system than this program
# (e.g. a Windows client checked from Linux). Keys are only for comparing, never for opening files.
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

# Parent folder of a path key
def parent_key(path):
    return posixpath.dirname(path)
