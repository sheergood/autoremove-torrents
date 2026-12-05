#-*- coding:utf-8 -*-

from ..compatibility.urlparse_ import urlparse_
from .filter import Filter

class TrackerFilter(Filter):
    def __init__(self, all_tracker, ac, re):
        Filter.__init__(self, all_tracker, Filter.normalize(ac), Filter.normalize(re))

    # A configured value matches a tracker when it is the tracker's host name (tracker.example.org),
    # the site address (https://tracker.example.org/), the whole announce URL, or the start of it.
    @staticmethod
    def _matches(tracker, wanted):
        url = tracker.lower()
        hostname = urlparse_(tracker).hostname
        for value in wanted:
            if value == hostname or value == url:
                return True
            if '://' in value:
                parsed = urlparse_(value)
                # A site address without a path (https://tracker.example.org/) means the host
                if parsed.path in ('', '/') and not parsed.query and parsed.hostname == hostname:
                    return True
                if url.startswith(value):
                    return True
        return False

    def apply(self, torrents):
        # Pick accepted torrents
        accepts = set()
        if self._all: # Accpet all torrents (all_trackers)
            accepts = set(torrents)
        elif len(self._accept) > 0: # Accept specific tracker torrents (trackers)
            for torrent in torrents:
                if any(TrackerFilter._matches(tracker, self._accept) for tracker in torrent.tracker):
                    accepts.add(torrent)
        # Pick rejected torrents
        rejects = set()
        if len(self._reject) > 0: # Reject specific tracker torrents (excluded_trackers)
            for torrent in accepts:
                if any(TrackerFilter._matches(tracker, self._reject) for tracker in torrent.tracker):
                    rejects.add(torrent)
        return accepts.difference(rejects) # Return their difference
