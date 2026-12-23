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
from .util.datacheck import hardlinked_files, remaining_files, SpaceCounter
from .util.convertbytes import convert_bytes
from .util.paths import path_keys, is_inside, is_nested, keys_inside, keys_nested, parent_key, link_targets, holds_links, forget_links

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

        # Replace environment variables $(NAME) anywhere in these values. A variable that isn't set stops
        # the task: sending the literal text as a password on every run would get the IP banned.
        for key in ['host', 'username', 'password', 'api_key']:
            if conf.get(key) is not None:
                conf[key] = self._expand_env(str(conf[key]), "'%s' of task '%s'" % (key, self._name))
        # ... and in the path of the free space conditions
        if isinstance(conf.get('strategies'), dict):
            strategies = {}
            for strategy_name, strategy_conf in conf['strategies'].items():
                if isinstance(strategy_conf, dict):
                    strategy_conf = dict(strategy_conf)
                    for cond in ('free_space', 'remote_free_space'):
                        settings = strategy_conf.get(cond)
                        if isinstance(settings, dict) and isinstance(settings.get('path'), str):
                            settings = dict(settings)
                            settings['path'] = self._expand_env(settings['path'],
                                "'%s.path' of strategy '%s'" % (cond, strategy_name))
                            strategy_conf[cond] = settings
                strategies[strategy_name] = strategy_conf
            conf['strategies'] = strategies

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
        self._disappeared = set() # Hashes that were removed from the client while they were being read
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

    # Replace $(NAME) with the environment variable NAME
    @staticmethod
    def _expand_env(text, where):
        def value(match):
            name = match.group(1)
            if name not in os.environ:
                raise InvalidConfig("The environment variable %s used in %s is not set." % (name, where))
            return os.environ[name]
        return re.sub(r'\$\(([^\)]+)\)', value, text)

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

    # Group torrents whose files are the same as, inside or around another torrent's (cross-seeding),
    # from their content paths: their space is only freed when all of them are removed
    def _mark_shared_files(self):
        forget_links()
        by_path = {} # path keys -> torrents
        for torrent in self._torrents:
            path = getattr(torrent, 'content_path', None)
            if path:
                by_path.setdefault(path_keys(path), []).append(torrent)
        parent_of = {} # union-find over paths
        def find(p):
            while parent_of.get(p, p) != p:
                p = parent_of[p]
            return p
        known = set()
        for written, real in by_path:
            known.update((written, real))
            if find(written) != find(real): # Two names of one place (symbolic link)
                parent_of[find(written)] = find(real)
        for path in known:
            ancestor = parent_key(path)
            while ancestor and ancestor != parent_key(ancestor):
                if ancestor in known and find(path) != find(ancestor): # Inside another torrent's folder
                    parent_of[find(path)] = find(ancestor)
                ancestor = parent_key(ancestor)
        groups = {}
        for (_, real), owners in by_path.items():
            groups.setdefault(find(real), []).extend(owners)
        for members in groups.values():
            if len(members) > 1:
                Task._join_share_group(members)

        # Torrents without a folder of their own keep their files loose in a folder next to other
        # torrents' files. Whether they share files can only be told from their file lists, which
        # cost a request each: do it only when a free space condition needs to know.
        # The same goes for torrents made of symbolic links to another torrent's files (reads the folders).
        loose = {}
        for torrent in self._torrents:
            storage = getattr(torrent, 'storage_path', None)
            if storage and not getattr(torrent, 'content_path', None):
                loose.setdefault(path_keys(storage), []).append(torrent)
        todo = {} # hash -> torrents it may share files with, for the torrents not looked at yet
        linked = [] # Filled once, by the first torrent that is asked about
        def resolve(torrent):
            if len(linked) == 0:
                linked.append(True)
                self._add_linked(todo)
            Task._resolve_shared(torrent, todo)
        for torrent in self._torrents:
            path = getattr(torrent, 'content_path', None)
            candidates = []
            if path:
                candidates = [t for folder, ts in loose.items() if keys_nested(path_keys(path), folder) for t in ts]
            elif getattr(torrent, 'storage_path', None):
                folder = path_keys(torrent.storage_path)
                candidates = [t for f, ts in loose.items() if keys_nested(f, folder) for t in ts if t is not torrent] + \
                    [t for p, ts in by_path.items() if keys_nested(p, folder) for t in ts]
            if len(candidates) > 0:
                todo[torrent.hash] = candidates
            torrent.set_share_resolver(lambda t=torrent: resolve(t))

    # Where the links of a torrent lead to (see link_targets)
    @staticmethod
    def _links_of(torrent):
        if getattr(torrent, 'content_path', None):
            return link_targets(torrent.content_path)
        storage = getattr(torrent, 'storage_path', None)
        if storage and holds_links(storage): # Its files are loose in a folder with links
            return [(path_keys(f)[1], False) for f in Task._files_of(torrent) or []]
        return []

    # Add the pairs of torrents that may share files through links to `todo` (see _mark_shared_files)
    def _add_linked(self, todo):
        at, below = {}, {} # location -> torrents that are stored there / somewhere inside it
        for torrent in self._torrents:
            path = getattr(torrent, 'content_path', None) or getattr(torrent, 'storage_path', None)
            if path:
                place = path_keys(path)[1]
                at.setdefault(place, []).append(torrent)
                while place != parent_key(place):
                    place = parent_key(place)
                    below.setdefault(place, []).append(torrent)
        for torrent in self._torrents:
            found = {}
            for place, is_folder in Task._links_of(torrent):
                if is_folder:
                    found.update((t.hash, t) for t in below.get(place, []))
                while place != parent_key(place):
                    found.update((t.hash, t) for t in at.get(place, []))
                    place = parent_key(place)
            found.pop(torrent.hash, None)
            for other in found.values():
                todo.setdefault(torrent.hash, []).append(other)
                todo.setdefault(other.hash, []).append(torrent)

    # Put torrents in one share group (merging the groups they are already in)
    @staticmethod
    def _join_share_group(torrents):
        members = []
        for torrent in torrents:
            for member in getattr(torrent, 'share_group', None) or (torrent,):
                if member not in members:
                    members.append(member)
        members = tuple(members)
        for member in members:
            member.shares_files = True
            member.share_group = members

    # Find which torrents really use files of `torrent`, and group them. The torrents found are looked at
    # too (they may share other files with torrents that `torrent` doesn't touch), so that the group is
    # complete whichever of its torrents is asked about first.
    @staticmethod
    def _resolve_shared(torrent, todo):
        queue = [torrent]
        while len(queue) > 0:
            current = queue.pop()
            candidates = todo.pop(current.hash, None)
            if candidates is None:
                continue # Already looked at (or nothing it could share with)
            # Asked both ways: deleting links doesn't harm the original, but the original is still in use by them
            sharing = [other for other in candidates if Task._shares_files(current, [other]) is not None or
                Task._shares_files(other, [current]) is not None]
            if not getattr(current, 'content_path', None) and current.files_error:
                current.share_unknown = True # Can't be removed safely now: don't count on its space
            if len(sharing) > 0:
                Task._join_share_group([current] + sharing)
                queue.extend(sharing)

    # Apply strategies
    def _apply_strategies(self):
        self._mark_shared_files()
        for strategy in self._strategies:
            delete_data = self._delete_data if strategy.delete_data is None else strategy.delete_data
            # Tell the strategy what earlier strategies already remove, so space/count limits
            # don't remove more than needed
            freeing = set(t for t in self._remove if self._delete_data_of.get(t.hash, self._delete_data))
            strategy.execute(self._client_status, self._torrents, going_away = set(self._remove),
                freeing = freeing, deletes_data = delete_data)
            self._remove.update(strategy.remove_list)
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
        groups = self._plan_removal()
        # Making the plan can take a while (file lists). A torrent added since the start of the run may use the
        # files that are about to be deleted (e.g. a cross-seed), so look for new ones and check against them too.
        while len(groups[True]) > 0 and self._add_new_torrents():
            groups = self._plan_removal()
        for delete_data in (False, True):
            if len(groups[delete_data]) > 0:
                self._remove_group(groups[delete_data], delete_data)

    # Add the torrents that were added to the client since the list was read. They are not removed in this run
    # (the strategies haven't seen them). Returns whether there are any.
    # An error stops the task: without the current list, deleting data isn't safe.
    def _add_new_torrents(self):
        known = set(t.hash for t in self._torrents) | self._disappeared
        found = False
        for hash_value in self._client.torrents_list():
            if hash_value in known:
                continue
            torrent = self._client.torrent_properties(hash_value)
            if torrent is None: # Removed again already
                self._disappeared.add(hash_value)
                continue
            self._logger.info('The torrent %s was added during this run.', torrent.name)
            self._torrents.add(torrent)
            found = True
        return found

    # --view: show what a real run would do, including data deletion and cross-seed protection
    def _show_plan(self):
        groups = self._plan_removal()
        if len(groups[True]) + len(groups[False]) == 0:
            self._logger.info('Preview: nothing would be removed.')
            return
        counter = SpaceCounter()
        counter.mark_gone(list(groups[True].values()) + list(groups[False].values()))
        freed = sum(counter.credit(t) for t in groups[True].values())
        self._logger.info('Preview (--view, nothing removed): %d torrent(s) would be removed WITH their data '
            '(about %s freed), %d without their data.', len(groups[True]), convert_bytes(freed), len(groups[False]))
        for delete_data in (True, False):
            for torrent in sorted(groups[delete_data].values(), key=lambda t: str(t.name)):
                self._logger.info('  would remove %s %s', torrent.name,
                    'and delete its data' if delete_data else '(data kept)')

    # Decide, for every torrent to remove, whether its data is deleted: {True: {hash: torrent}, False: ...}
    # A torrent whose data can't be deleted safely now, because the client didn't tell whether a kept torrent
    # uses the same files, is not removed in this run.
    def _plan_removal(self):
        forget_links()
        self._load_exact_paths()
        while True:
            # Group the torrents by whether their data must be deleted too
            groups = {False: {}, True: {}}
            removing = set(t.hash for t in self._remove)
            kept = [t for t in self._torrents if t.hash not in removing]
            protected, unsure = [], []
            for torrent in self._remove:
                delete_data = self._delete_data_of.get(torrent.hash, self._delete_data)
                if delete_data:
                    shared_with = Task._shares_files(torrent, kept)
                    if shared_with is not None:
                        # Cross-seeding: deleting the files would break the torrent that is kept
                        protected.append((torrent, shared_with))
                        delete_data = False
                    else:
                        other = Task._may_share_files(torrent, kept)
                        if other is not None:
                            unsure.append((torrent, other))
                            continue
                groups[delete_data][torrent.hash] = torrent
            if len(unsure) == 0:
                break
            for torrent, other in unsure:
                self._logger.warning('The torrent %s (%s) is not removed in this run: its data would be deleted too, but '
                    'the client did not return the file list needed to check that the torrent %s (%s), which is kept, '
                    "doesn't use the same files%s. The next run tries again.",
                    torrent.name, torrent.hash[:8], other.name, other.hash[:8],
                    ' (%s)' % (torrent.files_error or other.files_error) if torrent.files_error or other.files_error else '')
                self._remove.discard(torrent)
            self._success = False
            # These torrents are kept now, so check the others against them too
        for torrent, shared_with in protected:
            self._logger.warning('The torrent %s (%s) uses the same files as the torrent %s (%s), which is not '
                'being removed (cross-seeding). It will be removed WITHOUT deleting its data.',
                torrent.name, torrent.hash[:8], shared_with.name, shared_with.hash[:8])
        return groups

    # Before planning a removal: get the exact paths of the torrents whose data is deleted and of the kept ones
    def _load_exact_paths(self):
        with_data = [t for t in self._remove if self._delete_data_of.get(t.hash, self._delete_data)]
        if len(with_data) == 0:
            return
        for torrent in self._torrents: # A file list that failed earlier in this run gets a second chance
            torrent.retry_files()
        if hasattr(self._client, 'resolve_paths_batch'): # Deluge: one request for all of them
            removing = set(t.hash for t in self._remove)
            try:
                self._client.resolve_paths_batch(with_data + [t for t in self._torrents if t.hash not in removing])
            except Exception as exc:
                self._logger.debug('Cannot resolve torrent paths: %s', exc)
        for torrent in with_data:
            try:
                torrent.resolve_paths() # Exact file locations, where the client needs a request for them
            except Exception as exc:
                self._logger.debug('Cannot resolve the paths of %s: %s', torrent.name, exc)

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
                paths = [p for p in Task._data_paths(torrent) if os.path.exists(p)]
                if len(paths) == 0:
                    self._logger.debug("Can't see the files of %s from this machine; skipping the local file check.",
                        torrent.name)
                    continue
                # The torrent's own files (None if the client can't list them): only these are deleted
                own = Task._files_of(torrent)
                own = [f for f in own if os.path.lexists(f)] if own else None
                local_paths[hash_] = {'paths': paths, 'own': own}
                links, size = 0, 0
                for path in (own if own is not None else paths):
                    n, b = hardlinked_files(path)
                    links, size = links + n, size + b
                if links > 0:
                    self._logger.warning('%d file(s) (%s) of the torrent %s have other hard links, e.g. in a '
                        'Sonarr/Radarr library. Removing the torrent will not free that space until those '
                        'copies are deleted too.' % (links, convert_bytes(size), torrent.name))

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
        def own_left(record): # The torrent's own files that still exist
            return [f for f in record['own'] if os.path.lexists(f)]

        def still_there(record):
            if record['own'] is not None: # Wait for the torrent's own files, not its folder
                return len(own_left(record)) > 0
            return any(os.path.exists(p) for p in record['paths'])

        deadline = time.time() + DATA_REMOVAL_WAIT
        pending = dict((h, r) for h, r in local_paths.items() if still_there(r))
        while len(pending) > 0 and time.time() < deadline:
            time.sleep(1)
            pending = dict((h, r) for h, r in pending.items() if still_there(r))
        if len(local_paths) == 0 and context is not None:
            time.sleep(3) # Nothing visible locally: give the client time to log failures

        # Errors reported by the client (e.g. qBittorrent: "Permission denied")
        errors = {}
        try:
            if hasattr(self._client, 'data_removal_errors'):
                errors = self._client.data_removal_errors(context, [t.name for t in torrents.values()])
        except Exception as exc:
            self._logger.debug('Cannot read data removal errors from the client: %s' % exc)
        # If this machine can see that all of the torrent's own files are gone, the client only failed to
        # remove its folder because of other files in it (e.g. qBittorrent 4.x: "Directory not empty")
        # (client messages name the torrent, so a name counts only if every removed torrent with it is clean)
        gone_hashes = set(h for h, r in local_paths.items() if r['own'] is not None and h not in pending)
        own_files_gone = set(t.name for t in torrents.values()) - \
            set(t.name for h, t in torrents.items() if h not in gone_hashes)
        for name, message in errors.items():
            if name in own_files_gone:
                self._logger.warning('The files of %s were deleted, but the client reported: %s '
                    '(other files are left in its folder)' % (name, message))
            else:
                self._success = False
                self._logger.error('The client failed to delete the files of %s: %s' % (name, message))

        # Files that are still on disk
        for hash_, record in local_paths.items():
            name = torrents[hash_].name
            if record['own'] is not None:
                left = own_left(record)
                if len(left) > 0:
                    hint = 'see the error above' if name in errors else \
                        "check the client's log, the file permissions and its trash setting"
                    self._logger.warning('%d of the files of the removed torrent %s are still on disk (%s): %s%s' % (
                        len(left), name, hint, ', '.join(left[:5]), ', ...' if len(left) > 5 else ''))
                # Other files in the torrent's folder (not part of the torrent)
                own = set(os.path.normpath(f) for f in record['own'])
                extra = []
                for path in record['paths']:
                    if os.path.isdir(path):
                        some, _ = remaining_files(path, limit = 10000)
                        extra.extend(f for f in some if os.path.normpath(f) not in own)
                if len(extra) > 0:
                    self._logger.warning('%d other file(s) were left in the folder of the removed torrent %s (the client '
                        'only deletes the files that belong to the torrent, not e.g. extracted archives or subtitles): '
                        '%s%s' % (len(extra), name, ', '.join(extra[:5]), ', ...' if len(extra) > 5 else ''))
                continue
            if hash_ not in pending:
                continue
            files, total = [], 0
            for path in record['paths']:
                some, count = remaining_files(path)
                files.extend(some)
                total += count
            files = files[:5]
            if total == 0: # Only empty folders left
                continue
            if name in errors:
                hint = 'see the error above'
            elif any(os.path.isdir(path) for path in record['paths']):
                hint = ('the client only deletes the files that belong to the torrent; other files in the folder, '
                    'e.g. extracted archives or subtitles, are kept')
            else:
                hint = "check the client's log and the file permissions"
            self._logger.warning('%d file(s) of the removed torrent %s are still on disk (%s): %s%s' % (
                total, name, hint, ', '.join(files), ', ...' if total > len(files) else ''))

    # The paths to check for leftovers after deleting a torrent's data: its top folder (or its file),
    # or, for a torrent without a folder of its own, its files
    @staticmethod
    def _data_paths(torrent):
        path = getattr(torrent, 'root_path', None) or getattr(torrent, 'content_path', None)
        if path:
            return [path]
        files = Task._files_of(torrent)
        return files or []

    @staticmethod
    def _files_of(torrent):
        try:
            files = torrent.files
        except Exception:
            return None
        return [os.path.normpath(f) for f in files] if files else None

    # Return a torrent from `others` whose files are the same as, inside or around torrent's files,
    # or are symbolic links to them
    @staticmethod
    def _shares_files(torrent, others):
        def keys(paths):
            return [path_keys(p) for p in paths] if paths else None

        path = getattr(torrent, 'content_path', None)
        path = path_keys(path) if path else None
        my_files = None
        if path is None: # No folder of its own: compare file by file
            my_files = keys(Task._files_of(torrent))
            if not my_files:
                return None # Unknown files: nothing to compare (same as before)
        # Deleting through a link to a folder deletes the real files in it (a link to a file only loses the link)
        linked_folders = [target for target, is_folder in link_targets(torrent.content_path) if is_folder] \
            if path is not None else []
        written = set(f[0] for f in my_files or [])
        real = set(f[1] for f in my_files or [])
        for other in others:
            other_path = getattr(other, 'content_path', None)
            if other_path:
                for target, is_folder in link_targets(other_path):
                    if target in real or (path is not None and is_inside(target, path[1])):
                        return other
                    if is_folder and any(is_inside(f, target) for f in ([path[1]] if path is not None else real)):
                        # The link leads to a folder around our files: does the other torrent use them?
                        theirs = [f[1] for f in keys(Task._files_of(other)) or []]
                        if len(theirs) == 0 or any(f in real or (path is not None and is_inside(f, path[1]))
                                for f in theirs):
                            return other
            other_path = path_keys(other_path) if other_path else None
            if path is not None and other_path is not None:
                if keys_nested(path, other_path) or any(is_nested(target, other_path[1]) for target in linked_folders):
                    return other
            elif path is not None:
                # The other torrent's files are loose in a folder; only look if that folder could hold ours,
                # is inside ours, or holds links
                storage = getattr(other, 'storage_path', None)
                if storage and (keys_nested(path, path_keys(storage)) or holds_links(storage) or \
                        any(is_nested(target, path_keys(storage)[1]) for target in linked_folders)):
                    other_files = keys(Task._files_of(other)) or []
                    if any(keys_inside(f, path) or any(is_inside(f[1], target) for target in linked_folders)
                            for f in other_files):
                        return other
            elif other_path is not None:
                if any(keys_inside(f, other_path) for f in my_files):
                    return other
            else:
                storage, other_storage = getattr(torrent, 'storage_path', None), getattr(other, 'storage_path', None)
                if storage and other_storage and (keys_nested(path_keys(storage), path_keys(other_storage)) or \
                        holds_links(storage) or holds_links(other_storage)):
                    if any(f[0] in written or f[1] in real for f in keys(Task._files_of(other)) or []):
                        return other
        return None

    # For a torrent that doesn't seem to share files (see _shares_files): return a torrent from `others` for
    # which that isn't certain, because the client failed to return the files of one of the two
    @staticmethod
    def _may_share_files(torrent, others):
        def uncertain(t):
            return t.paths_unresolved() or bool(not getattr(t, 'content_path', None) and t.files_error)

        def folder(t): # All of the torrent's files are in here
            if t.paths_unresolved():
                path = getattr(t, 'save_path', None)
            else:
                path = getattr(t, 'content_path', None) or getattr(t, 'storage_path', None)
            return path

        mine = folder(torrent)
        if not mine:
            return None
        for other in others:
            if uncertain(torrent) or uncertain(other):
                theirs = folder(other)
                if theirs and (keys_nested(path_keys(mine), path_keys(theirs)) or holds_links(mine) or holds_links(theirs)):
                    return other
        return None

    # Execute. Returns False if some torrents or their data could not be removed.
    def execute(self):
        self._logger.info("Running task '%s'...", self._name)
        try:
            self._login()
            self._get_torrents()
            self._apply_strategies()
            if self._enabled_remove:
                self._remove_torrents()
            else:
                self._show_plan()
        finally:
            # Log out of qBittorrent / disconnect from Deluge
            if self._client is not None and hasattr(self._client, 'close'):
                self._client.close()
        return self._success

    # Get remaining torrents (for tester)
    def get_remaining_torrents(self):
        return self._torrents

    # Get removed torrents (for tester)
    def get_removed_torrents(self):
        return self._remove