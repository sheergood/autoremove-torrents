# Deluge daemon RPC client (Deluge 1.3.x and 2.x)
# Status keys and RPC methods: https://github.com/deluge-torrent/deluge/blob/develop/deluge/core/
import os
import time
from deluge_client import DelugeRPCClient
from deluge_client.client import DelugeClientException
from ..torrent import Torrent
from ..clientstatus import ClientStatus
from ..torrentstatus import TorrentStatus
from ..exception.connectionfailure import ConnectionFailure
from ..exception.loginfailure import LoginFailure
from ..exception.remotefailure import RemoteFailure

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

        # Create RPC client and connect to Deluge
        self._client = DelugeRPCClient(host, port, username, password,
            decode_utf8 = True, timeout = RPC_TIMEOUT)
        try:
            self._client.connect()
        except DelugeClientException as e:
            # Display class name of the exception if there is no error messages
            raise LoginFailure(e.args[0].split('\n')[0] if len(e.args) > 0 else e.__class__.__name__)
        except (OSError, IOError) as e: # Connection refused, timeout, DNS failure, SSL errors...
            raise ConnectionFailure('Cannot connect to the Deluge daemon at %s:%d: %s' % (host, port, e))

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
                port = int(rest[1:])
        elif address.count(':') == 1: # host:port
            host, port = address.split(':')
            port = int(port)
        else: # host only, or a bare IPv6 address
            host = address
        return (host, port)

    # A caller to call deluge api; includes exception processing
    def _call(self, method, *args, **kwargs):
        try:
            return self._client.call(method, *args, **kwargs)
        except DelugeClientException as e:
            # Raise our own exception
            raise RemoteFailure(e.args[0].split('\n')[0] if len(e.args) > 0 else e.__class__.__name__)
        except (OSError, IOError) as e: # The connection was lost or timed out
            raise ConnectionFailure(str(e))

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
            'total_download',
            'total_upload',
        ])
        cs.download_speed = session_stats.get('payload_download_rate', 0)
        cs.total_downloaded = session_stats.get('total_download', 0)
        cs.upload_speed = session_stats.get('payload_upload_rate', 0)
        cs.total_uploaded = session_stats.get('total_upload', 0)

        return cs

    # Get Deluge version
    def version(self):
        funcs = {
            1: 'daemon.info',        # For Deluge 1.x, use daemon.info
            2: 'daemon.get_version', # For Deluge 2.x, use daemon.get_version
        }
        ver = self._call(funcs[self._client.deluge_version])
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
        # 'label' only exists when the Label plugin is enabled
        torrent_obj.category = [torrent['label']] if torrent.get('label') else []
        torrent_obj.tracker = [tracker['url'] for tracker in torrent['trackers']]
        torrent_obj.status = Deluge._judge_status(torrent['state'])
        # Deluge has no 'stalled' state (StalledUpload/StalledDownload are qBittorrent only)
        torrent_obj.stalled = False
        torrent_obj.size = torrent['total_size']
        torrent_obj.ratio = torrent['ratio']
        torrent_obj.uploaded = torrent['total_uploaded']
        torrent_obj.downloaded = torrent['all_time_download']
        torrent_obj.create_time = int(torrent['time_added'])
        torrent_obj.seeding_time = torrent['seeding_time']
        # active_time: total active seconds; finished_time: active seconds since the download finished
        torrent_obj.downloading_time = max(torrent['active_time'] - torrent['finished_time'], 0)
        torrent_obj.upload_speed = torrent['upload_payload_rate']
        torrent_obj.download_speed = torrent['download_payload_rate']
        torrent_obj.seeder = torrent['total_seeds']
        torrent_obj.connected_seeder = torrent['num_seeds']
        torrent_obj.leecher = torrent['total_peers']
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
        if save_path:
            torrent_obj.content_path = os.path.join(save_path, torrent['name'])

        return torrent_obj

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
        if self._client.deluge_version >= 2: # Method 'core.remove_torrents' is only available in Deluge 2.x
            failures = self._call('core.remove_torrents', torrent_hash_list, remove_data)
            failed_hash = [torrent[0] for torrent in failures]
            return (
                [torrent for torrent in torrent_hash_list if torrent not in failed_hash],
                [{
                    'hash': torrent[0],
                    'reason': torrent[1],
                } for torrent in failures],
            )
        else: # For Deluge 1.x, remove torrents one by one
            success_hash = []
            failures = []
            for torrent in torrent_hash_list:
                try:
                    self._call('core.remove_torrent', torrent, remove_data)
                    success_hash.append(torrent)
                except RemoteFailure as e:
                    failures.append({
                        'hash': torrent,
                        'reason': e.args[0],
                    })
            return (success_hash, failures)
