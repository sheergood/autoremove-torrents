#-*- coding:utf-8 -*-
import math
from . import logger
from .condition.avgdownloadspeed import AverageDownloadSpeedCondition
from .condition.avguploadspeed import AverageUploadSpeedCondition
from .condition.connectedleecher import ConnectedLeecherCondition
from .condition.connectedseeder import ConnectedSeederCondition
from .condition.createtime import CreateTimeCondition
from .condition.downloaded import DownloadsCondition
from .condition.downloadspeed import DownloadSpeedCondition
from .condition.donothing import EmptyCondition
from .condition.freespace import FreeSpaceCondition
from .condition.lastactivity import LastActivityCondition
from .condition.leecher import LeecherCondition
from .condition.progress import ProgressCondition
from .condition.ratio import RatioCondition
from .condition.remotefreespace import RemoteFreeSpaceCondition
from .condition.seeder import SeederCondition
from .condition.seedingtime import SeedingTimeCondition
from .condition.downloadingtime import DownloadingTimeCondition
from .condition.size import SizeCondition
from .condition.torrentnumber import TorrentNumberCondition
from .condition.torrentsize import TorrentSizeCondition
from .condition.uploaded import UploadsCondition
from .condition.uploadratio import UploadRatioCondition
from .condition.uploadspeed import UploadSpeedCondition
from .conditionparser import ConditionParser
from .exception.unsupportedproperty import UnsupportedProperty
from .filter.category import CategoryFilter
from .filter.status import StatusFilter
from .filter.tracker import TrackerFilter
from .util.parsebool import parse_bool
from .exception.invalidconfig import InvalidConfig
from .condition.sortbase import SORT_ACTIONS, ConditionWithSort

# Removing conditions (key in the configuration file -> condition class)
CONDITIONS = {
    'create_time': CreateTimeCondition,
    'free_space': FreeSpaceCondition,
    'last_activity': LastActivityCondition,
    'max_average_downloadspeed': AverageDownloadSpeedCondition,
    'max_connected_seeder': ConnectedSeederCondition,
    'max_download': DownloadsCondition,
    'max_downloadspeed': DownloadSpeedCondition,
    'max_progress': ProgressCondition,
    'max_seeder': SeederCondition,
    'max_upload': UploadsCondition,
    'maximum_number': TorrentNumberCondition,
    'min_average_uploadspeed': AverageUploadSpeedCondition,
    'min_connected_leecher': ConnectedLeecherCondition,
    'min_leecher': LeecherCondition,
    'min_uploadspeed': UploadSpeedCondition,
    'nothing': EmptyCondition,
    'ratio': RatioCondition,
    'remote_free_space': RemoteFreeSpaceCondition,
    'remove': ConditionParser,
    'seed_size': TorrentSizeCondition,
    'seeding_time': SeedingTimeCondition,
    'downloading_time': DownloadingTimeCondition,
    'max_size': SizeCondition,
    'upload_ratio': UploadRatioCondition,
}

# Settings of the conditions that remove torrents in a sorted order: required key -> kind of value
SORT_CONDITION_SETTINGS = {
    'free_space': {'min': 'number', 'path': 'text', 'action': 'action'},
    'remote_free_space': {'min': 'number', 'path': 'text', 'action': 'action'},
    'seed_size': {'limit': 'number', 'action': 'action'},
    'maximum_number': {'limit': 'integer', 'action': 'action'},
}

# Filter keys
FILTER_LISTS = ['categories', 'excluded_categories', 'trackers', 'excluded_trackers', 'status', 'excluded_status']
FILTER_ALL = ['all_categories', 'all_trackers', 'all_status']

class Strategy(object):
    def __init__(self, name, conf):
        # Logger
        self._logger = logger.Logger.register(__name__)

        # Save name (YAML may give a number)
        self._name = str(name)

        if not isinstance(conf, dict):
            raise InvalidConfig("Strategy '%s' must contain filters and conditions, not %r." % (self._name, conf))

        # Configuration
        # Work on a copy: the filters below add default keys, and the same dict may be
        # shared by several tasks (e.g. through YAML anchors and aliases)
        self._conf = dict(conf)

        # Optional per-strategy delete_data (overrides the task's setting for the torrents of this strategy)
        self.delete_data = parse_bool(self._conf.pop('delete_data'), 'delete_data') \
            if 'delete_data' in self._conf else None

        # Check the whole strategy before anything runs: an ignored typo could make a filter disappear
        # (removing more torrents than intended) or make a condition remove arbitrary torrents
        self._validate()

        # Results
        self.remain_list = set()
        self.remove_list = set()

        # Filter ALL
        self._all_categories = parse_bool(conf['all_categories'], 'all_categories') if 'all_categories' in conf \
            else not 'categories' in conf
        self._all_trackers = parse_bool(conf['all_trackers'], 'all_trackers') if 'all_trackers' in conf \
            else not 'trackers' in conf
        self._all_status = parse_bool(conf['all_status'], 'all_status') if 'all_status' in conf \
            else not 'status' in conf

        # Print debug log
        self._logger.debug("Configuration of strategy '%s':", self._name)
        self._logger.debug('Configurated filters and conditions: %s', ', '.join(str(k) for k in self._conf))

    # Name of the strategy
    @property
    def name(self):
        return self._name

    # Whether the strategy removes torrents to free disk space
    def uses_free_space(self):
        return 'free_space' in self._conf or 'remote_free_space' in self._conf

    # Raise InvalidConfig for unknown keys and invalid values
    def _validate(self):
        where = "in strategy '%s'" % self._name
        conditions = 0
        for key, value in self._conf.items():
            if key in FILTER_ALL:
                parse_bool(value, key)
            elif key in FILTER_LISTS:
                values = value if isinstance(value, list) else [value]
                if len(values) == 0 or any(v is None or isinstance(v, (dict, list)) for v in values):
                    raise InvalidConfig("'%s' %s needs one or more names, got %r." % (key, where, value))
                for v in values:
                    # YAML reads unquoted no/off/on/yes/true/false as booleans, not as names
                    if isinstance(v, bool):
                        raise InvalidConfig("'%s' %s contains a name that YAML reads as %s (no, off, on, yes, true and "
                            "false are special words). Put the name in quotes, e.g. 'no'." % (key, where,
                            'true' if v else 'false'))
                    if isinstance(v, str) and v.strip() == '':
                        raise InvalidConfig("'%s' %s contains an empty name." % (key, where))
                if key in ('status', 'excluded_status'):
                    StatusFilter(False, [str(v) for v in values], []) # Raises on an unknown status name
            elif key in SORT_CONDITION_SETTINGS:
                conditions += 1
                self._validate_sort_condition(key, value, where)
            elif key == 'remove':
                conditions += 1
                if not isinstance(value, str) or value.strip() == '':
                    raise InvalidConfig("'remove' %s must be an expression such as 'ratio > 1', got %r." % (where, value))
                # Parse it now: syntax errors, unknown conditions and words where a number belongs
                ConditionParser(value)
            elif key == 'nothing':
                conditions += 1 # Explicitly removes nothing: no warning needed
            elif key == 'last_activity' and isinstance(value, str) and value.strip().lower() in ('never', 'none'):
                conditions += 1
            elif key in CONDITIONS:
                conditions += 1
                Strategy._check_number(key, value, where)
            else:
                raise InvalidConfig("Unknown option '%s' %s. Check the spelling; valid options are the filters (%s) "
                    "and the conditions (%s)." % (key, where, ', '.join(FILTER_ALL + FILTER_LISTS),
                    ', '.join(sorted(CONDITIONS))))
        if conditions == 0:
            self._logger.warning("Strategy '%s' has no removing condition, so it removes nothing.", self._name)

    def _validate_sort_condition(self, key, value, where):
        settings = SORT_CONDITION_SETTINGS[key]
        if not isinstance(value, dict):
            raise InvalidConfig("'%s' %s needs the settings %s." % (key, where, ', '.join(settings)))
        for setting, kind in settings.items():
            if setting not in value or value[setting] is None:
                raise InvalidConfig("'%s' %s is missing '%s'." % (key, where, setting))
            name = '%s.%s' % (key, setting)
            if kind == 'number':
                Strategy._check_number(name, value[setting], where)
            elif kind == 'integer':
                Strategy._check_number(name, value[setting], where)
                if int(value[setting]) != value[setting]:
                    raise InvalidConfig("'%s' %s must be a whole number, got %r." % (name, where, value[setting]))
            elif kind == 'action':
                if str(value[setting]).strip().lower() not in SORT_ACTIONS:
                    raise InvalidConfig("Unknown action %r for '%s' %s. Valid actions: %s." % (
                        value[setting], key, where, ', '.join(SORT_ACTIONS)))
            elif kind == 'text' and (not isinstance(value[setting], str) or value[setting].strip() == ''):
                raise InvalidConfig("'%s' %s must be a path, got %r." % (name, where, value[setting]))
        for setting in value:
            if setting not in settings:
                raise InvalidConfig("Unknown setting '%s' for '%s' %s. Valid settings: %s." % (
                    setting, key, where, ', '.join(settings)))

    # Numbers must be real numbers >= 0 (a quoted "50" or a bool is a mistake)
    @staticmethod
    def _check_number(key, value, where):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise InvalidConfig("'%s' %s must be a number of 0 or more, got %r." % (key, where, value))

    # Apply Filters
    def _apply_filters(self):
        filter_conf = [
            {'all':self._all_categories, 'ac':'categories', 're':'excluded_categories'}, # Category filter
            {'all':self._all_status, 'ac':'status', 're':'excluded_status'}, # Status filter
            {'all':self._all_trackers, 'ac':'trackers', 're':'excluded_trackers'}, # Tracker filter
        ]
        filter_obj = [CategoryFilter, StatusFilter, TrackerFilter]

        for i in range(0, len(filter_conf)):
            # Initialize all of the filter arguments
            # User can use a single line to represent one item instead of using list
            accept_field = filter_conf[i]['ac']
            reject_field = filter_conf[i]['re']
            if accept_field not in self._conf:
                self._conf[accept_field] = []
            if reject_field not in self._conf:
                self._conf[reject_field] = []

            if not isinstance(self._conf[accept_field], list):
                self._conf[accept_field] = [self._conf[accept_field]] # Make it a list
            if not isinstance(self._conf[reject_field], list):
                self._conf[reject_field] = [self._conf[reject_field]]
            # YAML may give numbers (e.g. a category named 2024); names are text
            self._conf[accept_field] = [str(v) for v in self._conf[accept_field]]
            self._conf[reject_field] = [str(v) for v in self._conf[reject_field]]

            # Print debug log
            self._logger.debug('Applying filter %s...' % filter_obj[i].__name__)
            self._logger.debug('Filter configrations: ALL: %s; ACCEPTANCES: [%s]; REJECTIONS: [%s].' % (
                filter_conf[i]['all'],
                ', '.join(self._conf[accept_field]),
                ', '.join(self._conf[reject_field])
            ))
            self._logger.debug('INPUT: %d torrent(s) before applying the filter.' % len(self.remain_list))
            for torrent in self.remain_list:
                self._logger.debug(torrent.describe(load_trackers = False))

            # Apply each filter
            self.remain_list = filter_obj[i](
                filter_conf[i]['all'],
                self._conf[accept_field],
                self._conf[reject_field]
            ).apply(self.remain_list)

            # Print debug log again
            self._logger.debug('OUTPUT: %d torrent(s) after applying the filter.' % len(self.remain_list))
            for torrent in self.remain_list:
                self._logger.debug(torrent.describe(load_trackers = False))

    # Apply Conditions
    def _apply_conditions(self, client_status, going_away, freeing, deletes_data):
        conditions = CONDITIONS
        # Simple conditions first, then the space and count limits (each kind in the order written).
        # The limits then know everything the simple conditions already remove, so the result doesn't
        # depend on where they are written in the strategy.
        ordered = [c for c in self._conf if c in conditions and c not in SORT_CONDITION_SETTINGS] + \
            [c for c in self._conf if c in SORT_CONDITION_SETTINGS]
        for conf in ordered:
            if conf in conditions:
                # Print debug log
                self._logger.debug('Applying condition %s...' % conditions[conf].__name__)
                self._logger.debug('INPUT: %d torrent(s) to be reserved before applying the condition.' % len(self.remain_list))
                for torrent in self.remain_list:
                    self._logger.debug(torrent.describe(load_trackers = False))

                # Applying condition processor
                try:
                    cond = conditions[conf](self._conf[conf])
                    if isinstance(cond, ConditionWithSort):
                        # Torrents removed by earlier strategies or earlier conditions of this strategy
                        cond.going_away = set(going_away) | self.remove_list
                        cond.freeing = set(freeing) | (self.remove_list if deletes_data else set())
                    cond.apply(client_status, self.remain_list)
                except AttributeError as e:
                    raise UnsupportedProperty(
                        "%s. Your client may not support this property, so the condition %s does not work." % \
                        (str(e), conf)
                    )
                
                # Output
                self.remain_list = cond.remain
                self.remove_list.update(cond.remove)

                # Print updated list to debug log
                self._logger.debug('OUTPUT: %d torrent(s) to be reserved after applying the condition.' % len(self.remain_list))
                for torrent in self.remain_list:
                    self._logger.debug(torrent.describe(load_trackers = False))
                self._logger.debug('OUTPUT: %d torrent(s) to be removed after applying the condition.' % len(self.remove_list))
                for torrent in self.remove_list:
                    self._logger.debug(torrent.describe(load_trackers = False))

    # Execute this strategy
    # going_away / freeing: torrents already being removed by earlier strategies (all / with data);
    # deletes_data: whether this strategy's removals delete data
    def execute(self, client_status, torrents, going_away = (), freeing = (), deletes_data = True):
        self._logger.info('Running strategy %s...' % self._name)
        self.remain_list = torrents
        # Apply Filters
        self._apply_filters()
        # Apply Conditions
        self._apply_conditions(client_status, going_away, freeing, deletes_data)
        # Print remove list
        self._logger.info("Total: %d torrent(s). %d torrent(s) can be removed." %
            (len(self.remain_list)+len(self.remove_list), len(self.remove_list)))
        if len(self.remove_list) > 0:
            self._logger.info('To be deleted:')
            for torrent in self.remove_list:
                self._logger.info(torrent)