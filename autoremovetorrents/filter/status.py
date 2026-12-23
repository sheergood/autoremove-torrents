from .filter import Filter
from ..torrentstatus import TorrentStatus
from .. import logger
from ..exception.invalidconfig import InvalidConfig
from ..exception.unsupportedproperty import UnsupportedProperty

class StatusFilter(Filter):
    def __init__(self, all_status, ac, re):
        Filter.__init__(self, all_status, ac, re)

        self._logger = logger.Logger.register(__name__) # Register a logger
        self._acc_status, self._acc_stallup, self._acc_stalldown = self._convert_status(self._accept)
        self._rej_status, self._rej_stallup, self._rej_stalldown = self._convert_status(self._reject)

    # Other names users write for the same statuses
    ALIASES = {
        'seeding': 'Uploading',
        'stalledup': 'stalledupload',
        'stalleddown': 'stalleddownload',
    }

    def _convert_status(self, status_list):
        result = []
        stallUp = False
        stallDown = False
        for status in status_list:
            name = str(status).strip().lower()
            name = StatusFilter.ALIASES.get(name, name).lower()
            # For StalledUploading and StalledDownloading
            if 'stalledupload' == name:
                stallUp = True
                continue
            if 'stalleddownload' == name:
                stallDown = True
                continue
            if 'stopped' == name: # What qBittorrent 5 calls paused torrents
                result.append(TorrentStatus.Paused)
            try:
                result.append(TorrentStatus[name.capitalize()])
            except KeyError:
                # An unknown name in excluded_status would silently exclude nothing,
                # so the torrents meant to be protected would be removed: stop instead.
                raise InvalidConfig("Unknown status '%s'. Valid statuses: %s, StalledUpload, StalledDownload." % (
                    status, ', '.join(s.name for s in TorrentStatus)))
        return result, stallUp, stallDown

    def apply(self, torrents):
        # Deluge doesn't tell which torrents are stalled
        if any(getattr(torrent, 'stalled_unknown', False) for torrent in torrents):
            if self._rej_stallup or self._rej_stalldown:
                raise UnsupportedProperty("excluded_status can't protect stalled torrents: Deluge doesn't report which "
                    "torrents are stalled. Use Uploading or Downloading instead of StalledUpload or StalledDownload. "
                    "Nothing was removed.")
            if not self._all and (self._acc_stallup or self._acc_stalldown):
                self._logger.warning("StalledUpload and StalledDownload match no torrent: Deluge doesn't report which "
                    "torrents are stalled.")
        result = set()

        for torrent in torrents:
            stalled = getattr(torrent, 'stalled', False) # Only qBittorrent reports stalled torrents
            if self._all or torrent.status in self._acc_status:
                result.add(torrent)
            if self._acc_stallup and torrent.status == TorrentStatus.Uploading and stalled:
                result.add(torrent)
            if self._acc_stalldown and torrent.status == TorrentStatus.Downloading and stalled:
                result.add(torrent)
            if torrent in result and torrent.status in self._rej_status:
                result.remove(torrent)
            if torrent in result and self._rej_stallup and torrent.status == TorrentStatus.Uploading and stalled:
                result.remove(torrent)
            if torrent in result and self._rej_stalldown and torrent.status == TorrentStatus.Downloading and stalled:
                result.remove(torrent)
        
        return result