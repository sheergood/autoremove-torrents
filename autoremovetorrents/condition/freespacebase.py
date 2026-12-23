from .. import logger
from .sortbase import ConditionWithSort
from ..util.datacheck import SpaceCounter
from ..util.convertbytes import convert_bytes

# FreeSpaceConditionBase:
# Implements basic deletion logic via free space
class FreeSpaceConditionBase(ConditionWithSort):
    def __init__(self, settings):
        ConditionWithSort.__init__(self, settings['action'])
        self._min = settings['min'] * (1 << 30) # Convert B to GiB

    # device: the disk whose free space is measured (None = unknown, count every disk)
    # Measuring what a torrent frees can cost a request to the client, so it is only done while
    # space is still missing.
    def apply(self, free_space, torrents, device = None):
        counter = SpaceCounter(device)
        # Not the ones removed without their data: files they share with other torrents are kept too
        counter.mark_gone(self.freeing)
        torrents = list(torrents)
        # Torrents already being removed with their data will free their space anyway:
        # count that space once, and don't pick them again
        self.remain.update(torrent for torrent in torrents if torrent in self.freeing)
        torrents = [torrent for torrent in torrents if torrent not in self.freeing]
        if free_space < self._min and len(self.freeing) > 0:
            pending = 0
            for torrent in self.freeing:
                pending += counter.credit(torrent)
                if free_space + pending >= self._min:
                    break
            if pending > 0:
                logger.Logger.register(__name__).info('%s will be freed by torrents already being removed.' % convert_bytes(pending))
                free_space += pending
        if free_space >= self._min: # Enough space: nothing to measure or remove
            self.remain.update(torrents)
            return
        ConditionWithSort.sort_torrents(self, torrents)
        for torrent in torrents:
            if free_space >= self._min:
                self.remain.add(torrent)
                continue
            freed = counter.would_free(torrent)
            # Removing a torrent that frees nothing on this disk (hard links, a cross-seed still in use,
            # another disk): keep it
            if freed > 0:
                free_space += counter.credit(torrent)
                self.remove.add(torrent)
            else:
                self.remain.add(torrent)
