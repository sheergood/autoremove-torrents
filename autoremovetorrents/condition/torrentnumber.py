from .sortbase import ConditionWithSort

class TorrentNumberCondition(ConditionWithSort):
    def __init__(self, settings):
        ConditionWithSort.__init__(self, settings['action'])
        self._max_limit = settings['limit']

    def apply(self, client_status, torrents):
        # Torrents already being removed don't count towards the limit
        torrents = list(torrents)
        already = set(torrent for torrent in torrents if torrent in self.going_away)
        torrents = [torrent for torrent in torrents if torrent not in self.going_away]
        ConditionWithSort.sort_torrents(self, torrents)
        if self._max_limit == 0:
            self.remove = set(torrents)
        elif self._max_limit < len(torrents):
            self.remove = set(torrents[0:len(torrents)-self._max_limit])
            self.remain = set(torrents[len(torrents)-self._max_limit:])
        else:
            self.remain = set(torrents)
        self.remain.update(already)
