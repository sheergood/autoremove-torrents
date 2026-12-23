#-*- coding:utf-8 -*-
# qBittorrent WebUI API client
#
# Supports the legacy API (qBittorrent 3.x) and the WebUI API v2
# (qBittorrent 4.1 and later, including 5.x). API reference:
#   https://github.com/qbittorrent/qBittorrent/wiki/WebUI-API-(qBittorrent-5.0)
#   https://github.com/qbittorrent/qBittorrent/blob/master/WebAPI_Changelog.md
import os
import re
import requests
import time
from .. import logger
from ..torrent import Torrent
from ..clientstatus import ClientStatus
from ..torrentstatus import TorrentStatus
from ..exception.loginfailure import LoginFailure
from ..exception.connectionfailure import ConnectionFailure
from ..exception.incompatibleapi import IncompatibleAPIVersion
from ..exception.remotefailure import RemoteFailure
from ..exception.invalidconfig import InvalidConfig
from ..util.paths import path_key

# Timeout (seconds) for every request sent to qBittorrent,
# so a hung WebUI can't block the script (and pile up cron jobs) forever
REQUEST_TIMEOUT = 60

class _TimeoutSession(requests.Session):
    def request(self, *args, **kwargs):
        kwargs.setdefault('timeout', REQUEST_TIMEOUT)
        return requests.Session.request(self, *args, **kwargs)

class qBittorrent(object):
    # API Handler for v1 (qBittorrent 3.x)
    class qBittorrentAPIHandlerV1(object):
        def __init__(self, host, session):
            self._host = host
            self._session = session

        # Check API Compatibility
        def check_compatibility(self):
            request = self._session.get(self._host+'/version/api')
            qBittorrent._check_gateway(request, self._host)
            return request.status_code != 404 # compatible if API exsits

        # Get API major version
        def api_major_version(self):
            return 'v1'

        # Get API version
        def api_version(self):
            return self._session.get(self._host+'/version/api')

        # Get client version
        def client_version(self):
            return self._session.get(self._host+'/version/qbittorrent')

        # Login
        def login(self, username, password):
            return self._session.post(self._host+'/login', data={'username':username, 'password':password})

        # Get server state
        def server_state(self):
            return self._session.get(self._host+'/sync/maindata')

        # Transfer info (speeds, totals): qBittorrent 3.x only has it in sync/maindata
        def transfer_info(self, checked):
            return checked(self.server_state()).json()['server_state']

        # Get torrent list
        def torrent_list(self):
            return self._session.get(self._host+'/query/torrents')

        # Get torrent's generic properties
        def torrent_generic_properties(self, torrent_hash):
            return self._session.get(self._host+'/query/propertiesGeneral/'+torrent_hash)

        # Get torrent's tracker
        def torrent_trackers(self, torrent_hash):
            return self._session.get(self._host+'/query/propertiesTrackers/'+torrent_hash)

        # Batch Delete torrents
        def delete_torrents(self, torrent_hash_list):
            return self._session.post(self._host+'/command/delete', data={'hashes':'|'.join(torrent_hash_list)})

        # Batch Delete torrents and data
        def delete_torrents_and_data(self, torrent_hash_list):
            return self._session.post(self._host+'/command/deletePerm', data={'hashes':'|'.join(torrent_hash_list)})

    # API Handler for v2 (qBittorrent 4.1+, 5.x)
    class qBittorrentAPIHandlerV2(object):
        def __init__(self, host, session):
            self._host = host
            self._session = session

        # Check API Compatibility
        # Without a session this endpoint answers 403, which still proves it exists
        def check_compatibility(self):
            request = self._session.get(self._host+'/api/v2/app/webapiVersion')
            qBittorrent._check_gateway(request, self._host)
            return request.status_code != 404 # compatible if API exsits

        # Get API major version
        def api_major_version(self):
            return 'v2'

        # Get API version
        def api_version(self):
            return self._session.get(self._host+'/api/v2/app/webapiVersion')

        # Get client version
        def client_version(self):
            return self._session.get(self._host+'/api/v2/app/version')

        # Login
        def login(self, username, password):
            return self._session.post(self._host+'/api/v2/auth/login', data={'username':username, 'password':password})

        # Get server state
        def server_state(self):
            return self._session.get(self._host+'/api/v2/sync/maindata')

        # Get torrent list
        def torrent_list(self):
            return self._session.get(self._host+'/api/v2/torrents/info')

        # Get torrent's generic properties
        def torrent_generic_properties(self, torrent_hash):
            return self._session.get(self._host+'/api/v2/torrents/properties', params={'hash': torrent_hash})

        # Get torrent's tracker
        def torrent_trackers(self, torrent_hash):
            return self._session.get(self._host+'/api/v2/torrents/trackers', params={'hash':torrent_hash})

        # Transfer info (speeds, totals) without listing every torrent like sync/maindata does
        def transfer_info(self, checked):
            return checked(self._session.get(self._host+'/api/v2/transfer/info')).json()

        # Free space at a path, as seen by qBittorrent (WebAPI 2.15.2+, qBittorrent 5.3+); -1 on error
        def free_space_at_path(self, path):
            return self._session.get(self._host+'/api/v2/app/getFreeSpaceAtPath', params={'path': path})

        # Torrent list filtered by hashes
        def torrent_list_of(self, torrent_hash_list):
            return self._session.get(self._host+'/api/v2/torrents/info', params={'hashes': '|'.join(torrent_hash_list)})

        # Logout
        def logout(self):
            return self._session.post(self._host+'/api/v2/auth/logout')

        # Get the files of a torrent
        def torrent_files(self, torrent_hash):
            return self._session.get(self._host+'/api/v2/torrents/files', params={'hash': torrent_hash})

        # Get preferences
        def preferences(self):
            return self._session.get(self._host+'/api/v2/app/preferences')

        # Get warning and critical log messages newer than last_known_id
        def log_warnings(self, last_known_id):
            return self._session.get(self._host+'/api/v2/log/main', params={
                'normal': 'false', 'info': 'false', 'warning': 'true', 'critical': 'true',
                'last_known_id': last_known_id})

        # Batch Delete torrents
        # The API documents the boolean as the strings 'true'/'false'
        def delete_torrents(self, torrent_hash_list):
            return self._session.post(self._host+'/api/v2/torrents/delete',
                data={'hashes':'|'.join(torrent_hash_list), 'deleteFiles': 'false'})

        # Batch Delete torrents and data
        def delete_torrents_and_data(self, torrent_hash_list):
            return self._session.post(self._host+'/api/v2/torrents/delete',
                data={'hashes':'|'.join(torrent_hash_list), 'deleteFiles': 'true'})

    def __init__(self, host, api_key = None):
        host = host.rstrip('/')
        self._host = host
        if '://' not in host:
            raise InvalidConfig("qBittorrent host must be the WebUI address with http:// or https://, "
                "e.g. http://127.0.0.1:8080, not %r." % host)
        # Logger
        self._logger = logger.Logger.register(__name__)

        # Torrents list (hash -> torrent), read once per run
        self._torrents_list_cache = {}
        self._refresh_time = 0

        # HTTP session shared by the API handlers
        self._session = _TimeoutSession()
        # WebUI API key (qBittorrent 5.2+, WebAPI 2.14.1+); replaces username/password
        self._api_key = api_key
        if api_key:
            self._session.headers['Authorization'] = 'Bearer %s' % api_key

        # Request Handler
        self._request_handler = None
        try:
            for obj in [self.qBittorrentAPIHandlerV2, self.qBittorrentAPIHandlerV1]: # New version API first
                handler = obj(host, self._session)
                if handler.check_compatibility():
                    self._request_handler = handler
                    break
        except requests.exceptions.RequestException as exc:
            raise ConnectionFailure(str(exc))
        if self._request_handler is None:
            raise IncompatibleAPIVersion('Incompatible qbittorrent client. The current API version may be unsupported.')

    # A reverse proxy answers 502/503/504 when qBittorrent behind it is down
    @staticmethod
    def _check_gateway(request, host):
        if request.status_code in (502, 503, 504):
            raise ConnectionFailure('%s answered HTTP %d: the web server is up, but qBittorrent behind it is not '
                'reachable.' % (host, request.status_code))

    # qBittorrent never answers these requests with a web page; a login portal, a wrong path
    # or another program does
    @staticmethod
    def _check_not_html(request, host):
        if request.text.lstrip()[:1] == '<':
            raise ConnectionFailure("%s answered with a web page, not the qBittorrent API. Check the address "
                "(port, any sub-path), or that no login portal (e.g. Authelia, Cloudflare Access) is in front "
                "of it." % host)

    # Send a request and make sure it succeeded
    @staticmethod
    def _checked(request, what):
        if request.status_code == 403:
            raise RemoteFailure('%s: the server returned HTTP 403 (not logged in, or the session expired).' % what)
        if request.status_code == 401:
            raise RemoteFailure('%s: the server returned HTTP 401 (invalid API key, or the request was blocked by '
                'CSRF/Host header protection).' % what)
        if request.status_code >= 400:
            raise RemoteFailure('%s: the server returned HTTP %d.' % (what, request.status_code))
        return request

    # WebAPI version as a tuple, e.g. (2, 16, 2); (0,) if unknown
    def _webapi_version(self):
        if getattr(self, '_webapi_version_cache', None) is None:
            try:
                text = self._request_handler.api_version().text.strip()
                self._webapi_version_cache = tuple(int(x) for x in text.split('.'))
            except Exception:
                self._webapi_version_cache = (0,)
        return self._webapi_version_cache

    # End the WebUI session (each run would otherwise leave one open until it times out)
    def close(self):
        if self._api_key or not getattr(self, '_logged_in', False):
            return
        try:
            if hasattr(self._request_handler, 'logout'):
                self._request_handler.logout()
        except Exception:
            pass

    # Login to qBittorrent
    def login(self, username, password):
        # API keys don't use a login session (auth/* endpoints reject them)
        if self._api_key:
            try:
                request = self._request_handler.client_version()
            except requests.exceptions.RequestException as exc:
                raise ConnectionFailure(str(exc))
            qBittorrent._check_gateway(request, self._host)
            if request.status_code in (401, 403):
                raise LoginFailure('qBittorrent rejected the API key (HTTP %d): the key is wrong, no API key is set '
                    'in qBittorrent, or this qBittorrent is older than 5.2.' % request.status_code)
            if request.status_code != 200:
                raise LoginFailure('The server returned HTTP %d.' % request.status_code)
            qBittorrent._check_not_html(request, self._host)
            return

        try:
            request = self._request_handler.login(username, password)
        except requests.exceptions.RequestException as exc:
            raise ConnectionFailure(str(exc))

        # qBittorrent < 5.2: HTTP 200 with body 'Ok.' or 'Fails.'
        # qBittorrent >= 5.2: HTTP 200/204 on success, 401 on wrong credentials
        qBittorrent._check_gateway(request, self._host)
        if request.status_code in (200, 204):
            if request.text.strip() == 'Fails.':
                raise LoginFailure('Wrong username or password.')
            qBittorrent._check_not_html(request, self._host)
            self._logged_in = True
        elif request.status_code == 401:
            raise LoginFailure('Wrong username or password (HTTP 401). If the credentials are right, '
                'check the WebUI "Host header validation" and CSRF settings, or your reverse proxy.')
        elif request.status_code == 403:
            raise LoginFailure('Your IP address is banned by qBittorrent after too many failed login attempts (HTTP 403).')
        else:
            raise LoginFailure('The server returned HTTP %d.' % request.status_code)

    # Send a request; network errors and invalid replies become our own exceptions
    def _request(self, call, what, *args):
        try:
            return qBittorrent._checked(call(*args), what)
        except requests.exceptions.RequestException as exc:
            raise ConnectionFailure('%s: %s' % (what, exc))

    @staticmethod
    def _json(request, what):
        try:
            return request.json()
        except ValueError:
            raise RemoteFailure('%s: the server did not return JSON (is host the qBittorrent WebUI?).' % what)

    # Get client status
    def client_status(self):
        try:
            status = self._request_handler.transfer_info(lambda r: qBittorrent._checked(r, 'Getting transfer info'))
        except ValueError: # (requests' JSON error is also a RequestException, so this comes first)
            raise RemoteFailure('Getting transfer info: the server did not return JSON (is host the qBittorrent WebUI?).')
        except requests.exceptions.RequestException as exc:
            raise ConnectionFailure('Getting transfer info: %s' % exc)

        cs = ClientStatus()
        # Remote free space checker
        cs.free_space = self.remote_free_space
        # Downloading speed and downloaded size
        cs.download_speed = status['dl_info_speed']
        cs.total_downloaded = status['dl_info_data']
        # Uploading speed and uploaded size
        cs.upload_speed = status['up_info_speed']
        cs.total_uploaded = status['up_info_data']

        return cs

    # Get qBittorrent Version
    def version(self):
        request = self._request(self._request_handler.client_version, 'Getting client version')
        return ('qBittorrent %s' % request.text)

    # Get API version
    def api_version(self):
        request = self._request(self._request_handler.api_version, 'Getting API version')
        return ('%s (%s)' % (request.text, self._request_handler.api_major_version()))

    # Get Torrents List
    def torrents_list(self):
        result = self._json(self._request(self._request_handler.torrent_list, 'Getting torrent list'),
            'Getting torrent list')
        # Index by hash
        self._torrents_list_cache = dict((torrent['hash'], torrent) for torrent in result)
        self._refresh_time = time.time()
        return [torrent['hash'] for torrent in result]

    # Get Torrent Properties
    # Returns None if the torrent no longer exists
    def torrent_properties(self, torrent_hash):
        torrent = self._torrents_list_cache.get(torrent_hash)
        if torrent is None:
            return None

        # qBittorrent 4.2+ (WebAPI 2.8.1+) lists everything we need in torrents/info.
        # Older versions need one 'properties' request per torrent.
        properties = None
        if 'seeding_time' not in torrent or 'time_active' not in torrent:
            try:
                properties_request = self._request_handler.torrent_generic_properties(torrent_hash)
            except requests.exceptions.RequestException as exc:
                raise ConnectionFailure('Getting torrent properties: %s' % exc)
            if properties_request.status_code == 404: # Removed meanwhile (e.g. by Sonarr/Radarr)
                self._logger.warning('Torrent %s (%s) disappeared during scanning; skipped.' % (torrent['name'], torrent_hash))
                return None
            properties = self._json(qBittorrent._checked(properties_request, 'Getting torrent properties'),
                'Getting torrent properties')

        # Create torrent object
        torrent_obj = Torrent()
        torrent_obj.hash = torrent['hash']
        torrent_obj.name = torrent['name']
        # The category list will be empty if a torrent was not specified categories
        torrent_obj.category = []
        if 'category' in torrent:
            torrent_obj.category = [torrent['category']] if torrent['category'] else []
        elif 'label' in torrent:
            torrent_obj.category = [torrent['label']] if torrent['label'] else []
        # Trackers need one request per torrent, so they are only fetched when used (tracker filters, logs).
        # Includes the special '** [DHT] **', '** [PeX] **' and '** [LSD] **' entries.
        torrent_obj.set_tracker_loader(lambda: self._trackers(torrent_hash))
        torrent_obj.status = qBittorrent._judge_status(torrent['state'])
        torrent_obj.stalled = torrent['state'] == 'stalledUP' or torrent['state'] == 'stalledDL'
        torrent_obj.size = torrent['size']
        torrent_obj.ratio = torrent['ratio']
        if properties is None:
            # Same values (and the same formulas) as the 'properties' endpoint
            active_time = torrent['time_active']
            seeding_time = torrent['seeding_time']
            torrent_obj.uploaded = torrent['uploaded']
            torrent_obj.downloaded = torrent['downloaded']
            torrent_obj.create_time = torrent['added_on']
            torrent_obj.seeding_time = seeding_time
            torrent_obj.downloading_time = max(active_time - seeding_time, 0)
            torrent_obj.upload_speed = torrent['upspeed']
            torrent_obj.download_speed = torrent['dlspeed']
            # qBittorrent already falls back to the peer list when the tracker doesn't report the swarm;
            # guard against -1 anyway
            torrent_obj.seeder = torrent['num_complete'] if torrent['num_complete'] >= 0 else torrent['num_seeds']
            torrent_obj.connected_seeder = torrent['num_seeds']
            torrent_obj.leecher = torrent['num_incomplete'] if torrent['num_incomplete'] >= 0 else torrent['num_leechs']
            torrent_obj.connected_leecher = torrent['num_leechs']
            torrent_obj.average_upload_speed = torrent['uploaded'] / active_time if active_time > 0 else 0
            torrent_obj.average_download_speed = torrent['downloaded'] / (active_time - seeding_time) \
                if active_time - seeding_time > 0 else 0
        else:
            torrent_obj.uploaded = properties['total_uploaded']
            torrent_obj.downloaded = properties['total_downloaded']
            torrent_obj.create_time = properties['addition_date']
            torrent_obj.seeding_time = properties['seeding_time']
            # Total active time minus seeding time is the downloading time
            if 'time_elapsed' in properties:
                torrent_obj.downloading_time = max(properties['time_elapsed'] - properties['seeding_time'], 0)
            torrent_obj.upload_speed = properties['up_speed']
            torrent_obj.download_speed = properties['dl_speed']
            # -1 = unknown (qBittorrent normally falls back to the peer list itself)
            torrent_obj.connected_seeder = max(properties['seeds'], 0)
            torrent_obj.connected_leecher = max(properties['peers'], 0)
            torrent_obj.seeder = properties['seeds_total'] if properties['seeds_total'] >= 0 else torrent_obj.connected_seeder
            torrent_obj.leecher = properties['peers_total'] if properties['peers_total'] >= 0 else torrent_obj.connected_leecher
            # -1 means unknown (e.g. never active)
            torrent_obj.average_upload_speed = max(properties['up_speed_avg'], 0)
            torrent_obj.average_download_speed = max(properties['dl_speed_avg'], 0)
        # For qBittorrent 3.x, the last activity field doesn't exist.
        # We need to check the existence
        if 'last_activity' in torrent:
            # Convert to time interval since last activity
            torrent_obj.last_activity = max(self._refresh_time - torrent['last_activity'], 0) \
                if torrent['last_activity'] > 0 else None
        torrent_obj.progress = torrent['progress']
        torrent_obj.content_path = qBittorrent._content_path(torrent)
        torrent_obj.path_is_guess = 'content_path' not in torrent # Older qBittorrent; wrong for a custom name
        # The torrent's top folder (qBittorrent 4.4+): for a single file inside a folder, content_path
        # is the file but leftovers (e.g. extracted archives) sit in this folder
        if torrent.get('root_path') and torrent_obj.content_path:
            torrent_obj.root_path = torrent['root_path']
        if torrent_obj.content_path is None and torrent.get('content_path'):
            # No folder of its own: its files are loose in the save folder, next to other torrents' files
            torrent_obj.storage_path = torrent['content_path']
        if torrent.get('content_path') and self._request_handler.api_major_version() == 'v2':
            # The exact files, loaded only when needed (data checks, cross-seed checks)
            torrent_obj.set_files_loader(lambda: self._files(torrent_hash, torrent['content_path']))

        return torrent_obj

    # Where the torrent's files are: the file of a single-file torrent, or the torrent's own folder.
    # None when the torrent has no folder of its own ("Don't create subfolder" layout, or no metadata yet):
    # then qBittorrent reports the whole save folder, which also holds other torrents' files.
    @staticmethod
    def _content_path(torrent):
        if 'content_path' not in torrent:
            # Older qBittorrent: the best guess is the save folder plus the name
            if not torrent.get('save_path') or not torrent.get('name'):
                return None
            content_path = os.path.join(torrent['save_path'], torrent['name'])
        else:
            content_path = torrent['content_path']
            if not content_path: # Empty while a magnet link has no metadata yet: no files, no path
                return None
        # Compared as path keys: the client may run on Windows (D:\dl\ and d:/DL are the same folder)
        normalized = path_key(content_path)
        for key in ('save_path', 'download_path'):
            if torrent.get(key) and path_key(torrent[key]) == normalized:
                return None
        return content_path

    # Get the absolute paths of a torrent's files (None if it has none; an error if they can't be listed).
    # File names are relative to the torrent's storage folder, which is worked out from content_path:
    # the file itself (one file), the top folder (several files), or the storage folder (no top folder).
    def _files(self, torrent_hash, content_path):
        action = 'Getting the file list of a torrent'
        try:
            request = self._request_handler.torrent_files(torrent_hash)
        except requests.exceptions.RequestException as exc:
            raise ConnectionFailure('%s: %s' % (action, exc))
        if request.status_code == 404: # The torrent no longer exists
            return None
        names = [f['name'].replace('\\', '/') for f in self._json(qBittorrent._checked(request, action), action)]
        if len(names) == 0:
            return None
        raw = content_path.replace('\\', '/').rstrip('/')
        if len(names) == 1:
            base = raw[:-len(names[0])] if raw.endswith('/' + names[0]) else os.path.dirname(raw)
        else:
            roots = set(name.split('/', 1)[0] for name in names)
            root = roots.pop() if len(roots) == 1 and all('/' in name for name in names) else None
            base = os.path.dirname(raw) if root and raw.endswith('/' + root) else raw
        return [os.path.join(base, name) for name in names]

    # Get the tracker URLs of a torrent (empty if the torrent no longer exists)
    def _trackers(self, torrent_hash):
        try:
            request = self._request_handler.torrent_trackers(torrent_hash)
        except requests.exceptions.RequestException as exc:
            raise ConnectionFailure('Getting torrent trackers: %s' % exc)
        if request.status_code == 404:
            return []
        trackers = self._json(qBittorrent._checked(request, 'Getting torrent trackers'), 'Getting torrent trackers')
        return [tracker['url'] for tracker in trackers]

    # Get free space
    def remote_free_space(self, path):
        # qBittorrent 5.3+ (WebAPI 2.15.2+) can check any path
        if path and hasattr(self._request_handler, 'free_space_at_path') and self._webapi_version() >= (2, 15, 2):
            try:
                request = self._request_handler.free_space_at_path(path)
                if request.status_code == 200:
                    free = int(request.text.strip())
                    if free >= 0:
                        return free
                    # The path (or its drive) isn't available: another disk's free space would be wrong
                    self._logger.warning("qBittorrent can't check the free space of %s (is the drive "
                        "mounted?)." % path)
                    return None
                # Endpoint not available: fall back to the default save folder below
            except requests.exceptions.RequestException as exc:
                raise ConnectionFailure('Getting free space: %s' % exc)
            except ValueError:
                return None
        else:
            self._logger.info('Free space: this qBittorrent version reports only its default save folder; '
                'the path %s is not checked (qBittorrent 5.3+ checks it).' % path)
        status = self._json(self._request(self._request_handler.server_state, 'Getting server state'),
            'Getting server state')['server_state']

        # There is no free space data in qBittorrent 3.x
        if 'free_space_on_disk' in status:
            return status['free_space_on_disk']
        return None

    # Judge Torrent Status
    # State names: https://github.com/qbittorrent/qBittorrent/blob/master/src/webui/api/serialize/serialize_torrent.cpp
    @staticmethod
    def _judge_status(state):
        # pausedXX (qBittorrent < 5.0) was renamed to stoppedXX in qBittorrent 5.0
        if state in ('downloading', 'stalledDL', 'forcedDL', 'metaDL', 'forcedMetaDL'):
            status = TorrentStatus.Downloading
        elif state in ('queuedDL', 'queuedUP'):
            status = TorrentStatus.Queued
        elif state in ('uploading', 'stalledUP', 'forcedUP'):
            status = TorrentStatus.Uploading
        elif state in ('checkingUP', 'checkingDL', 'checkingResumeData'):
            status = TorrentStatus.Checking
        elif state in ('pausedUP', 'pausedDL', 'stoppedUP', 'stoppedDL'):
            status = TorrentStatus.Paused
        elif state in ('error', 'missingFiles'):
            status = TorrentStatus.Error
        else: # allocating, moving, unknown
            status = TorrentStatus.Unknown
        return status

    # Called before removing torrents with their data.
    # Returns a context for data_removal_errors().
    def before_data_removal(self):
        handler = self._request_handler
        if not hasattr(handler, 'log_warnings'): # qBittorrent 3.x
            return None
        # qBittorrent 5.0+ can move removed files to the trash instead of deleting them
        try:
            prefs = handler.preferences()
            if prefs.status_code == 200 and prefs.json().get('torrent_content_remove_option') == 'MoveToTrash':
                self._logger.warning('qBittorrent is set to MOVE removed files TO THE TRASH, so they still use disk space. '
                    'To delete them for real, set Options -> Advanced -> "Torrent content removing mode" to '
                    '"Delete files permanently".')
        except (requests.exceptions.RequestException, ValueError):
            pass
        # Remember the newest log message, to read only the messages logged during the removal
        try:
            messages = handler.log_warnings(-1)
            if messages.status_code == 200:
                ids = [m['id'] for m in messages.json()]
                return {'last_log_id': max(ids) if ids else -1}
        except (requests.exceptions.RequestException, ValueError, KeyError):
            pass
        return None

    # qBittorrent deletes files in the background after the API call returns and only writes failures
    # (e.g. "Permission denied") to its log. Returns {torrent name: error message}.
    def data_removal_errors(self, context, torrent_names):
        if context is None:
            return {}
        errors = {}
        try:
            messages = self._request_handler.log_warnings(context['last_log_id'])
            if messages.status_code != 200:
                return {}
            # Messages are translated and quote the name differently: "x" 'x' «x» „x“ 「x」 or Torrent(x)
            # (Japanese). Match the whole quoted name: the name alone would also match other torrents
            # (Ubuntu in "Ubuntu-24.04", 1080p in "[Show] Episode [1080p]")
            patterns = dict((name, qBittorrent._quoted_name_pattern(name)) for name in torrent_names)
            for message in messages.json():
                text = message.get('message', '')
                for name, pattern in patterns.items():
                    if pattern.search(text):
                        errors[name] = text
        except (requests.exceptions.RequestException, ValueError, KeyError):
            pass
        return errors

    # Quote pairs used around torrent names in qBittorrent's log messages (all translations)
    QUOTE_PAIRS = [('"', '"'), ("'", "'"), ('\u00ab', '\u00bb'), ('\u201e', '\u201c'), ('\u201c', '\u201d'),
        ('\u2018', '\u2019'), ('\u300c', '\u300d'), ('\u300e', '\u300f'), ('\u300a', '\u300b')]

    @staticmethod
    def _quoted_name_pattern(name):
        name = re.escape(name)
        # The opening quote starts the value (start, space or colon before it)
        quoted = '|'.join(re.escape(o) + r'\s*' + name + r'\s*' + re.escape(c) for o, c in qBittorrent.QUOTE_PAIRS)
        return re.compile(r'(?:^|(?<=[\s:\uff1a]))(?:' + quoted + r')|Torrent\(' + name + r'\)')

    # Batch Remove Torrents
    # Return values: (success_hash_list, failed_list -> {hash: reason, ...})
    def remove_torrents(self, torrent_hash_list, remove_data):
        error = None
        try:
            request = self._request_handler.delete_torrents_and_data(torrent_hash_list) if remove_data \
                else self._request_handler.delete_torrents(torrent_hash_list)
            if request.status_code not in (200, 204):
                error = 'The server responses HTTP %d.' % request.status_code
        except requests.exceptions.RequestException as exc:
            # The request may still have been processed (e.g. a timeout); check below
            error = str(exc)

        # The API answers 200 even for torrents it didn't remove, so check which ones are still there
        still_there = self._existing_hashes(torrent_hash_list)
        if still_there is None: # Can't check
            if error is not None:
                return ([], [{'hash': torrent, 'reason': error} for torrent in torrent_hash_list])
            return (torrent_hash_list, [])
        return (
            [torrent for torrent in torrent_hash_list if torrent not in still_there],
            [{'hash': torrent, 'reason': error or 'The torrent is still in the client after removing it.'}
                for torrent in torrent_hash_list if torrent in still_there],
        )

    # Return the set of the given hashes that are still in the client, or None if that can't be checked
    def _existing_hashes(self, torrent_hash_list):
        if self._request_handler.api_major_version() != 'v2':
            return None
        try:
            # In batches: a long URL can be rejected by a reverse proxy (HTTP 414)
            still_there = set()
            for i in range(0, len(torrent_hash_list), 100):
                batch = torrent_hash_list[i:i + 100]
                request = self._request_handler.torrent_list_of(batch)
                if request.status_code != 200:
                    return None
                wanted = set(batch)
                still_there.update(torrent['hash'] for torrent in request.json() if torrent['hash'] in wanted)
            return still_there
        except Exception: # Can't check; never let the check itself fail the removal
            return None
