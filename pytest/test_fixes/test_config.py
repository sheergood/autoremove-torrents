#-*- coding:utf-8 -*-
# Configuration checks: a mistake must stop the task before anything is removed
import io
import pytest
import yaml
from autoremovetorrents import main
from autoremovetorrents.exception.invalidconfig import InvalidConfig
from autoremovetorrents.exception.nosuchcondition import NoSuchCondition
from autoremovetorrents.strategy import Strategy
from autoremovetorrents.task import Task
from fixes_helpers import make_torrent, status_with_free_space, GiB

FS = {'min': 10, 'path': '/x', 'action': 'remove-old-seeds'}

@pytest.mark.parametrize('conf', [
    {'categorie': 'tv', 'ratio': 1},                                  # misspelled filter
    {'seeding_tme': 10},                                               # misspelled condition
    {'ratio': '1'},                                                    # quoted number
    {'ratio': -1},
    {'ratio': float('nan')},
    {'ratio': float('inf')},
    {'ratio': True},
    {'categories': None, 'ratio': 1},
    {'categories': [], 'ratio': 1},
    {'categories': [False], 'ratio': 1},                               # YAML 'no'
    {'categories': ['tv', ' '], 'ratio': 1},
    {'excluded_status': 'Downlaoding', 'ratio': 1},
    {'all_status': 'maybe', 'ratio': 1},
    {'maximum_number': {'limit': 2, 'action': 'remove-old-seed'}},     # misspelled action
    {'maximum_number': {'limit': 2}},
    {'maximum_number': {'limit': 2.5, 'action': 'remove-old-seeds'}},
    {'maximum_number': {'limit': float('inf'), 'action': 'remove-old-seeds'}},
    {'maximum_number': {'limit': 2, 'action': 'remove-old-seeds', 'extra': 1}},
    {'free_space': {'min': '8', 'path': '/x', 'action': 'remove-old-seeds'}},
    {'free_space': {'min': 8, 'path': '', 'action': 'remove-old-seeds'}},
    {'remote_free_space': {'min': 8, 'path': '  ', 'action': 'remove-old-seeds'}},
    {'remove': ''},
    {'remove': 5},
    {'delete_data': 'sure', 'ratio': 1},
])
def test_invalid_strategy_is_rejected(conf):
    with pytest.raises((InvalidConfig, ValueError)):
        Strategy('s', conf)

def test_strategy_must_be_a_mapping():
    for conf in (None, True, ['ratio']):
        with pytest.raises(InvalidConfig):
            Strategy('s', conf)

@pytest.mark.parametrize('expression', ['size > big', 'ratio > foo', 'upload > none',
    'last_activity < never', 'last_activity > none', 'ratio >', '(ratio > 1', 'ratio > -1'])
def test_invalid_remove_expression_is_rejected_when_read(expression):
    with pytest.raises(Exception) as error:
        Strategy('s', {'remove': expression})
    assert not isinstance(error.value, (TypeError, MemoryError))

def test_unknown_parameter_in_expression():
    with pytest.raises(NoSuchCondition):
        Strategy('s', {'remove': 'nosuch > 1'})

@pytest.mark.parametrize('conf', [
    {'remove': 'ratio > 1 and (seeding_time > 5 or size > 1)'},
    {'remove': 'last_activity = never'},
    {'remove': 'LAST_ACTIVITY = None'},
    {'remove': 'ratio > 1 or\n  seeding_time > 5\n'},                 # multi-line YAML value
    {'last_activity': 'never '},
    {'last_activity': ' None'},
    {'nothing': True},
    {'status': ['Seeding', 'StalledUp', 'stalleddown', 'PAUSED'], 'ratio': 1},
    {'all_status': 'false', 'status': 'Downloading', 'ratio': 1},
    {'categories': 2024, 'ratio': 1},
    {'delete_data': 'no', 'ratio': 1},
])
def test_valid_strategy_is_accepted(conf):
    strategy = Strategy('s', conf)
    strategy.execute(status_with_free_space(0), {make_torrent('a'), make_torrent('b', last_activity = None)})

def test_quoted_false_does_not_count_as_true():
    strategy = Strategy('s', {'all_status': 'false', 'status': 'Downloading', 'ratio': 0})
    strategy.execute(status_with_free_space(0), {make_torrent('seeding')})
    assert strategy.remove_list == set()

def test_padded_never_removes_only_never_active_torrents():
    strategy = Strategy('s', {'last_activity': 'never '})
    strategy.execute(status_with_free_space(0), {make_torrent('active'), make_torrent('idle', last_activity = None)})
    assert [t.name for t in strategy.remove_list] == ['idle']

def test_shared_strategy_dict_is_not_changed():
    conf = {'ratio': 0}
    for _ in range(2): # e.g. the same YAML anchor used by two tasks
        strategy = Strategy('s', conf)
        strategy.execute(status_with_free_space(0), {make_torrent('a')})
        assert len(strategy.remove_list) == 1
    assert conf == {'ratio': 0}

# The space and count limits run after the simple conditions, wherever they are written
def test_condition_order_does_not_change_the_result():
    def torrents():
        return {make_torrent('old_seed', seeding_time = 99999, create_time = 5),
            make_torrent('young_a', create_time = 1), make_torrent('young_b', create_time = 2)}
    results = []
    for conf in ({'seeding_time': 10800, 'remote_free_space': FS}, {'remote_free_space': FS, 'seeding_time': 10800}):
        strategy = Strategy('s', conf)
        strategy.execute(status_with_free_space(5 * GiB), torrents())
        results.append(sorted(t.name for t in strategy.remove_list))
    assert results == [['old_seed'], ['old_seed']]

# ---- task level
BASE = {'client': 'qbittorrent', 'host': 'http://x'}

@pytest.mark.parametrize('extra', [
    {'strategy': {'s': {'ratio': 1}}},          # misspelled key
    {'delete-data': True},
    {'delete_data': 'sure'},
    {'delete_data': None},
    {'strategies': [{'s': {'ratio': 1}}]},
    {'strategies': {'s': None}},
    {'strategies': {'s': {'ratio': 1}, 'delete_data': True}},
])
def test_invalid_task_is_rejected(extra):
    conf = dict(BASE); conf.update(extra)
    with pytest.raises((InvalidConfig, ValueError)):
        Task('t', conf)

def test_task_needs_client_and_host():
    with pytest.raises(InvalidConfig):
        Task('t', {'client': 'qbittorrent'})

def test_numeric_names_are_text():
    task = Task(1, dict(BASE, strategies = {2: {'ratio': 1}}))
    assert task._name == '1' and task._strategies[0].name == '2'

def test_environment_variables(monkeypatch):
    monkeypatch.setenv('ART_HOST', '10.0.0.5')
    monkeypatch.setenv('ART_PASS', 'p@ss word')
    monkeypatch.setenv('ART_DIR', '/data')
    task = Task('t', {'client': 'qbittorrent', 'host': 'http://$(ART_HOST):8080/', 'password': '$(ART_PASS)',
        'strategies': {'s': {'free_space': {'min': 1, 'path': '$(ART_DIR)/torrents', 'action': 'remove-old-seeds'}}}})
    assert task._host == 'http://10.0.0.5:8080'
    assert task._password == 'p@ss word'
    assert task._strategies[0]._conf['free_space']['path'] == '/data/torrents'

def test_unset_environment_variable_stops_the_task(monkeypatch):
    monkeypatch.delenv('ART_MISSING', raising = False)
    with pytest.raises(InvalidConfig) as error:
        Task('t', dict(BASE, password = '$(ART_MISSING)'))
    assert 'ART_MISSING' in str(error.value)

def test_task_config_is_not_changed(monkeypatch):
    monkeypatch.setenv('ART_PASS', 'secret')
    conf = dict(BASE, password = '$(ART_PASS)', strategies = {'s': {'ratio': 1}})
    Task('t', conf)
    assert conf['password'] == '$(ART_PASS)' and conf['strategies'] == {'s': {'ratio': 1}}

# ---- configuration file and command line
def test_duplicate_yaml_keys_are_rejected():
    text = 't:\n  client: qbittorrent\n  host: http://x\n  strategies:\n    s:\n' \
        '      excluded_categories: keep\n      ratio: 1\n      excluded_categories: archive\n'
    with pytest.raises(yaml.YAMLError) as error:
        yaml.load(io.StringIO(text), Loader = main._UniqueKeyLoader)
    assert 'excluded_categories' in str(error.value)
    assert yaml.load(io.StringIO(text.replace('      excluded_categories: archive\n', '')), Loader = main._UniqueKeyLoader)

@pytest.mark.parametrize('argv', [['other.yml', '--view'], ['-c', 'x.yml', 'extra', '-v'], [u'\u2014view'], ['--bogus']])
def test_stray_arguments_run_nothing(argv, monkeypatch):
    def must_not_run(*args, **kwargs):
        raise AssertionError('a task was created')
    monkeypatch.setattr(main, 'Task', must_not_run)
    assert main.pre_processor(argv) == 2

def test_help(capsys):
    assert main.pre_processor(['--help']) == 0
    assert '--view' in capsys.readouterr().out

def test_view_option_anywhere_disables_removal(tmp_path, monkeypatch):
    conf = tmp_path / 'c.yml'
    conf.write_text('t:\n  client: qbittorrent\n  host: http://x\n')
    seen = []
    class FakeTask(object):
        def __init__(self, name, conf, remove):
            seen.append(remove)
        def execute(self):
            return True
    monkeypatch.setattr(main, 'Task', FakeTask)
    assert main.pre_processor(['-c', str(conf), '-l', str(tmp_path), '--view']) == 0
    assert main.pre_processor(['--view', '-c', str(conf), '-l', str(tmp_path)]) == 0
    assert main.pre_processor(['-c', str(conf), '-l', str(tmp_path)]) == 0
    assert seen == [False, False, True]

def test_exit_code_when_a_task_reports_failure(tmp_path, monkeypatch):
    conf = tmp_path / 'c.yml'
    conf.write_text('t:\n  client: qbittorrent\n  host: http://x\n')
    class FailingTask(object):
        def __init__(self, name, conf, remove):
            pass
        def execute(self):
            return False
    monkeypatch.setattr(main, 'Task', FailingTask)
    assert main.pre_processor(['-c', str(conf), '-l', str(tmp_path)]) == 1

def test_empty_config_and_unknown_task(tmp_path):
    empty = tmp_path / 'empty.yml'
    empty.write_text('')
    assert main.pre_processor(['-c', str(empty), '-l', str(tmp_path)]) == 1
    conf = tmp_path / 'c.yml'
    conf.write_text('t:\n  client: qbittorrent\n  host: http://x\n')
    assert main.pre_processor(['-c', str(conf), '-l', str(tmp_path), '-t', 'nosuch']) == 1
