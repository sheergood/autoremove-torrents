# -*- coding:utf-8 -*-

import os
from .. import logger
from .freespacebase import FreeSpaceConditionBase
from autoremovetorrents.compatibility.disk_usage_ import disk_usage_
from ..util.convertbytes import convert_bytes
from ..util.paths import path_keys, keys_inside

class FreeSpaceCondition(FreeSpaceConditionBase):
    def __init__(self, settings):
        FreeSpaceConditionBase.__init__(self, settings)
        self._path = settings['path']
        self._logger = logger.Logger.register(__name__)

    def apply(self, client_status, torrents):
        free_space = disk_usage_(self._path)['free']
        self._logger.info('Free space of %s on this machine: %s' % (self._path, convert_bytes(free_space)))
        if self._looks_unmounted(torrents):
            self._logger.warning("None of the torrents stored in %s exist there: is the drive mounted? The free space of "
                "another disk may have been measured, so free_space is skipped." % self._path)
            self.remain = set(torrents)
            return
        self._check_same_disk(torrents)
        try:
            device = os.stat(self._path).st_dev
        except (OSError, TypeError, ValueError):
            device = None
        FreeSpaceConditionBase.apply(self, free_space, torrents, device)

    # When a drive isn't mounted, its mount point is usually still there as an empty folder on the system disk.
    # The client says torrents are inside `path`, but not one of them exists: don't trust the free space.
    # (No check for torrents outside of `path`: the client may see other paths, e.g. in a container.)
    def _looks_unmounted(self, torrents):
        if os.path.dirname(os.path.abspath(self._path)) == os.path.abspath(self._path):
            return False # The root of the file system is always there
        folder = path_keys(self._path)
        missing, elsewhere = False, False
        for torrent in torrents:
            path, exists = FreeSpaceCondition._find(torrent)
            if not path or path_keys(path) == folder:
                continue
            if not keys_inside(path_keys(path), folder):
                elsewhere = elsewhere or exists
            elif exists:
                return False
            else:
                missing = True
        # Torrents in other folders can still be removed to free space, unless `path` looks like a bare mount point
        return missing and (not elsewhere or FreeSpaceCondition._is_empty(self._path))

    # The path of a torrent, and whether it exists (True when that isn't certain)
    @staticmethod
    def _find(torrent):
        def look():
            path = getattr(torrent, 'content_path', None) or getattr(torrent, 'storage_path', None)
            # .!qB: incomplete file
            return path, bool(path) and any(FreeSpaceCondition._may_exist(p) for p in (path, path + '.!qB'))

        path, exists = look()
        if path and not exists:
            if getattr(torrent, 'path_is_guess', False):
                return path, True
            if torrent.paths_unresolved(): # Deluge: only a guess, wrong if the torrent has a custom name
                try:
                    torrent.resolve_paths()
                except Exception:
                    return path, True
                return look()
        return path, exists

    @staticmethod
    def _is_empty(folder):
        try:
            return len(os.listdir(folder)) == 0
        except OSError:
            return False

    @staticmethod
    def _may_exist(path):
        try:
            os.lstat(path)
        except (FileNotFoundError, NotADirectoryError):
            return False
        except (OSError, ValueError): # e.g. no permission to look
            return True
        return True

    # Warn if the torrents are stored on a different disk/partition than `path`
    # (e.g. path: / while the torrents are on a separate /home partition)
    def _check_same_disk(self, torrents):
        try:
            path_device = os.stat(self._path).st_dev
        except (OSError, TypeError, ValueError):
            return
        other = None
        for torrent in torrents:
            content_path = getattr(torrent, 'content_path', None)
            if not content_path:
                continue
            # The parent folder exists even while the torrent is still being created
            folder = os.path.dirname(content_path.rstrip('/')) or content_path
            try:
                device = os.stat(folder).st_dev
            except OSError:
                continue
            if device == path_device:
                return # At least one torrent is on the checked disk
            other = folder
        if other is not None:
            self._logger.warning('free_space checks %s, but the torrents are on a different disk or partition '
                '(for example %s). Set path to the folder your torrents are downloaded to, '
                'or use remote_free_space.' % (self._path, other))
