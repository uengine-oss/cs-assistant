"""Synthetic schemas only. CS_TEST_LOCAL_DOCKER=1 enables the locally cached images."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from unittest.mock import Mock

import pytest

from cscore import maintenance_sim as sim


PROFILE = {'os': 'debian:13', 'db': 'sqlite:3.46.1', 'version': '1.0.0',
           'customizations': ['fixture-note'], 'schema': {'orders': {'id': 'INTEGER'}}}
CREATE = {'op': 'create_table', 'table': 'invoices', 'columns': {'id': 'INTEGER', 'note': 'TEXT'}}
ADD = {'op': 'add_column', 'table': 'orders', 'column': 'status', 'type': 'INTEGER'}
INDEX = {'op': 'add_index', 'table': 'orders', 'column': 'status', 'index': 'orders_status_idx'}
PLAN = {'operations': [CREATE, ADD, INDEX]}


@pytest.mark.parametrize('op', [
    {'op': 'sql', 'sql': 'SELECT 1'}, {'op': 'python', 'code': 'print(1)'}, {'op': 'drop_table'},
    {**CREATE, 'table': 'test;bad'}, {**CREATE, 'columns': {'id': 'INTEGER NOT NULL'}},
    {**CREATE, 'columns': {'not.valid': 'INTEGER'}}, {**CREATE, 'columns': {}},
    {**ADD, 'type': 'INTEGER DEFAULT 1'}, {**ADD, 'column': 'id'}, {**ADD, 'column': 'pg_type'},
    {**ADD, 'table': 'other'}, {**ADD, 'sql': 'NOT EXECUTED'}, {**INDEX, 'index': 'idx"'},
    INDEX, None, [], {'op': ['create_table']},
])
def test_block_bad_inputs_before_start(monkeypatch, tmp_path, op):
    call = Mock(side_effect=AssertionError)
    monkeypatch.setattr(sim.subprocess, 'run', call)
    result = sim.simulate('ST-fixture', PROFILE, {'operations': [op]}, tmp_path)
    assert not result['ok'] and result['summary'].startswith('blocked') and not result['script']
    assert not list(tmp_path.iterdir())
    call.assert_not_called()


@pytest.mark.parametrize('delta', [
    {'schema': {}}, {'schema': {'orders': {'id': 'NUMBER'}}}, {'schema': {'bad/name': {}}},
    {'version': None}, {'db': 'oracle:19'}, {'db': 'mysql'}, {'os': 'debian:13;pwd'},
])
def test_block_unknown_profiles(tmp_path, delta):
    result = sim.simulate('ST-fixture', {**PROFILE, **delta}, PLAN, tmp_path)
    assert not result['ok'] and not result['image']


def test_only_declared_schema():
    profile = {**PROFILE, 'customizations': [], 'schema': {}}
    sim.validate('ST-fixture', profile, {'operations': [CREATE]})
    with pytest.raises(sim.Blocked):
        sim.validate('ST-fixture', profile, PLAN)
    with pytest.raises(sim.Blocked):
        sim.validate('ST-fixture', PROFILE, {**PLAN, 'script': 'no'})
    with pytest.raises(sim.Blocked):
        sim.validate('ST-fixture', PROFILE, {'operations': []})
    with pytest.raises(sim.Blocked):
        sim.validate('ST-fixture', PROFILE, {'operations': [CREATE] * 9})


def test_rehearsal_checks_versions_and_cleans_on_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(sim, 'image_for', lambda *args: 'localtest')
    seen = []
    def run(argv, **kw):
        seen.append(argv)
        assert '--host' in argv and 'unix:///var/run/docker.sock' in argv
        assert not any(a in argv for a in ('-v', '--volume', '--mount', '--privileged'))
        assert not kw.get('shell')
        if 'run' in argv:
            assert all(a in argv for a in ('--network=none', '--cap-drop=ALL', '--read-only', '--pull=never',
                                           '--security-opt=no-new-privileges', '--pids-limit=96'))
        out = 'ID=debian\nVERSION_ID="13"\n' if 'cat' in argv else '[["3.40.0"]]'
        return subprocess.CompletedProcess(argv, 0, stdout=out)
    monkeypatch.setattr(sim.subprocess, 'run', run)
    for os_name, why in [('ubuntu:22.04', 'OS'), ('debian:12', 'OS'), ('debian:13', 'DB')]:
        result = sim.simulate('ST-fixture', dict(PROFILE, os=os_name), PLAN, tmp_path)
        assert not result['ok'] and why in result['summary'] and not result['script']
        assert seen[-1][-3:-1] == ['rm', '-fv']
    assert list(tmp_path.iterdir()) == []


def test_scoped_cache_only_uses_hash_and_fixed_local_base():
    labels = {}
    def docker(*argv):
        assert 'ST-fixture' not in str(argv) and 'fixture-note' not in str(argv)
        if argv[0] == 'create':
            assert '--pull=never' in argv and '--network=none' in argv
            return 'scratch'
        if argv[0] == 'commit':
            labels[argv[-1]] = argv[2].split('=')[1]
        if argv[0] == 'image':
            return 'sha256:' + 'a'*64 if argv[-1] == 'python:3.13-slim' else labels.get(argv[-1], '')
        return ''
    cache = Mock(side_effect=docker)
    image = sim.image_for(cache, 'sqlite', 'ST-fixture', PROFILE)
    cache.reset_mock()
    assert sim.image_for(cache, 'sqlite', 'ST-fixture', PROFILE) == image
    assert all(c.args[0] == 'image' for c in cache.call_args_list)
    assert image != sim.image_for(cache, 'sqlite', 'ST-other', PROFILE)
    for change in [{'customizations': []}, {'version': '1.0.1'}, {'schema': {}}]:
        assert image != sim.image_for(cache, 'sqlite', 'ST-fixture', dict(PROFILE, **change))


def test_generated_cli_local_dry_run_then_apply(tmp_path):
    _, params, _ = sim.validate('ST-fixture', PROFILE, PLAN)
    params = (*params[:2], 'sqlite:' + sqlite3.sqlite_version, *params[3:])
    path = Path(sim.package(params, tmp_path))
    source = path.read_text()
    assert 'fixture-note' not in source and 'docker' not in source and 'cscore' not in source
    assert path.stat().st_mode & 0o077 == 0
    # Linux metadata is supplied by the test harness; the package itself is used unchanged.
    harness = """import pathlib,runpy,sys
from unittest.mock import patch
sys.argv = sys.argv[1:]
with patch.object(pathlib.Path,'read_text',return_value='ID=debian\\nVERSION_ID=13'):
    runpy.run_path(sys.argv[0],run_name='__main__')
"""
    target = tmp_path / 'test.db'
    with sqlite3.connect(target) as db:
        db.execute('CREATE TABLE orders (id INTEGER)')
        db.execute('INSERT INTO orders VALUES (42)')
    def call(*extra):
        return subprocess.run([sys.executable, '-I', '-c', harness, str(path), '--site', 'ST-fixture',
                               '--version', PROFILE['version'], '--database', str(target), *extra],
                              text=True, capture_output=True)
    assert call('--site', 'ST-other', '--apply').returncode != 0
    assert call('--version', '2.0.0', '--apply').returncode != 0
    assert json.loads(call().stdout)['remaining'] == 3
    assert db.execute('SELECT * FROM orders').fetchall() == [(42,)]
    assert json.loads(call('--apply').stdout)['applied'] == 3
    assert json.loads(call('--apply').stdout)['applied'] == 0
    assert db.execute('SELECT * FROM orders').fetchall() == [(42, None)]
    db.close()


def test_conflicting_index_and_wrong_schema_are_not_success():
    engine, _, compiled = sim.validate('ST-fixture', PROFILE, PLAN)
    with sqlite3.connect(':memory:') as db:
        query = lambda sql: db.execute(sql).fetchall()
        query('CREATE TABLE orders (id INTEGER)')
        query('CREATE INDEX orders_status_idx ON orders(id)')
        with pytest.raises(sim.Blocked):
            sim.migrate(engine, query, compiled, True)
        assert query("SELECT name FROM sqlite_schema WHERE name='invoices'") == []


@pytest.mark.skipif(os.getenv('CS_TEST_LOCAL_DOCKER') != '1', reason='local Docker opt-in')
@pytest.mark.parametrize('distro,db', [('debian:13','sqlite:3.46.1'), ('alpine:3.25.0','postgresql:16.16'),
                                       ('ol:9.7','mysql:8.0.46')])
def test_actual_isolated_docker(tmp_path, distro, db):
    result = sim.simulate('ST-fixture', dict(PROFILE, os=distro, db=db), PLAN, tmp_path)
    assert result['ok'], result
    assert (result['before'], result['after'], result['rerun']) == (0, 3, 0)
    assert Path(result['script']).is_file()
