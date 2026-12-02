# -*- coding:utf-8 -*-
import os
import time
import re
from . import logger
from .client.qbittorrent import qBittorrent
from .client.deluge import Deluge
from .exception.nosuchclient import NoSuchClient
from .strategy import Strategy
from autoremovetorrents.torrent import Torrent
from .util.parsebool import parse_bool
from .util.datacheck import hardlinked_files, remaining_files
from .util.convertbytes import convert_bytes

# How long to wait (seconds) for the client to delete the files of removed torrents
DATA_REMOVAL_WAIT = 30

class Task(object):
    def __init__(self, name, conf, remove_torrents = True):
        # Logger
        self._logger = logger.Logger.register(__name__)

        # Save task name
        self._name = name

        # Replace environment variables first
        pattern = re.compile(r'\$\(([^\)]+)\)')
        replace_keys = ['host', 'username', 'password', 'api_key']
        for key in replace_keys:
            if key in conf:
                env = pattern.match(str(conf[key]))
                if env is not None and env.group(1) in os.environ:
                    conf[key] = os.environ[env.group(1)]

        # Read configurations
        self._client_name = conf['client']
        self._client = None
        self._host = conf['host'].rstrip('/')
        # YAML may parse a numeric password as int, so always use strings
        self._username = str(conf['username']) if conf.get('username') is not None else ''
        self._password = str(conf['password']) if conf.get('password') is not None else ''
        # qBittorrent 5.2+ WebUI API key (used instead of username/password)
        self._api_key = str(conf['api_key']) if conf.get('api_key') else None
        self._enabled_remove = remove_torrents
        self._delete_data = parse_bool(conf['delete_data'], 'delete_data') if 'delete_data' in conf else False
        self._strategies = conf['strategies'] if 'strategies' in conf else []

        # Torrents
        self._torrents = set()
        self._remove = set()
        # Torrent hash -> whether to delete its data (a strategy can override the task's delete_data)
        self._delete_data_of = {}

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
        self._logger.debug("Configuration of task '%s':" % self._name)
        self._logger.debug('Client: %s, Host: %s, Username: %s, Password: %s, API key: %s' % (
            self._client_name, self._host, self._username,
            '*' * len(self._password) if self._password else '(empty)',
            '(set)' if self._api_key else '(not set)',
        ))
        self._logger.debug('Remove Torrents: %s, Remove Torrents and Data: %s' % (
            self._enabled_remove, self._delete_data
        ))
        self._logger.debug('Strategies: %s' % ', '.join(self._strategies))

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
        for strategy_name in self._strategies:
            strategy = Strategy(strategy_name, self._strategies[strategy_name])
            strategy.execute(self._client_status, self._torrents)
            self._remove.update(strategy.remove_list)
            delete_data = self._delete_data if strategy.delete_data is None else strategy.delete_data
            for torrent in strategy.remove_list:
                # If several strategies remove the same torrent, deleting the data wins
                self._delete_data_of[torrent.hash] = self._delete_data_of.get(torrent.hash, False) or delete_data

    # Remove torrents
    def _remove_torrents(self):
        # Group the torrents by whether their data must be deleted too
        groups = {False: {}, True: {}}
        for torrent in self._remove:
            groups[self._delete_data_of.get(torrent.hash, self._delete_data)][torrent.hash] = torrent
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
    def execute(self):
        self._logger.info("Running task '%s'..." % self._name)
        self._login()
        self._get_torrents()
        self._apply_strategies()
        if self._enabled_remove:
            self._remove_torrents()

    # Get remaining torrents (for tester)
    def get_remaining_torrents(self):
        return self._torrents

    # Get removed torrents (for tester)
    def get_removed_torrents(self):
        return self._remove