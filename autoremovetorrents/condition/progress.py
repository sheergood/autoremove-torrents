from .. import logger
from .base import Comparer
from .base import Condition

class ProgressCondition(Condition):
    def __init__(self, progress, comp = Comparer.GT):
        Condition.__init__(self) # Initialize remain and remove list
        self._progress = progress
        self._comparer = comp
        # Progress is a percentage (0-100). A value like 0.98 is almost always meant as 98%.
        if 0 < float(progress) < 1:
            logger.Logger.register(__name__).warning(
                'progress is a percentage from 0 to 100: %s means %s%%, not %s%%. '
                'Write %s if you meant %s%%.' % (progress, progress, float(progress) * 100,
                    float(progress) * 100, float(progress) * 100))

    def apply(self, client_status, torrents):
        for torrent in torrents:
            if self.compare(torrent.progress, float(self._progress) / 100, self._comparer):
                self.remove.add(torrent)
            else:
                self.remain.add(torrent)
