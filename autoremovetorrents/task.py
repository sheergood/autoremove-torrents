# -*- coding:utf-8 -*-
import os
import time
import re
from . import logger
from .client.qbittorrent import qBittorrent
from .client.deluge import Deluge
from .exception.nosuchclient import NoSuchClient
from .exception.invalidconfig import InvalidConfig
from .strategy import Strategy
from autoremovetorrents.torrent import Torrent
from .util.parsebool import parse_bool
from .util.datacheck import hardlinked_files, remaining_files
from .util.convertbytes import convert_bytes

# How long to wait (seconds) for the client to delete the files of removed torrents
DATA_REMOVAL_WAIT = 30

# Keys allowed in a task
TASK_KEYS = ['client', 'host', 'username', 'password', 'api_key', 'strategies', 'delete_data', 'force_delete']

class Task(object):
    def __init__(self, name, conf, remove_torrents = True):
        # Logger
        self._logger = logger.Logger.register(__name__)

        # Save task name (YAML may give a number)
        self._name = str(name)

        if not isinstance(conf, dict):
            raise InvalidConfig("Task '%s' must contain client, host, strategies..., not %r." % (self._name, conf))
        # Work on a copy, the same dict may be shared through YAML anchors
        conf = dict(conf)

        # A typo in a task key (e.g. 'strategy' or 'delete-data') would silently change what happens
        for key in conf:
            if key not in TASK_KEYS:
                raise InvalidConfig("Unknown option '%s' in task '%s'. Valid options: %s." % (
                    key, self._name, ', '.join(TASK_KEYS)))
        for key in ('client', 'host'):
            if not conf.get(key):
                raise InvalidConfig("Task '%s' is missing '%s'." % (self._name, key))

        # Replace environment variables $(NAME) anywhere in these values; unknown variables are kept as-is
        pattern = re.compile(r'\$\(([^\)]+)\)')
        replace_keys = ['host', 'username', 'password', 'api_key']
        for key in replace_keys:
            if conf.get(key) is not None:
                conf[key] = pattern.sub(
                    lambda m: os.environ.get(m.group(1), m.group(0)), str(conf[key]))

        # Read configurations
        self._client_name = str(conf['client'])
        self._client = None
        self._host = str(conf['host']).rstrip('/')
        # YAML may parse a numeric password as int, so always use strings
        self._username = str(conf['username']) if conf.get('username') is not None else ''
        self._password = str(conf['password']) if conf.get('password') is not None else ''
        # qBittorrent 5.2+ WebUI API key (used instead of username/password)
        self._api_key = str(conf['api_key']) if conf.get('api_key') else None
        self._enabled_remove = remove_torrents
        self._delete_data = parse_bool(conf['delete_data'], 'delete_data') if 'delete_data' in conf else False

        # Strategies: build (and validate) them now, before connecting to the client
        strategies = conf.get('strategies')
        if strategies is None:
            strategies = {}
        if not isinstance(strategies, dict):
            raise InvalidConfig("'strategies' in task '%s' must contain named strategies, not %r." % (
                self._name, strategies))
        self._strategies = [Strategy(strategy_name, strategy_conf)
            for strategy_name, strategy_conf in strategies.items()]
        if len(self._strategies) == 0 and 'force_delete' not in conf:
            self._logger.warning("Task '%s' has no strategies, so it removes nothing.", self._name)

        # Torrents
        self._torrents = set()
        self._remove = set()
        # Torrent hash -> whether to delete its data (a strategy can override the task's delete_data)
        self._delete_data_of = {}
        # False when some torrents or their data could not be removed
        self._success = True

        # Client status
        self._client_status = None

        # Allow removing specified torrents(for CI testing only)
        if 'force_delete' in conf:
            for hash_ in conf['force_delete']:
                torrent_obj = Torrent()
                torrent_obj.hash = hash_
                torrent_obj.name = hash_
                self._remove.add(torrent_obj)

        # Print debug logs
        self._logger.debug("Configuration of task '%s':", self._name)
        self._logger.debug('Client: %s, Host: %s, Username: %s, Password: %s, API key: %s',
            self._client_name, self._host, self._username,
            '*' * len(self._password) if self._password else '(empty)',
            '(set)' if self._api_key else '(not set)')
        self._logger.debug('Remove Torrents: %s, Remove Torrents and Data: %s', self._enabled_remove, self._delete_data)

    # Login client
    def _login(self):
        # Find the type of client
        # Use unicode type for Python 2.7
        clients = {
            u'qbittorrent': qBittorrent,
            u'deluge': Deluge,
        }
        self._client_name = self._client_name.lower() # Set the client name to be case insensitive
        if self._client_name not in clients:
            raise NoSuchClient("The client `%s` is not supported. Supported clients: %s." % (
                self._client_name, ', '.join(sorted(clients))))

        # Initialize client object
        if self._client_name == u'qbittorrent':
            self._client = qBittorrent(self._host, api_key = self._api_key)
        else:
            if self._api_key:
                self._logger.warning('api_key is only used by qBittorrent; ignored.')
            self._client = clients[self._client_name](self._host)

        # Login
        self._logger.info('Logging in...')
        self._client.login(self._username, self._password)
        self._logger.info('Login successfully. The client is %s.' % self._client.version())
        self._logger.info('WebUI API version: %s' % self._client.api_version())

        # Get client status
        self._client_status = self._client.client_status()
        self._logger.info(self._client_status)

    # Get all the torrents and properties
    def _get_torrents(self):
        self._logger.info('Getting all the torrents...')
        last_time = time.time()
        for hash_value in self._client.torrents_list():
            # Append new torrent (None means it was removed while scanning)
            torrent = self._client.torrent_properties(hash_value)
            if torrent is not None:
                self._torrents.add(torrent)
            # For a long waiting
            if time.time() - last_time > 1:
                self._logger.info('Please wait...We have found %d torrent(s).' %
                    len(self._torrents))
                last_time = time.time()
        self._logger.info('Found %d torrent(s) in the client.' % len(self._torrents))

    # Apply strategies
    def _apply_strategies(self):
        for strategy in self._strategies:
            strategy.execute(self._client_status, self._torrents)
            self._remove.update(strategy.remove_list)
            delete_data = self._delete_data if strategy.delete_data is None else strategy.delete_data
            for torrent in strategy.remove_list:
                # If several strategies remove the same torrent, deleting the data wins
                self._delete_data_of[torrent.hash] = self._delete_data_of.get(torrent.hash, False) or delete_data
            # The free space conditions assume removed torrents free their size on disk
            if not delete_data and strategy.uses_free_space():
                self._logger.warning("Strategy '%s' uses a free space condition but doesn't delete data, so removing "
                    "torrents frees no space and every run removes more torrents. Set delete_data: true.",
                    strategy.name)

    # Remove torrents
    def _remove_torrents(self):
        # Group the torrents by whether their data must be deleted too
        groups = {False: {}, True: {}}
        kept = [t for t in self._torrents if t not in self._remove]
        for torrent in self._remove:
            delete_data = self._delete_data_of.get(torrent.hash, self._delete_data)
            if delete_data:
                shared_with = Task._shares_files(torrent, kept)
                if shared_with is not None:
                    # Cross-seeding: deleting the files would break the torrent that is kept
                    self._logger.warning('The torrent %s (%s) uses the same files as the torrent %s (%s), which is not '
                        'being removed (cross-seeding). It will be removed WITHOUT deleting its data.',
                        torrent.name, torrent.hash[:8], shared_with.name, shared_with.hash[:8])
                    delete_data = False
            groups[delete_data][torrent.hash] = torrent
        for delete_data in (False, True):
            if len(groups[delete_data]) > 0:
                self._remove_group(groups[delete_data], delete_data)

    # Remove a group of torrents (hash -> torrent) with or without their data
    def _remove_group(self, torrents, delete_data):
        # Before deleting data: note which files are visible from this machine, and hard links
        local_paths = {}
        context = None
        if delete_data:
            try:
                if hasattr(self._client, 'before_data_removal'):
                    context = self._client.before_data_removal()
            except Exception as exc: # Never let a check break the removal
                self._logger.debug('Cannot prepare the data removal check: %s' % exc)
            for hash_, torrent in torrents.items():
                path = getattr(torrent, 'content_path', None)
                if path and os.path.exists(path):
                    local_paths[hash_] = path
                    links, size = hardlinked_files(path)
                    if links > 0:
                        self._logger.warning('%d file(s) (%s) of the torrent %s have other hard links, e.g. in a '
                            'Sonarr/Radarr library. Removing the torrent will not free that space until those '
                            'copies are deleted too.' % (links, convert_bytes(size), torrent.name))
                elif path:
                    self._logger.debug("Can't see %s from this machine; skipping the local file check." % path)

        # Run deletion
        success, failed = self._client.remove_torrents(list(torrents), delete_data)
        # Output logs
        for hash_ in success:
            self._logger.info(
                'The torrent %s and its data have been removed.' if delete_data \
                else 'The torrent %s has been removed.',
                torrents[hash_].name
            )
        if len(failed) > 0:
            self._success = False
        for torrent in failed:
            self._logger.error('The torrent %s and its data cannot be removed. Reason: %s' if delete_data \
                else 'The torrent %s cannot be removed. Reason: %s',
                torrents[torrent['hash']].name, torrent['reason']
            )

        if delete_data and len(success) > 0:
            self._check_data_removed(dict((h, torrents[h]) for h in success),
                dict((h, local_paths[h]) for h in success if h in local_paths), context)

    # Make sure the files of removed torrents are really gone.
    # Clients delete files in the background, so wait a little.
    def _check_data_removed(self, torrents, local_paths, context):
        deadline = time.time() + DATA_REMOVAL_WAIT
        pending = dict(local_paths)
        while len(pending) > 0 and time.time() < deadline:
            time.sleep(1)
            pending = dict((h, p) for h, p in pending.items() if os.path.exists(p))
        if len(local_paths) == 0 and context is not None:
            time.sleep(3) # Nothing visible locally: give the client time to log failures

        # Errors reported by the client (e.g. qBittorrent: "Permission denied")
        errors = {}
        try:
            if hasattr(self._client, 'data_removal_errors'):
                errors = self._client.data_removal_errors(context, [t.name for t in torrents.values()])
        except Exception as exc:
            self._logger.debug('Cannot read data removal errors from the client: %s' % exc)
        if len(errors) > 0:
            self._success = False
        for name, message in errors.items():
            self._logger.error('The client failed to delete the files of %s: %s' % (name, message))

        # Files that are still on disk
        for hash_, path in pending.items():
            files, total = remaining_files(path)
            if total == 0: # Only empty folders left
                continue
            if torrents[hash_].name in errors:
                hint = 'see the error above'
            elif os.path.isdir(path):
                hint = ('the client only deletes the files that belong to the torrent; other files in the folder, '
                    'e.g. extracted archives or subtitles, are kept')
            else:
                hint = "check the client's log and the file permissions"
            self._logger.warning('%d file(s) of the removed torrent %s are still on disk (%s): %s%s' % (
                total, torrents[hash_].name, hint, ', '.join(files), ', ...' if total > len(files) else ''))

    # Execute
    # Return a torrent from `others` whose files are the same as, inside or around torrent's files
    @staticmethod
    def _shares_files(torrent, others):
        path = getattr(torrent, 'content_path', None)
        if not path:
            return None
        path = os.path.normpath(path)
        for other in others:
            other_path = getattr(other, 'content_path', None)
            if not other_path:
                continue
            other_path = os.path.normpath(other_path)
            if path == other_path or other_path.startswith(path + os.sep) or path.startswith(other_path + os.sep):
                return other
        return None

    # Execute. Returns False if some torrents or their data could not be removed.
    def execute(self):
        self._logger.info("Running task '%s'...", self._name)
        self._login()
        self._get_torrents()
        self._apply_strategies()
        if self._enabled_remove:
            self._remove_torrents()
        return self._success

    # Get remaining torrents (for tester)
    def get_remaining_torrents(self):
        return self._torrents

    # Get removed torrents (for tester)
    def get_removed_torrents(self):
        return self._remove