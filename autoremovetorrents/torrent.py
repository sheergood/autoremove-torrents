#-*- coding:utf-8 -*-

from .compatibility.urlparse_ import urlparse_
from .util.convertbytes import convert_bytes
from .util.convertseconds import convert_seconds
from .util.convertspeed import convert_speed
from .util.converttimestamp import convert_timestamp

class Torrent(object):
    def __init__(self):
        # Proper attributes:
        # hash, name, category, tracker, status, size, ratio, uploaded, create_time, seeding_time
        # NOTE: The attribute 'last_activity' stores the time interval since last activity,
        #       not the unix timestamp of last activity.
        pass

    # The tracker list can be loaded on first use (it costs one request per torrent in qBittorrent)
    def set_tracker_loader(self, loader):
        self.__dict__.pop('_tracker', None)
        self._tracker_loader = loader

    @property
    def tracker(self):
        if '_tracker' not in self.__dict__:
            loader = self.__dict__.get('_tracker_loader')
            if loader is None:
                raise AttributeError('tracker')
            self._tracker = loader()
        return self._tracker

    @tracker.setter
    def tracker(self, value):
        self._tracker = value

    # The absolute paths of the torrent's files, loaded on first use (None if the client can't tell).
    # Used when the torrent has no folder of its own, to compare files with other torrents.
    # When loading them fails, files is None and files_error is the reason ('' otherwise).
    def set_files_loader(self, loader):
        self.__dict__.pop('_files', None)
        self.files_error = ''
        self._files_loader = loader

    files_error = ''

    @property
    def files(self):
        if '_files' not in self.__dict__:
            loader = self.__dict__.get('_files_loader')
            try:
                self._files = loader() if loader is not None else None
            except Exception as exc: # Remembered, so that a slow client isn't asked again and again
                self._files = None
                self.files_error = str(exc) or exc.__class__.__name__
        return self._files

    # Ask the client again if loading the files failed
    def retry_files(self):
        if self.files_error:
            self.__dict__.pop('_files', None)
            self.files_error = ''

    # Whether a torrent without its own folder shares files with others is worked out on demand
    # (it needs the file lists); see Task._mark_shared_files
    def set_share_resolver(self, resolver):
        self._share_resolver = resolver

    def resolve_shared(self):
        resolver = self.__dict__.pop('_share_resolver', None)
        if resolver is not None:
            resolver()

    # Some clients can work out the exact location of the files with an extra request
    # (e.g. Deluge, when the torrent was given a custom name); done only when data is deleted
    def set_paths_resolver(self, resolver):
        self._paths_resolver = resolver

    def resolve_paths(self):
        resolver = self.__dict__.get('_paths_resolver')
        if resolver is not None:
            resolver(self) # Raises if the client can't be asked: the paths stay unresolved
            self.__dict__.pop('_paths_resolver', None)

    # Is content_path only a guess, not confirmed by the client's file list?
    def paths_unresolved(self):
        return '_paths_resolver' in self.__dict__

    # Format torrent info
    def __str__(self):
        return self.describe()

    # load_trackers=False shows trackers only if they are already known (no request to the client)
    def describe(self, load_trackers = True):
        def disp(prop, converter = None):
            if prop == 'tracker' and not load_trackers and '_tracker' not in self.__dict__:
                return '(not loaded)'
            if hasattr(self, prop):
                if converter is None:
                    return getattr(self, prop)
                else:
                    return converter(getattr(self, prop))
            else:
                return '(Not Provided)'

        return ("%s\n" +
            "\tProgress:%.2f%%\tSize:%s\tRatio:%.3f\tTotal Uploaded:%s\n" +
            "\tSeeder(connected/total):%d/%d\tLeecher(connected/total):%d/%d\tStatus:%s\n" +
            "\tDownload Speed:%s(Avg.:%s)\tUpload Speed:%s(Avg.:%s)\n" +
            "\tCreate Time:%s\tSeeding Time:%s\tDownloading Time:%s\tLast Activity:%s\n" +
            "\tCategory:%s\tTracker:%s") % \
            (
                disp('name'),
                disp('progress', lambda x: x*100),
                disp('size', convert_bytes),
                disp('ratio'),
                disp('uploaded', convert_bytes),
                disp('connected_seeder'),
                disp('seeder'),
                disp('connected_leecher'),
                disp('leecher'),
                disp('status', lambda s: s.name),
                disp('download_speed', convert_speed),
                disp('average_download_speed', convert_speed),
                disp('upload_speed', convert_speed),
                disp('average_upload_speed', convert_speed),
                disp('create_time', convert_timestamp),
                disp('seeding_time', convert_seconds),
                disp('downloading_time', convert_seconds),
                disp('last_activity', convert_seconds),
                disp('category', ','.join),
                disp('tracker', lambda t: \
                    ','.join(
                        [urlparse_(x).hostname if urlparse_(x).hostname is not None else x for x in t]
                    )
                ),
            )
