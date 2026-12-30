import unittest
import zipfile
from pathlib import Path


class PresetGiftIconShareTests(unittest.TestCase):
    def test_dashboard_wraps_legacy_preset_code_and_restores_overlay_attachment(self):
        repo = Path(__file__).resolve().parents[1]
        archive = repo / "app/src/main/assets/voxel_payload/app.imy"
        with zipfile.ZipFile(archive) as payload:
            app_js = payload.read("web/app.js").decode("utf-8")
        self.assertIn("VLXG1.", app_js)
        self.assertIn("/api/gift-overlay/preset-share", app_js)
        self.assertIn("/api/gift-overlay/preset-import", app_js)
        self.assertIn("parsePresetShareCode", app_js)

    def test_worker_preset_share_endpoint_is_authenticated_and_expires_attachments(self):
        worker = (Path(__file__).resolve().parents[1] / "public-overlay/worker.js").read_text(encoding="utf-8")
        self.assertIn('parts[1] === "preset-share"', worker)
        self.assertIn('"/preset-share/"', worker)
        self.assertIn('constantTimeEqual(expected, await sha256(supplied))', worker)
        self.assertIn('90 * 24 * 60 * 60 * 1000', worker)
        self.assertIn('async alarm()', worker)

    def test_local_backend_keeps_share_token_out_of_preset_attachment(self):
        source = (Path(__file__).resolve().parents[1] / "app/src/main/python/gift_overlay.py").read_text(encoding="utf-8")
        self.assertIn("def share_preset_attachment", source)
        self.assertIn("def import_preset_attachment", source)
        self.assertIn('"rules": rules', source)
        self.assertIn('"Authorization": "Bearer " + config["write_token"]', source)
        self.assertIn('"write_token"', source)
        self.assertIn('def set_active_preset', source)


if __name__ == "__main__":
    unittest.main()
