#-*- coding:utf-8 -*-

from .sortbase import ConditionWithSort

class TorrentSizeCondition(ConditionWithSort):
    def __init__(self, settings):
        ConditionWithSort.__init__(self, settings['action'])
        self._limit = settings['limit'] * 1073741824 # limit = limit * 1GiB

    # Go through the torrents from the last to be removed (per the action) to the first,
    # keep each one that still fits under the limit, and remove the rest.
    # So torrents early in the action order are removed first, but a small one is kept if it fits.
    def apply(self, client_status, torrents):
        # Torrents already being removed don't count towards the limit
        torrents = list(torrents)
        self.remain.update(torrent for torrent in torrents if torrent in self.going_away)
        torrents = [torrent for torrent in torrents if torrent not in self.going_away]
        ConditionWithSort.sort_torrents(self, torrents)
        torrents.reverse()
        size_sum = 0
        for torrent in torrents:
            if size_sum+torrent.size < self._limit:
                size_sum += torrent.size
                self.remain.add(torrent)
            else:
                self.remove.add(torrent)
