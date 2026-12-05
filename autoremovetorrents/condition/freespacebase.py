from .. import logger
from .sortbase import ConditionWithSort
from ..util.datacheck import freed_bytes
from ..util.convertbytes import convert_bytes

# FreeSpaceConditionBase:
# Implements basic deletion logic via free space
class FreeSpaceConditionBase(ConditionWithSort):
    def __init__(self, settings):
        ConditionWithSort.__init__(self, settings['action'])
        self._min = settings['min'] * (1 << 30) # Convert B to GiB

    # device: the disk whose free space is measured (None = unknown, count every disk)
    def apply(self, free_space, torrents, device = None):
        # Torrents already being removed with their data will free their space anyway:
        # count that space once, and don't pick them again
        pending = sum(freed_bytes(torrent, device) for torrent in self.freeing)
        if pending > 0:
            logger.Logger.register(__name__).info('%s will be freed by torrents already being removed.' % convert_bytes(pending))
            free_space += pending
        torrents = list(torrents)
        self.remain.update(torrent for torrent in torrents if torrent in self.freeing)
        torrents = [torrent for torrent in torrents if torrent not in self.freeing]
        ConditionWithSort.sort_torrents(self, torrents)
        for torrent in torrents:
            freed = freed_bytes(torrent, device)
            # Removing a torrent that frees nothing on this disk (hard links, cross-seed, other disk): keep it
            if free_space < self._min and freed > 0:
                free_space += freed
                self.remove.add(torrent)
            else:
                self.remain.add(torrent)
