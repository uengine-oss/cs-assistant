"""Start only factory-authorized context collection for an untouched CS event."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from . import config
from .maintenance import PREFIX, digest

INBOX = Path.home() / '.claude/change-board/inbox.jsonl'
ROOT = Path(config.ROOT)


def verified_fp(inbox, cid, event):
    """Only one exact, trusted factory proposal may authorize this event."""
    if (not isinstance(cid, str) or not re.fullmatch('MC-[0-9a-f]{16}', cid)
            or not isinstance(event, str) or not re.fullmatch('[0-9a-f]{16}', event)):
        return None
    try:
        return _lookup(Path(inbox), cid, event)
    except (OSError, ValueError):
        return None


def _lookup(inbox, cid, event):
    found = None
    with inbox.open(encoding='utf-8') as stream:
        for raw in stream:
            if event not in raw:
                continue
            item = json.loads(raw)
            if not isinstance(item, dict) or item.get('maintenance') != {'caseId': cid, 'eventId': event}:
                continue
            fp = item.get('fp')
            if (found or item.get('kind') != 'propose' or item.get('status') != 'received'
                    or item.get('key') != 'auto' or item.get('text') != f'[maintenance-case] {cid} {event}'
                    or not isinstance(fp, str) or not re.fullmatch('[0-9a-f]{40}', fp)):
                return None
            found = fp
    return found


class MaintenanceStart:
    def __init__(self, inbox=INBOX, work=ROOT / 'out' / 'maintenance', background=False):
        self.inbox, self.work = Path(inbox), Path(work)

        # Separate capacity for stop signals even while transcription occupies every worker.
        self.pools = {False: ThreadPoolExecutor(2), True: ThreadPoolExecutor(1)} if background else {}
        self.active = {}

    def submit(self, rows):
        self.active = {key: job for key, job in self.active.items() if not job.done()}
        ready = []
        for row in rows:
            verified = self._verify(row)
            if verified:
                ready.append((row, *verified))
        seen, count = set(), 0
        for row, cid, stop, fp in sorted(ready, key=lambda x: not x[2]):
            if cid in seen:
                continue
            seen.add(cid)
            if not self.pools:
                count += self._collect(row, fp)
                continue
            if (stop, cid) in self.active or (True, cid) in self.active:
                continue
            if sum(k[0] == stop for k in self.active) >= (1 if stop else 2):
                continue  # Leave excess events in the sheet for a fresh read next poll.
            self.active[stop, cid] = self.pools[stop].submit(self._collect, row, fp)
            count += 1
        return count

    def _verify(self, row):
        action, event = row.get('조치'), row.get('지문')
        if row.get('처리') not in ('', None) or not isinstance(action, str) or not action.startswith(PREFIX):
            return None
        try:
            request = json.loads(action[len(PREFIX):])
            cid = request.get('caseId') if isinstance(request, dict) else None
            fp = verified_fp(self.inbox, cid, event)
            if not fp:
                return None
            return cid, request.get('kind') == 'stop', fp
        except ValueError:
            return None

    def _collect(self, row, fp):
        try:
            event = row['지문']
            directory = self.work / event
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            if directory.is_symlink():
                return 0
            # The CLI owns factory.lock and rechecks the live row under that lock.
            result = subprocess.run(
                [sys.executable, str(ROOT / 'tools/maintenance.py'), 'context', fp],
                env=dict(os.environ, CS_AUTO_CONTEXT='1'), stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=3600)
            data = json.loads(result.stdout)
            if (not isinstance(data, dict) or data.get('digest') != digest(row)
                    or data.get('siteId') != row.get('사이트ID')):
                return 0
            with tempfile.NamedTemporaryFile(dir=directory, delete=False) as output:
                path = Path(output.name)
                try:
                    os.fchmod(output.fileno(), 0o600)
                    output.write(result.stdout)
                    output.flush()
                    path.replace(directory / 'context.json')
                finally:
                    path.unlink(missing_ok=True)
            return 1
        except (ValueError, OSError, subprocess.SubprocessError):
            # Never propagate child output or customer data into poller logs.
            return 0
