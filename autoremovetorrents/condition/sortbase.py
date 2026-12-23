#-*- coding:utf-8 -*-

from .base import Condition
from autoremovetorrents.compatibility.inf_ import inf_
from ..exception.invalidconfig import InvalidConfig

# The order in which the sorted conditions remove torrents
SORT_ACTIONS = [
    'remove-old-seeds',
    'remove-new-seeds',
    'remove-big-seeds',
    'remove-small-seeds',
    'remove-active-seeds',
    'remove-inactive-seeds',
    'remove-slow-upload-seeds',
    'remove-fast-upload-seeds',
]

class ConditionWithSort(Condition):
    def __init__(self, action):
        Condition.__init__(self)
        # Set by the strategy before apply():
        # going_away: torrents already being removed (by earlier strategies or conditions)
        # freeing: those of them whose data is deleted, i.e. that free disk space
        self.going_away = set()
        self.freeing = set()
        self._action = str(action).strip().lower()
        # Without a valid order, the removed torrents would be arbitrary
        if self._action not in SORT_ACTIONS:
            raise InvalidConfig('Unknown action %r. Valid actions: %s.' % (action, ', '.join(SORT_ACTIONS)))

    # Sort the torrents so that the ones to remove first come first
    def sort_torrents(self, torrents):
        handlers = {
            'remove-old-seeds': {'key':lambda torrent: torrent.create_time or 0, 'reverse':False},
            'remove-new-seeds': {'key':lambda torrent: torrent.create_time or 0, 'reverse':True},
            'remove-big-seeds': {'key':lambda torrent: torrent.size or 0, 'reverse':True},
            'remove-small-seeds': {'key':lambda torrent: torrent.size or 0, 'reverse':False},
            # For remove-active-seeds and remove-inactive-seeds,
            # we move the torrents that are never active to the bottom of the list,
            # to remove as many active torrents as possible.
            'remove-active-seeds': {'key':
                lambda torrent: torrent.last_activity if torrent.last_activity is not None else inf_,
            'reverse':False},
            'remove-inactive-seeds': {'key':
                lambda torrent: torrent.last_activity if torrent.last_activity is not None else -inf_,
            'reverse':True},
            'remove-slow-upload-seeds': {'key':lambda torrent: torrent.upload_speed or 0, 'reverse':False},
            'remove-fast-upload-seeds': {'key':lambda torrent: torrent.upload_speed or 0, 'reverse':True}
        }
        # Torrents that are equal in that order: oldest first, then by hash. Otherwise their order would be random,
        # and a real run could remove other torrents than the preview showed. (Sorting keeps the order of equals.)
        torrents.sort(key=lambda torrent: (getattr(torrent, 'create_time', None) or 0, str(getattr(torrent, 'hash', ''))))
        torrents.sort(key=handlers[self._action]['key'], reverse=handlers[self._action]['reverse'])
