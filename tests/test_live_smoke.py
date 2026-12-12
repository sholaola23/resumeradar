"""The live smoke check (.github/scripts/live_smoke.py) relies on two things
in the app: /api/health reports the deployed commit, and its probe scan (a
too-short job description) is refused before any AI call or scan count, so
the check spends nothing and leaves the public count alone."""
import importlib.util
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

with patch.dict(os.environ, {}, clear=True), patch('dotenv.load_dotenv'):
    import app as app_module  # noqa: E402

app = app_module.app

_spec = importlib.util.spec_from_file_location(
    'live_smoke', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               '.github', 'scripts', 'live_smoke.py'))
live_smoke = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(live_smoke)


class LiveSmokeContract(unittest.TestCase):
    def setUp(self):
        app.config['TESTING'] = True
        self.client = app.test_client()

    def test_health_reports_render_commit(self):
        with patch.dict(os.environ, {'RENDER_GIT_COMMIT': 'abc123def'}):
            data = self.client.get('/api/health').get_json()
        self.assertEqual(data['commit'], 'abc123def')
        self.assertEqual(data['status'], 'healthy')

    def test_health_commit_empty_off_render(self):
        with patch.dict(os.environ, {}, clear=True):
            data = self.client.get('/api/health').get_json()
        self.assertEqual(data['commit'], '')

    def test_probe_scan_spends_nothing_and_counts_nothing(self):
        with patch.object(app_module, 'get_ai_suggestions') as ai, \
                patch.object(app_module, '_increment_scan_count') as count:
            r = self.client.post('/api/scan', data=live_smoke.PROBE_SCAN)
        self.assertEqual(r.status_code, 400)
        self.assertIn('too short', r.get_json()['error'])
        ai.assert_not_called()
        count.assert_not_called()


if __name__ == '__main__':
    unittest.main()
