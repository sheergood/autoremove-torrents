#!/usr/bin/python3
# -*- coding:utf-8 -*-
import os
import sys
import getopt
import yaml
from . import logger
from .task import Task
from autoremovetorrents.version import __version__
from autoremovetorrents.compatibility.open_ import open_

USAGE = """Usage: autoremove-torrents [options]

Options:
  -v, --view          Preview only: show what would be removed, remove nothing
  -c, --conf=PATH     Configuration file (default: config.yml in the current directory)
  -t, --task=NAME     Run only this task
  -l, --log=DIR       Folder for log files (default: current directory)
  -d, --debug         Write detailed debug logs
  -h, --help          Show this help and exit

Exit codes: 0 = success, 1 = a task failed, 2 = invalid command line."""

# YAML loader that rejects duplicate keys: PyYAML silently keeps only the last one,
# which can drop a filter (e.g. two excluded_categories lines) without any message.
class _UniqueKeyLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        keys = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            try:
                duplicate = key in keys
            except TypeError: # Unhashable key; let PyYAML report it
                break
            if duplicate:
                raise yaml.constructor.ConstructorError(None, None,
                    "duplicate key '%s' (each key may appear only once at the same level)" % key,
                    key_node.start_mark)
            keys.add(key)
        return yaml.SafeLoader.construct_mapping(self, node, deep)

# One readable line (or a few, for YAML errors) describing an exception
def _describe(exc):
    return '%s: %s' % (exc.__class__.__name__, str(exc).strip() or 'no details')

def pre_processor(argv):
    # View Mode
    view_mode = False
    # The path of the configuration file
    conf_path = 'config.yml'
    # Task
    task = None

    # Set default logging path to current working directory
    log_path = ''

    # Decide whether to output debug log
    debug_mode = False

    # Get arguments
    # gnu_getopt accepts options after other arguments; anything that isn't an option is an error,
    # so a mistyped '--view' can never turn into a real removal
    try:
        opts, args = getopt.gnu_getopt(argv, 'vc:t:l:dh', ['view', 'conf=', 'task=', 'log=', 'debug', 'help'])
    except getopt.GetoptError as exc:
        print('Invalid arguments: %s\n\n%s' % (exc, USAGE))
        return 2
    if len(args) > 0:
        print('Invalid arguments: unexpected %s (nothing was run)\n\n%s' % (' '.join(args), USAGE))
        return 2
    for opt,arg in opts:
        if opt in ('-h', '--help'):
            print('Auto Remove Torrents %s\n\n%s' % (__version__, USAGE))
            return 0
    for opt,arg in opts:
        if opt in ('-v', '--view'): # View mode (without deleting)
            view_mode = True
        elif opt in ('-c', '--conf'):
            conf_path = arg
        elif opt in ('-t', '--task'):
            task = arg
        elif opt in ('-l', '--log'):
            log_path = arg
        elif opt in ('-d', '--debug'):
            debug_mode = True

    # Create the log directory if needed
    if log_path and not os.path.isdir(log_path):
        try:
            os.makedirs(log_path)
        except OSError as exc:
            print('Cannot create the log directory %s: %s' % (log_path, exc))
            return 1

    # Init logger
    logger.Logger.init(log_path, file_debug_log = debug_mode, output_debug_log = debug_mode)
    lg = logger.Logger.register(__name__)

    # Exit code: 0 = all tasks succeeded, 1 = something failed
    exit_code = 0

    # Run autoremove
    try:
        # Show version
        lg.info('Auto Remove Torrents %s' % __version__)
        # Load configurations
        lg.info('Loading configurations...')
        with open_(conf_path, 'r', encoding='utf-8') as stream:
            result = yaml.load(stream, Loader=_UniqueKeyLoader)
        if not isinstance(result, dict) or len(result) == 0:
            raise ValueError('The configuration file %s is empty or invalid: it must contain at least one task.' % conf_path)
        lg.info('Found %d task(s) in the file.' % len(result))

        # Task names may be numbers in YAML; always use them as text
        tasks = [(str(name), conf) for name, conf in result.items()]
        if task is not None: # Task name specified
            tasks = [(name, conf) for name, conf in tasks if name == task]
            if len(tasks) == 0:
                raise KeyError("The task '%s' doesn't exist in %s. Available tasks: %s." % (
                    task, conf_path, ', '.join(str(t) for t in result)))

        # Run tasks
        for task_name, task_conf in tasks:
            try:
                # execute() returns False when some torrents or their data couldn't be removed
                if Task(task_name, task_conf, not view_mode).execute() is False:
                    exit_code = 1
            except Exception as exc:
                exit_code = 1
                lg.error(_describe(exc))
                lg.error('Task %s fails. ' % task_name)
                lg.debug('Exception Logged', exc_info=True)
    except Exception as exc:
        exit_code = 1
        lg.error(_describe(exc))
        lg.debug('Exception Logged', exc_info=True)
        lg.critical('An error occured. If you think this is a bug or need help, you can submit an issue.')

    return exit_code

def main():
    sys.exit(pre_processor(sys.argv[1:]))

if __name__ == '__main__':
    main()