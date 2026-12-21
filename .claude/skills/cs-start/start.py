"""Use the same OS lock as the company poller, even when launched by a supervisor."""
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from cscore import config


def running():
    lock = ROOT/'logs'/config.lock_name()
    try:
        with lock.open('rb') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True
    return False


def start(status):
    if Path(config.path()).resolve() != (ROOT/'cs-agent.json').resolve():
        raise SystemExit('다른 CS_AGENT_CONFIG가 지정됨 · 회사 설정 확인 필요')
    if running():
        print('CS 폴러 실행 중 · 기존 잠금 유지')
        return
    if status:
        raise SystemExit('CS 폴러 중지됨')
    cfg = config.load()
    if cfg.get('workspace') != 'company' or not all(cfg.get(k) for k in
            ('sheet_id', 'wiki_folder_id', 'sales_sheet_id')):
        raise SystemExit('회사 작업 공간 설정 필요 · docs/maintenance.md')
    folder = Path(os.getenv('CS_CONFIG_DIR') or Path.home()/'.config/change-board')
    if not Path(os.getenv('CS_TOKEN') or folder/'token.json').is_file():
        raise SystemExit('Google 계정 연결 필요')
    logs = ROOT/'logs'
    logs.mkdir(mode=0o700, exist_ok=True)
    with (logs/'cs-start.log').open('ab') as stream:
        child = subprocess.Popen([sys.executable, '-u', 'poller/poll.py', 'run'], cwd=ROOT,
                                 stdin=subprocess.DEVNULL, stdout=stream, stderr=stream,
                                 env={**os.environ, 'POLL_SECONDS':os.getenv('POLL_SECONDS') or '30'},
                                 start_new_session=True)
    for _ in range(50):
        time.sleep(.2)
        if running():
            print('CS 폴러 실행 중 · 첫 수집 결과는 로그에서 확인')
            return
        if child.poll() is not None:
            break
    raise SystemExit('CS 폴러 기동 미확인 · logs/cs-start.log 확인')


if __name__ == '__main__':
    if sys.argv[1:] not in ([], ['--status']):
        raise SystemExit('start.py [--status]')
    os.umask(0o077)
    if sys.argv[1:]:
        start(True)
    else:
        import fcntl
        with open(__file__, 'rb') as guard:
            fcntl.flock(guard, fcntl.LOCK_EX)
            start(False)
