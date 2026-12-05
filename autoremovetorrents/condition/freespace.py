# -*- coding:utf-8 -*-

import os
from .. import logger
from .freespacebase import FreeSpaceConditionBase
from autoremovetorrents.compatibility.disk_usage_ import disk_usage_
from ..util.convertbytes import convert_bytes

class FreeSpaceCondition(FreeSpaceConditionBase):
    def __init__(self, settings):
        FreeSpaceConditionBase.__init__(self, settings)
        self._path = settings['path']
        self._logger = logger.Logger.register(__name__)

    def apply(self, client_status, torrents):
        free_space = disk_usage_(self._path)['free']
        self._logger.info('Free space of %s on this machine: %s' % (self._path, convert_bytes(free_space)))
        self._check_same_disk(torrents)
        try:
            device = os.stat(self._path).st_dev
        except (OSError, TypeError, ValueError):
            device = None
        FreeSpaceConditionBase.apply(self, free_space, torrents, device)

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
