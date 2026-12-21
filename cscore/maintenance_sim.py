"""사이트 프로필에 맞춘 빈 DB에서 제한된 변경만 두 번 검증한다. 운영 DB에는 연결하지 않는다."""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import stat
import subprocess
from pathlib import Path


class Blocked(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Blocked(message)


def identifier(value):
    require(isinstance(value, str) and re.fullmatch('[a-z][a-z0-9_]{0,47}', value)
            and not value.startswith(('sqlite_', 'pg_')), '지원하지 않는 식별자')
    return value


def column_type(value):
    require(value in ('INTEGER', 'TEXT'), '열 형식은 INTEGER 또는 TEXT만 지원')
    return value


def columns(value):
    require(type(value) is dict and 1 <= len(value) <= 64, '테이블마다 열 1~64개 필요')
    return {identifier(k): column_type(v) for k, v in value.items()}


def declarations(plan):
    require(type(plan) is dict and set(plan) == {'operations'}, 'operations 목록만 허용')
    ops = plan['operations']
    require(type(ops) is list and 1 <= len(ops) <= 8, '작업 1~8개 필요')
    formats = {'create_table': {'op', 'table', 'columns'}, 'add_column': {'op', 'table', 'column', 'type'},
               'add_index': {'op', 'table', 'column', 'index'}}
    for item in ops:
        require(type(item) is dict and type(item.get('op')) is str and set(item) == formats.get(item['op']),
                '허용한 작업과 필드만 사용 가능')
        identifier(item['table'])
        if 'columns' in item:
            columns(item['columns'])
        if 'type' in item:
            column_type(item['type'])
        for field in ('column', 'index'):
            if field in item:
                identifier(item[field])
    return ops


def match_version(requested, actual):
    return actual == requested or actual.startswith(requested + '.')


def check_os(wanted, text):
    props = dict(x.split('=', 1) for x in text.splitlines() if '=' in x)
    distro, version = wanted.split(':')
    require(props.get('ID', '').strip('"') == distro and
            match_version(version, props.get('VERSION_ID', '').strip('"')), 'OS 종류 또는 판 불일치')


def cli(engine, database, socket):
    # No client configuration files, TCP fallback or connection URI. A database name is an identifier.
    identifier(database)
    require(database not in ('information_schema', 'mysql', 'sys', 'performance_schema', 'template0', 'template1'),
            '시스템 데이터베이스는 지원하지 않음')
    if engine == 'postgresql':
        return ['psql', '-X', '-w', '-qAt', '-v', 'ON_ERROR_STOP=1', '-F', '\t', '-h', socket, '-d', database]
    return ['mysql', '--no-defaults', '--protocol=SOCKET', '--socket=' + socket, '--batch',
            '--skip-column-names', '--local-infile=0', '--skip-reconnect', database]


def version_of(engine, query):
    statement = {'sqlite': 'SELECT sqlite_version()', 'mysql': 'SELECT VERSION()',
                 'postgresql': 'SHOW server_version'}[engine]
    answer = query(statement)[0][0]
    require('mariadb' not in answer.lower(), 'DB 종류 불일치')
    return answer.split()[0].split('-')[0]


def create_sql(engine, table, fields):
    q = '`' if engine == 'mysql' else '"'
    defs = ', '.join(f'{q}{name}{q} {kind}' for name, kind in fields.items())
    return f'CREATE TABLE {q}{table}{q} ({defs})'


def snapshot(engine, query, tables, indexes):
    # Read only the metadata of declared objects. Reject composite/partial or unique indexes as mismatches.
    names = ','.join("'" + identifier(t) + "'" for t in sorted(tables))
    if engine == 'sqlite':
        fields = ("SELECT m.name,c.name,upper(c.type) FROM sqlite_schema m JOIN pragma_table_xinfo(m.name) c "
                  f"WHERE m.type='table' AND m.name IN ({names})")
        keys = ("SELECT m.name,i.name,CASE WHEN i.[unique]=0 AND i.partial=0 THEN c.name ELSE '*' END "
                "FROM sqlite_schema m JOIN pragma_index_list(m.name) i JOIN pragma_index_info(i.name) c "
                f"WHERE m.type='table' AND m.name IN ({names})")
    else:
        schema = 'DATABASE()' if engine == 'mysql' else "'public'"
        fields = (f"SELECT table_name,column_name,upper(data_type) FROM information_schema.columns "
                  f"WHERE table_schema={schema} AND table_name IN ({names})")
        if engine == 'mysql':
            keys = ("SELECT table_name,index_name,IF(non_unique=1 AND sub_part IS NULL,column_name,'*') "
                    f"FROM information_schema.statistics WHERE table_schema=DATABASE() AND table_name IN ({names})")
        else:
            keys = ("SELECT t.relname,i.relname,CASE WHEN x.indisvalid AND NOT x.indisunique AND x.indpred IS NULL "
                    "AND x.indnatts=1 THEN a.attname ELSE '*' END FROM pg_index x JOIN pg_class t ON t.oid=x.indrelid "
                    "JOIN pg_class i ON i.oid=x.indexrelid JOIN pg_namespace n ON n.oid=t.relnamespace "
                    "LEFT JOIN pg_attribute a ON a.attrelid=t.oid AND a.attnum=x.indkey[0] "
                    f"WHERE n.nspname='public' AND t.relname IN ({names})")
    state = {}
    for table, field, kind in query(fields):
        state[table, 'column', field] = 'INTEGER' if engine == 'mysql' and kind == 'INT' else kind
    if indexes:
        for table, key, field in query(keys):
            if key in indexes:
                spec = (table, 'index', key)
                state[spec] = '*' if spec in state else field
    return state


def prepare(engine, schema, ops):
    # Compile fixed statement templates and all acceptable restart points before executing any DDL.
    state = {(t, 'column', c): k for t, fields in schema.items() for c, k in fields.items()}
    states, statements = [state.copy()], []
    tables, indexes = set(schema), set()
    q = '`' if engine == 'mysql' else '"'
    for item in ops:
        table = item['table']
        if item['op'] == 'create_table':
            require(table not in tables, '이미 선언된 테이블')
            tables.add(table)
            sql = create_sql(engine, table, item['columns'])
            state.update({(table, 'column', c): k for c, k in item['columns'].items()})
        else:
            require(table in tables, '대상 테이블의 확인된 스키마가 필요함')
            name = item['column']
            spec = (table, 'column', name)
            if item['op'] == 'add_column':
                require(spec not in state, '이미 선언된 열')
                state[spec] = item['type']
                sql = f'ALTER TABLE {q}{table}{q} ADD COLUMN {q}{name}{q} ' + item['type']
            else:
                key = item['index']
                require(key not in indexes and spec in state, '열이 없거나 인덱스 이름 중복')
                require(engine != 'mysql' or state[spec] == 'INTEGER', 'MySQL TEXT 인덱스 미지원')
                indexes.add(key)
                state[table, 'index', key] = name
                sql = f'CREATE INDEX {q}{key}{q} ON {q}{table}{q} ({q}{name}{q})'
        states.append(state.copy())
        statements.append(sql)
    require(not indexes.intersection(tables), '테이블과 인덱스 이름 중복')
    return tables, indexes, states, statements


def migrate(engine, query, compiled, apply=False):
    tables, indexes, states, statements = compiled
    current = snapshot(engine, query, tables, indexes)
    require(current in states, '사전 스키마 또는 인덱스가 검증한 상태와 다름')
    before = states.index(current)
    if apply:
        for number in range(before, len(statements)):
            query(statements[number])
            require(snapshot(engine, query, tables, indexes) == states[number + 1], '변경 후 검증 실패')
    return {'before': before, 'after': len(statements) if apply else before,
            'remaining': 0 if apply else len(statements) - before, 'applied': len(statements) - before if apply else 0}


def local_run(site, os_name, db_name, product, schema, plan):
    parser = argparse.ArgumentParser(
        description=f'{site} · {product} · {os_name} · {db_name} 로컬 DB 점검',
        epilog='기본은 변경 없는 사전 점검입니다. 백업하고 다른 변경을 중지한 뒤 --apply로 적용하세요. '
               '서버형 DB에서는 단계별로 반영될 수 있습니다. 실패하면 다시 점검하세요.')
    parser.add_argument('--site', required=True)
    parser.add_argument('--version', required=True, help='설치 제품 판')
    parser.add_argument('--database', required=True, help='기존 SQLite 파일 또는 DB 이름')
    parser.add_argument('--socket', help='PostgreSQL 소켓 디렉터리 또는 MySQL 소켓 경로')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    require(args.site == site and args.version == product, '사이트 또는 설치 제품 판 불일치')
    check_os(os_name, Path('/etc/os-release').read_text())
    engine, wanted = db_name.split(':')
    compiled = prepare(engine, schema, declarations(plan))
    if engine == 'sqlite':
        path = Path(args.database)
        require(path.is_file() and not path.is_symlink() and not args.socket, '기존 SQLite 파일 필요')
        db = sqlite3.connect(path.resolve().as_uri() + ('?mode=rw' if args.apply else '?mode=ro'), uri=True)
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('BEGIN IMMEDIATE' if args.apply else 'BEGIN')

        def query(sql):
            return db.execute(sql).fetchall()
    else:
        path = Path(args.socket or '')
        require(path.is_absolute() and re.fullmatch(r'/[a-zA-Z0-9_./-]+', str(path)), '절대 소켓 경로 필요')
        endpoint = path / '.s.PGSQL.5432' if engine == 'postgresql' else path
        require(stat.S_ISSOCK(endpoint.stat().st_mode), '로컬 소켓 필요')
        argv = cli(engine, args.database, str(path))

        def query(sql):
            prefix = 'SET search_path TO public; ' if engine == 'postgresql' else ''
            run = subprocess.run(argv + ['-c' if engine == 'postgresql' else '-e', prefix + sql],
                                 text=True, capture_output=True, timeout=30, check=True,
                                 env={'PATH': os.defpath, 'HOME': '/nonexistent', 'PGPASSFILE': '/dev/null'})
            return [line.split('\t') for line in run.stdout.splitlines()]

    require(match_version(wanted, version_of(engine, query)), 'DB 판 불일치')
    result = migrate(engine, query, compiled, args.apply)
    if engine == 'sqlite':
        db.commit()
        db.close()
    result['operations'] = plan['operations']
    print(json.dumps(result, ensure_ascii=False))


# SIMULATOR ONLY
import hashlib
import secrets
import tempfile
import time


_IMAGES = {'sqlite': ('python:3.13-slim', '65534:65534', None),
           'postgresql': ('postgres:16-alpine', '70:70', '/var/lib/postgresql/data'),
           'mysql': ('mysql:8.0', '999:999', '/var/lib/mysql')}

_BOOT = {
    'sqlite': ['sleep', '180'],
    'postgresql': ['/bin/sh', '-ec', 'initdb -D /tmp/db -A trust --no-locale >/dev/null; '
                   'exec timeout 180 postgres -D /tmp/db -k /tmp -h "" -c shared_buffers=16MB -c max_connections=8'],
    'mysql': ['/bin/sh', '-ec', 'mysqld --no-defaults --initialize-insecure --datadir=/tmp/db; '
              'exec timeout 180 mysqld --no-defaults --datadir=/tmp/db --socket=/tmp/db.sock --pid-file=/tmp/db.pid '
              '--performance-schema=OFF --max-connections=8 --table-open-cache=64 --skip-networking --mysqlx=OFF --skip-log-bin --secure-file-priv=NULL --innodb-buffer-pool-size=32M'],
}

_SQLITE = """import sqlite3, sys, json
db = sqlite3.connect('/tmp/rehearsal.sqlite')
print(json.dumps(db.execute(sys.stdin.read()).fetchall()))
db.commit()
"""


def component(text):
    require(isinstance(text, str) and re.fullmatch(r'[a-zA-Z]+[: ]\d+(?:\.\d+){0,3}', text),
            'OS와 DB에 종류와 판이 모두 필요함')
    return text.lower().replace(' ', ':')


def validate(site_id, profile, plan):
    require(type(profile) is dict and isinstance(site_id, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,80}', site_id),
            '사이트 ID 또는 프로필 오류')
    os_name, db_name = component(profile.get('os')), component(profile.get('db'))
    version = profile.get('version')
    require(isinstance(version, str) and re.fullmatch(r'[A-Za-z0-9._+-]{1,64}', version), '제품 판 누락 또는 형식 오류')
    engine = db_name.split(':')[0]
    require(engine in _IMAGES, '지원하지 않는 DB')
    schema = profile.get('schema', {})
    require(type(schema) is dict and len(schema) <= 16, '확인된 스키마는 최대 16개 테이블')
    custom = profile.get('customizations', [])
    require(not custom or schema, '커스터마이징은 확인된 스키마 필요')
    schema = {identifier(t): columns(v) for t, v in schema.items()}
    compiled = prepare(engine, schema, declarations(plan))
    return engine, (site_id, os_name, db_name, version, schema, plan), compiled


def image_for(docker, engine, site_id, profile):
    # Only a local allowlisted base. The derived image contains a digest, never site data or rows.
    base = docker('image', 'inspect', '--format', '{{.Id}}', _IMAGES[engine][0]).strip()
    require(re.fullmatch('sha256:[a-f0-9]{64}', base), '기준 이미지 확인 실패')
    encoded = json.dumps([site_id, profile, base], sort_keys=True, separators=(',', ':')).encode()
    digest = hashlib.sha256(encoded).hexdigest()
    image = 'cs-maint-local:site-' + digest[:32]
    label = 'cs.rehearsal'
    try:
        cached = docker('image', 'inspect', '--format', '{{ index .Config.Labels "cs.rehearsal" }}', image)
    except subprocess.CalledProcessError:
        cached = ''
    if cached.strip() != digest:
        # Commit an unstarted container, without running a Dockerfile, downloading or binding host paths.
        scratch = docker('create', '--pull=never', '--network=none', '--read-only', '--cap-drop=ALL',
                         '--security-opt=no-new-privileges', '--user', _IMAGES[engine][1],
                         '--entrypoint', '/bin/true', base).strip()
        try:
            docker('commit', '--change', 'LABEL ' + label + '=' + digest, scratch, image)
        finally:
            docker('rm', '-v', scratch)
    return image


def rehearse(docker, image, engine, params, compiled):
    _, os_name, db_name, _, schema, _ = params
    _, uid, volume = _IMAGES[engine]
    name = 'cs-check-' + secrets.token_hex(10)
    args = ['run', '-d', '--rm', '--name', name, '--pull=never', '--network=none', '--read-only',
            '--cap-drop=ALL', '--security-opt=no-new-privileges', '--user', uid, '--memory=640m',
            '--memory-swap=640m', '--cpus=1', '--pids-limit=96', '--log-driver=none',
            '--tmpfs', '/tmp:rw,noexec,nodev,nosuid,size=320m,mode=1777']
    if volume:
        args += ['--tmpfs', volume + ':rw,noexec,nodev,nosuid,size=1m']
    entry, *boot = _BOOT[engine]
    try:
        docker(*args, '--entrypoint', entry, image, *boot)
        check_os(os_name, docker('exec', name, 'cat', '/etc/os-release'))

        def query(sql):
            if engine == 'sqlite':
                return json.loads(docker('exec', '-i', name, 'python3', '-I', '-c', _SQLITE, data=sql))
            if engine == 'postgresql':
                argv = cli(engine, 'postgres', '/tmp') + ['-c', sql]
            else:
                argv = cli(engine, 'rehearsal', '/tmp/db.sock')[:-1] + ['-uroot', '-e', sql]
                if not sql.startswith(('SELECT VERSION()', 'CREATE DATABASE')):
                    argv.insert(-2, 'rehearsal')
            return [line.split('\t') for line in docker('exec', name, *argv).splitlines()]

        for _ in range(45):
            try:
                actual = version_of(engine, query)
                break
            except subprocess.CalledProcessError:
                if docker('inspect', '--format', '{{.State.Running}}', name).strip() != 'true':
                    raise Blocked('격리 DB 시작 실패')
                time.sleep(.3)
        else:
            raise Blocked('격리 DB 시작 실패')
        require(match_version(db_name.split(':')[1], actual), 'DB 판 불일치')
        if engine == 'mysql':
            query('CREATE DATABASE rehearsal')
        for table, fields in schema.items():
            query(create_sql(engine, table, fields))
        first = migrate(engine, query, compiled, True)
        again = migrate(engine, query, compiled, True)
        require(first['before'] == 0 and first['applied'] == len(compiled[-1])
                and again['applied'] == 0, '재실행 검증 실패')
        return actual, first, again
    finally:
        try:
            docker('rm', '-fv', name)
        except subprocess.CalledProcessError:
            # A failed process may have already been removed by --rm.
            require(not docker('ps', '-aq', '--filter', 'name=^/' + name + '$').strip(), '시험 환경 정리 실패')


def package(params, output_dir):
    src = Path(__file__).read_text(encoding='utf-8').split('\n# SIMULATOR ONLY')[0]
    src = '# 로컬 DB 변경. --help로 점검 방법을 확인하고 백업 후 --apply로 적용하세요.\n' + src.split('\n', 1)[1]
    payload = json.dumps(params, ensure_ascii=True, separators=(',', ':'))
    src += "\n\nif __name__ == '__main__':\n    try:\n        local_run(*json.loads(" + repr(payload) + "))\n"
    src += """    except Blocked as error:
        raise SystemExit(str(error))
    except (OSError, sqlite3.Error, subprocess.SubprocessError):
        raise SystemExit('로컬 DB 점검 또는 변경 실패. 적용 상태와 백업을 확인하세요.')
"""
    output_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=output_dir,
                                     prefix='maintenance-', suffix='.py', delete=False) as f:
        f.write(src)
        return f.name


def simulate(site_id: str, profile: dict, plan: dict, output_dir: Path) -> dict:
    """Verify an offline rehearsal before writing a standalone, dry-run-by-default Python script."""
    result = {'ok': False, 'summary': '', 'script': '', 'image': ''}
    try:
        engine, params, compiled = validate(site_id, profile, plan)
        with tempfile.TemporaryDirectory(prefix='cs-docker-') as folder:
            def docker(*args, data=None):
                # Ignore remote Docker contexts and client proxy/registry credentials.
                cmd = ['docker', '--config', folder, '--host', 'unix:///var/run/docker.sock', *args]
                return subprocess.run(cmd, text=True, capture_output=True, check=True, timeout=30, input=data,
                                      env={'PATH': os.environ.get('PATH', os.defpath), 'HOME': folder}).stdout
            image = image_for(docker, engine, site_id, profile)
            result['image'] = image
            actual, first, again = rehearse(docker, image, engine, params, compiled)
        result.update(ok=True, script=package(params, Path(output_dir)), before=first['before'], after=first['after'],
                      rerun=again['applied'], summary=f"{engine} {actual} · 가상 스키마 변경 {first['applied']}건 · "
                      f"재실행 변경 {again['applied']}건 · 실제 행과 제품 동작은 검증하지 않음")
    except Blocked as error:
        result['summary'] = 'blocked · ' + str(error)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError, IndexError):
        result['summary'] = 'blocked · 로컬 Docker 이미지, 격리 DB 또는 반입 파일 생성 실패'
    return result
