"""Offline launch checks. No network access or live process changes."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('starter', Path(__file__).with_name('start.py'))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class StartTests(unittest.TestCase):
    def test_live_lock_and_stale_lock(self):
        import fcntl
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'ROOT', Path(tmp)), \
                patch.object(app.config, 'lock_name', return_value='poll.lock'):
            logs = app.ROOT/'logs'
            logs.mkdir()
            with (logs/'poll.lock').open('w') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                self.assertTrue(app.running())
            self.assertFalse(app.running())

    def test_company_only_and_reuse(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'ROOT', Path(tmp)), \
                patch.object(app.config, 'path', return_value=Path(tmp)/'cs-agent.json'), \
                patch.object(app.config, 'load') as cfg, patch.object(app, 'running', side_effect=[False,False,True,True]), \
                patch.object(app.subprocess, 'Popen') as spawn, patch.dict(app.os.environ, CS_TOKEN=__file__):
            cfg.return_value = {'workspace':'example'}
            with self.assertRaises(SystemExit):
                app.start(False)
            spawn.assert_not_called()
            cfg.return_value = dict(workspace='company', sheet_id='x', wiki_folder_id='y', sales_sheet_id='z')
            app.start(False)
            app.start(False)
            spawn.assert_called_once()


if __name__ == '__main__':
    unittest.main()
