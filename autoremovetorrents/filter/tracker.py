#-*- coding:utf-8 -*-

from ..compatibility.urlparse_ import urlparse_
from .filter import Filter

class TrackerFilter(Filter):
    def __init__(self, all_tracker, ac, re):
        Filter.__init__(self, all_tracker, Filter.normalize(ac), Filter.normalize(re))

    # A configured value matches a tracker when it is the tracker's host name (tracker.example.org), with or
    # without a port and path (tracker.example.org:2710/announce), the site address (https://tracker.example.org/),
    # the whole announce URL, or the start of it.
    @staticmethod
    def _matches(tracker, wanted):
        url = tracker.lower()
        parsed_url = urlparse_(url)
        hostname = parsed_url.hostname
        for value in wanted:
            if value == hostname or value == url:
                return True
            try:
                parsed = urlparse_(value if '://' in value else '//' + value)
                port = parsed.port
            except ValueError: # Not an address, e.g. ** [DHT] **
                continue
            if '://' in value:
                # A site address without a path (https://tracker.example.org/) means the host
                if parsed.path in ('', '/') and not parsed.query and parsed.hostname == hostname and \
                        port in (None, TrackerFilter._port(parsed_url)):
                    return True
                if url.startswith(value):
                    return True
            elif hostname is not None and parsed.hostname == hostname and \
                    port in (None, TrackerFilter._port(parsed_url)) and \
                    TrackerFilter._after_host(parsed_url).startswith(TrackerFilter._after_host(parsed).rstrip('/')):
                return True
        return False

    @staticmethod
    def _after_host(parsed):
        return parsed.path + ('?' + parsed.query if parsed.query else '')

    @staticmethod
    def _port(parsed_url):
        try:
            return parsed_url.port or {'http': 80, 'https': 443}.get(parsed_url.scheme)
        except ValueError:
            return None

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
