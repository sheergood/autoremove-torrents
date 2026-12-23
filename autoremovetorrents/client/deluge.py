# Deluge daemon RPC client (Deluge 1.3.x and 2.x)
# Status keys and RPC methods: https://github.com/deluge-torrent/deluge/blob/develop/deluge/core/
import os
import time
from deluge_client import DelugeRPCClient
from deluge_client.client import DelugeClientException, RemoteException
from ..torrent import Torrent
from ..clientstatus import ClientStatus
from ..torrentstatus import TorrentStatus
from ..exception.connectionfailure import ConnectionFailure
from ..exception.loginfailure import LoginFailure
from ..exception.remotefailure import RemoteFailure
from ..compatibility.inf_ import inf_
from ..exception.invalidconfig import InvalidConfig

# Default port of Deluge daemon
DEFAULT_PORT = 58846
# Timeout (seconds) of every RPC call
RPC_TIMEOUT = 60

class Deluge(object):
    def __init__(self, host):
        # Host
        self._host = host
        # RPC Client
        self._client = None
        # Torrent Properties Cache
        self._torrent_cache = {}
        # Cache Valid Time
        self._refresh_expire_time = 30
        # Last Time of Refreshing Cache
        self._last_refresh = 0

    # Login to Deluge
    def login(self, username, password):
        host, port = Deluge._split_host(self._host)
        if ':' in host:
            # deluge-client only opens IPv4 connections
            raise ConnectionFailure('IPv6 addresses are not supported for Deluge (%s). '
                'Use an IPv4 address or a host name.' % host)

        # Create RPC client and connect to Deluge.
        # No automatic reconnect: deluge-client would send the same call again after reconnecting,
        # e.g. removing torrents twice and then reporting them as failed.
        self._client = DelugeRPCClient(host, port, username, password,
            decode_utf8 = True, automatic_reconnect = False, timeout = RPC_TIMEOUT)
        try:
            self._client.connect()
        except RemoteException as e: # The daemon answered: wrong username or password
            # Display class name of the exception if there is no error messages
            raise LoginFailure(e.args[0].split('\n')[0] if len(e.args) > 0 else e.__class__.__name__)
        except DelugeClientException as e: # Lost connection, timeout, or not a Deluge daemon
            raise ConnectionFailure('Cannot talk to the Deluge daemon at %s:%d (%s). Check that this is the daemon '
                'port (daemon_port in core.conf, default 58846), not the WebUI port (8112).' % (
                host, port, Deluge._error_text(e)))
        except (OSError, IOError) as e: # Connection refused, timeout, DNS failure, SSL errors...
            raise ConnectionFailure('Cannot connect to the Deluge daemon at %s:%d: %s. Check that Deluge is running '
                'and that this is the daemon port (daemon_port in core.conf, default 58846), not the WebUI port '
                '(8112).' % (host, port, e))
        except Exception as e: # e.g. the daemon closed the connection during the handshake
            raise ConnectionFailure('Cannot connect to the Deluge daemon at %s:%d: %s: %s' % (
                host, port, e.__class__.__name__, e))

    # Split 'host', 'host:port', '[IPv6]:port' and optional 'scheme://' prefix
    @staticmethod
    def _split_host(address):
        address = address.strip()
        if '://' in address: # e.g. deluge://127.0.0.1:58846
            address = address.split('://', 1)[1]
        address = address.rstrip('/')
        port = DEFAULT_PORT
        if address.startswith('['): # [IPv6] or [IPv6]:port
            host, _, rest = address[1:].partition(']')
            if rest.startswith(':') and len(rest) > 1:
                port = Deluge._port(rest[1:], address)
        elif address.count(':') == 1: # host:port
            host, port = address.split(':')
            port = Deluge._port(port, address)
        else: # host only, or a bare IPv6 address
            host = address
        return (host, port)

    @staticmethod
    def _port(text, address):
        if not text.isdigit():
            raise InvalidConfig("Deluge host must be 'address:port' of the Deluge daemon (e.g. 127.0.0.1:58846), "
                "not %r. The daemon doesn't use URLs or the WebUI address." % address)
        return int(text)

    # Close the connection to the daemon
    def close(self):
        try:
            if self._client is not None and self._client.connected:
                self._client.disconnect()
        except Exception:
            pass

    # A caller to call deluge api; includes exception processing
    def _call(self, method, *args, **kwargs):
        try:
            return self._client.call(method, *args, **kwargs)
        except RemoteException as e: # An error reported by the daemon
            raise RemoteFailure(Deluge._error_text(e))
        except DelugeClientException as e: # Lost connection, timeout, garbled reply: the connection is unusable
            raise ConnectionFailure(Deluge._error_text(e))
        except (OSError, IOError) as e: # The connection was lost or timed out
            raise ConnectionFailure(str(e) or e.__class__.__name__)

    # First line of an error, or its class name when it has no message
    @staticmethod
    def _error_text(e):
        text = e.args[0].split('\n')[0] if len(e.args) > 0 and isinstance(e.args[0], str) else ''
        return text or e.__class__.__name__

    # Get client status
    def client_status(self):
        cs = ClientStatus()

        # Set remote free space checker
        cs.free_space = self.remote_free_space

        # Get DL/UL information
        # Deluge 2.x still accepts these (deprecated) libtorrent 1.x key names;
        # an unknown key is simply left out of the result
        session_stats = self._call('core.get_session_status', [
            'payload_download_rate',
            'payload_upload_rate',
            'total_payload_download', # Torrent data only (total_download also counts protocol overhead)
            'total_payload_upload',
            'total_download',
            'total_upload',
        ])
        cs.download_speed = session_stats.get('payload_download_rate', 0)
        cs.total_downloaded = session_stats.get('total_payload_download', session_stats.get('total_download', 0))
        cs.upload_speed = session_stats.get('payload_upload_rate', 0)
        cs.total_uploaded = session_stats.get('total_payload_upload', session_stats.get('total_upload', 0))

        return cs

    # Get Deluge version
    def version(self):
        funcs = {
            1: 'daemon.info',        # For Deluge 1.x, use daemon.info
            2: 'daemon.get_version', # For Deluge 2.x, use daemon.get_version
        }
        ver = self._call(funcs[2] if (self._client.deluge_version or 1) >= 2 else funcs[1])
        return ('Deluge %s' % ver)

    # Get API version
    def api_version(self):
        # Returns the protocol version
        return self._client.deluge_protocol_version if self._client.deluge_protocol_version is not None else 'not provided'

    # Get torrent list
    def torrents_list(self):
        # Save hashes
        torrents_hash = []
        # Get torrent list (and their properties)
        torrent_list = self._call('core.get_torrents_status', {}, [
            'active_time',
            'all_time_download',
            'download_location', # Deluge 2.x
            'download_payload_rate',
            'finished_time',
            'hash',
            'label', # Available when the plugin 'label' is enabled
            'name',
            'num_peers',
            'num_seeds',
            'progress',
            'ratio',
            'save_path', # Deluge 1.3.x
            'seeding_time',
            'state',
            'time_added',
            'time_since_transfer',
            'total_peers',
            'total_seeds',
            'total_size',
            'total_uploaded',
            'trackers',
            'upload_payload_rate',
        ])
        # Save properties to cache
        self._torrent_cache = torrent_list
        self._last_refresh = time.time()
        # Return torrent hashes
        for h in torrent_list:
            torrents_hash.append(h)
        return torrents_hash

    # Get Torrent Properties
    # Returns None if the torrent no longer exists
    def torrent_properties(self, torrent_hash):
        # Check cache expiration
        if time.time() - self._last_refresh > self._refresh_expire_time:
            self.torrents_list()
        # Extract properties
        if torrent_hash not in self._torrent_cache: # Removed while scanning
            return None
        torrent = self._torrent_cache[torrent_hash]
        # Create torrent object
        torrent_obj = Torrent()
        torrent_obj.hash = torrent['hash']
        torrent_obj.name = torrent['name']
        # 'label' only exists when the Label plugin is enabled ('' for a torrent without a label)
        torrent_obj.category_unknown = 'label' not in torrent
        torrent_obj.category = [torrent['label']] if torrent.get('label') else []
        torrent_obj.tracker = [tracker['url'] for tracker in torrent['trackers']]
        torrent_obj.status = Deluge._judge_status(torrent['state'])
        # Deluge has no 'stalled' state (StalledUpload/StalledDownload are qBittorrent only)
        torrent_obj.stalled = False
        torrent_obj.stalled_unknown = True
        torrent_obj.size = torrent['total_size']
        # Deluge reports -1 when nothing has been downloaded yet (its 'infinite' ratio)
        torrent_obj.ratio = torrent['ratio'] if torrent['ratio'] >= 0 else \
            (inf_ if torrent['total_uploaded'] > 0 else 0.0)
        torrent_obj.uploaded = torrent['total_uploaded']
        torrent_obj.downloaded = torrent['all_time_download']
        torrent_obj.create_time = int(torrent['time_added'])
        torrent_obj.seeding_time = torrent['seeding_time']
        # active_time: total active seconds; finished_time: active seconds since the download finished
        torrent_obj.downloading_time = max(torrent['active_time'] - torrent['finished_time'], 0)
        torrent_obj.upload_speed = torrent['upload_payload_rate']
        torrent_obj.download_speed = torrent['download_payload_rate']
        # -1 = the tracker didn't report the swarm: use the connected peers, like qBittorrent does
        torrent_obj.seeder = torrent['total_seeds'] if torrent['total_seeds'] >= 0 else torrent['num_seeds']
        torrent_obj.connected_seeder = torrent['num_seeds']
        torrent_obj.leecher = torrent['total_peers'] if torrent['total_peers'] >= 0 else torrent['num_peers']
        torrent_obj.connected_leecher = torrent['num_peers']
        torrent_obj.average_upload_speed = torrent['total_uploaded'] / torrent['active_time'] if torrent['active_time'] > 0 else 0
        if 'finished_time' in torrent:
            download_time = torrent['active_time'] - torrent['finished_time']
            torrent_obj.average_download_speed = torrent['all_time_download'] / download_time if download_time > 0 else 0
        # Deluge 2.x only; -1 means never active, 0 means transferring right now
        if 'time_since_transfer' in torrent:
            torrent_obj.last_activity = torrent['time_since_transfer'] \
                if torrent['time_since_transfer'] >= 0 else None
        torrent_obj.progress = torrent['progress'] / 100 # Accept Range: 0-1
        # Where the torrent's files are (file for single-file torrents, root folder otherwise)
        save_path = torrent.get('download_location') or torrent.get('save_path')
        if save_path and torrent.get('name'):
            # The name is normally the top folder (or the file); it differs only if a custom name was set.
            # Before deleting data, resolve_paths() reads the real file list.
            torrent_obj.content_path = os.path.join(save_path, torrent['name'])
            torrent_obj.save_path = save_path
            torrent_obj.set_paths_resolver(lambda t: self._resolve_paths(t, torrent_hash, save_path))

        return torrent_obj

    # Set the torrent's exact content_path (or, without a top folder, its file list) from the files
    def _resolve_paths(self, torrent_obj, torrent_hash, save_path):
        status = self._call('core.get_torrent_status', torrent_hash, ['files'])
        Deluge._apply_files(torrent_obj, save_path, [f['path'] for f in status.get('files', [])])

    # Resolve many torrents with one request (used for the torrents that are kept, to compare
    # them with the ones whose data is deleted)
    def resolve_paths_batch(self, torrents):
        todo = [t for t in torrents if '_paths_resolver' in t.__dict__ and getattr(t, 'save_path', None)]
        if len(todo) == 0:
            return
        status = self._call('core.get_torrents_status', {'id': [t.hash for t in todo]}, ['files'])
        for torrent_obj in todo:
            # No answer for a torrent: it no longer exists
            files = status.get(torrent_obj.hash, {}).get('files') or []
            Deluge._apply_files(torrent_obj, torrent_obj.save_path, [f['path'] for f in files])
            torrent_obj.__dict__.pop('_paths_resolver', None)

    @staticmethod
    def _apply_files(torrent_obj, save_path, paths):
        if len(paths) == 0:
            return
        paths = [p.replace('\\', '/') for p in paths]
        files = [os.path.join(save_path, p) for p in paths]
        torrent_obj.set_files_loader(lambda: files)
        roots = set(p.split('/', 1)[0] for p in paths)
        if len(paths) == 1:
            torrent_obj.content_path = files[0]
            if '/' in paths[0]: # One file inside a folder: check the folder for leftovers
                torrent_obj.root_path = os.path.join(save_path, roots.pop())
        elif len(roots) == 1 and all('/' in p for p in paths):
            torrent_obj.content_path = os.path.join(save_path, roots.pop())
        else: # Files without a common top folder
            torrent_obj.content_path = None
            torrent_obj.storage_path = save_path

    # Get free space
    def remote_free_space(self, path):
        free_space = self._call('core.get_free_space', path)
        # Deluge returns -1 if the path doesn't exist on the server
        return free_space if free_space is not None and free_space >= 0 else None

    # Judge Torrent Status
    @staticmethod
    def _judge_status(state):
        # Deluge may also return a raw libtorrent state name; treat it as Unknown
        return {
            'Allocating': TorrentStatus.Unknown, # Ignore this state
            'Checking': TorrentStatus.Checking,
            'Downloading': TorrentStatus.Downloading,
            'Error': TorrentStatus.Error,
            'Moving': TorrentStatus.Unknown, # Ignore this state
            'Paused': TorrentStatus.Paused,
            'Queued': TorrentStatus.Queued,
            'Seeding': TorrentStatus.Uploading,
        }.get(state, TorrentStatus.Unknown)

    # Batch Remove Torrents
    def remove_torrents(self, torrent_hash_list, remove_data):
        reasons = {}
        connection_error = False
        try:
            if self._client.deluge_version >= 2: # Method 'core.remove_torrents' is only available in Deluge 2.x
                for torrent_id, error in self._call('core.remove_torrents', torrent_hash_list, remove_data):
                    reasons[torrent_id] = error
            else: # For Deluge 1.x, remove torrents one by one
                for torrent in torrent_hash_list:
                    try:
                        self._call('core.remove_torrent', torrent, remove_data)
                    except RemoteFailure as e:
                        reasons[torrent] = e.args[0]
        except (RemoteFailure, ConnectionFailure) as e:
            # The daemon may have removed some of them before the error (e.g. a timeout); check below
            connection_error = isinstance(e, ConnectionFailure)
            for torrent in torrent_hash_list:
                reasons.setdefault(torrent, str(e))

        # Check which torrents are really gone: Deluge doesn't report every failure,
        # and after an error we don't know what was removed
        still_there = self._existing_hashes(torrent_hash_list, connection_error)
        if still_there is None:
            failed = set(reasons)
        else:
            failed = still_there
        return (
            [torrent for torrent in torrent_hash_list if torrent not in failed],
            [{'hash': torrent, 'reason': reasons.get(torrent, 'The torrent is still in the client after removing it.')}
                for torrent in torrent_hash_list if torrent in failed],
        )

    # Return the set of the given hashes that are still in Deluge, or None if that can't be checked
    def _existing_hashes(self, torrent_hash_list, reconnect = False):
        try:
            if reconnect: # The connection may be broken after a timeout
                self._client.reconnect()
            return set(self._call('core.get_torrents_status', {'id': list(torrent_hash_list)}, ['hash']))
        except Exception:
            return None
