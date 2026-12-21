import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import os
os.environ['CS_GITHUB_ORG'] = 'example-org'

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cscore import setup as setup_mod  # noqa: E402
from cscore.fakes import FakeDrive, FakeSheets  # noqa: E402
from cscore.sheet import SheetTool  # noqa: E402

KST = timezone(timedelta(hours=9))
ACCOUNTS = {'cs': 'cs-bot@example.test', 'aicto': 'aicto-bot@example.test', 'field': 'field@example.test'}
SEED = ROOT / 'seed' / 'sheet.json'
SEED_WIKI = ROOT / 'seed' / 'wiki'


@pytest.fixture
def clock():
    return lambda: datetime(2026, 12, 21, 10, 0, 0, tzinfo=KST)


@pytest.fixture
def api():
    return FakeSheets()


@pytest.fixture
def sid(api):
    s = setup_mod.init(api, 'CS 관리(시험)', 'folder-1', ACCOUNTS)
    return s


@pytest.fixture
def seeded(api, sid):
    setup_mod.seed(api, sid, SEED)
    return sid


@pytest.fixture
def tool(api, seeded, clock):
    return SheetTool(api, seeded, mode='local', who='담당', clock=clock)


@pytest.fixture
def remote(api, seeded, clock):
    return SheetTool(api, seeded, mode='remote_append', who='', clock=clock)


@pytest.fixture
def drive():
    return FakeDrive()


@pytest.fixture
def wiki_root(tmp_path):
    import shutil
    dst = tmp_path / 'wiki'
    shutil.copytree(SEED_WIKI, dst)
    return dst


@pytest.fixture
def store(wiki_root):
    from cscore.store import LocalWikiStore
    from cscore import index as IDX
    s = LocalWikiStore(wiki_root)
    IDX.rebuild(s)
    return s
