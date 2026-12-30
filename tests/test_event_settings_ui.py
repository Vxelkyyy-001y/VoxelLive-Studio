import unittest
import zipfile
from pathlib import Path


class EventSettingsUITests(unittest.TestCase):
    def test_shared_dashboard_has_exactly_one_save_button_for_follow_like_share(self):
        repo = Path(__file__).resolve().parents[1]
        payload = repo / "app/src/main/assets/voxel_payload/app.imy"
        with zipfile.ZipFile(payload) as archive:
            html = archive.read("web/index.html").decode("utf-8")
            js = archive.read("web/app.js").decode("utf-8")
        self.assertEqual(html.count('id="save-event-settings"'), 1)
        self.assertNotIn('id="save-follow-btn"', html)
        self.assertIn('id="follow-enabled"', html)
        self.assertIn('id="like-enabled"', html)
        self.assertIn('id="share-enabled"', html)
        self.assertIn("post('/api/config'", js)
        self.assertIn("post('/api/event-system/config'", js)
        self.assertEqual(js.count("$('#save-event-settings').addEventListener('click'"), 1)


if __name__ == "__main__":
    unittest.main()
