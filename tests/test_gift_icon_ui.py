import unittest
import zipfile
from pathlib import Path


class GiftIconDashboardIntegrationTests(unittest.TestCase):
    def test_gift_icon_controls_are_inside_bundled_add_gift_modal(self):
        archive = Path(__file__).resolve().parents[1] / "app/src/main/assets/voxel_payload/app.imy"
        with zipfile.ZipFile(archive) as payload:
            html = payload.read("web/index.html").decode("utf-8")
            app_js = payload.read("web/app.js").decode("utf-8")
            css = payload.read("web/style.css").decode("utf-8")
        self.assertIn('id="gift-icon-settings-title"', html)
        self.assertIn('id="gift-icon-file"', html)
        self.assertIn('id="gift-custom-text"', html)
        self.assertIn('id="gift-show-information"', html)
        self.assertIn("/api/gift-overlay/rules", app_js)
        self.assertIn("compressGiftIconFile", app_js)
        self.assertIn("Minecraft Ten", html)
        self.assertIn("max-height:calc(100vh - 40px)", css)
        self.assertIn('id="public-overlay-url"', html)
        self.assertIn("/api/gift-overlay/auto-provision", app_js)
        self.assertIn("loadPublicOverlay()", app_js)
        self.assertIn(".public-overlay-panel", css)
        self.assertNotIn('href="/gift-overlay-settings"', html)

    def test_simulation_sends_both_minecraft_command_and_obs_overlay_event(self):
        archive = Path(__file__).resolve().parents[1] / "app/src/main/assets/voxel_payload/app.imy"
        with zipfile.ZipFile(archive) as payload:
            app_js = payload.read("web/app.js").decode("utf-8")
        self.assertIn("async function sendGiftOverlaySimulation(gift)", app_js)
        self.assertIn("post('/api/test'", app_js)
        self.assertIn("post('/api/gift-overlay/test'", app_js)
        self.assertIn("viewers_notified", app_js)


if __name__ == "__main__":
    unittest.main()
    def test_share_preset_wraps_legacy_code_with_gift_icon_attachment_and_import_restores_it(self):
        archive = Path(__file__).resolve().parents[1] / "app/src/main/assets/voxel_payload/app.imy"
        with zipfile.ZipFile(archive) as payload:
            app_js = payload.read("web/app.js").decode("utf-8")
        self.assertIn("VLXG1.", app_js)
        self.assertIn("/api/gift-overlay/preset-share", app_js)
        self.assertIn("/api/gift-overlay/preset-import", app_js)
        self.assertIn("parsePresetShareCode", app_js)
        self.assertIn("Gift Icon dan gambar ikut dipulihkan", app_js)

