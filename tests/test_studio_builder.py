import base64
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from windows.studio_backend import StudioStore

# Minimal valid one-pixel PNG used only for package-generation tests.
PNG_1PX = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/"
    "lS8AAAAASUVORK5CYII="
)


class StudioBuilderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = StudioStore(self.root / "profile", Path(__file__).resolve().parents[1])
        self.store.save_settings({"plugin_control_url": "https://plugin-control.example.workers.dev", "admin_api_key": "secret"})

    def tearDown(self):
        self.temp.cleanup()

    def test_blank_admin_key_does_not_erase_saved_secret(self):
        self.store.save_settings({"plugin_control_url": "https://plugin-control.example.workers.dev", "admin_api_key": ""})
        settings = self.store.read_settings()
        self.assertEqual(settings["admin_api_key"], "secret")

    def test_create_requires_application_icon(self):
        with self.assertRaisesRegex(ValueError, "Upload Application Icon"):
            self.store.create_app({"application_name": "Example App"})

    def test_create_packages_branding_and_factory_config(self):
        app = self.store.create_app({
            "application_name": "Voxel Survival",
            "icon_data_url": "data:image/png;base64," + PNG_1PX,
        })
        self.assertEqual(app["application_name"], "Voxel Survival")
        self.assertTrue(app["icon_url"])
        archive_path = self.store.get_export_path(app["id"])
        with zipfile.ZipFile(archive_path) as archive:
            names = set(archive.namelist())
            self.assertIn("customer.properties", names)
            self.assertIn("app/src/main/assets/factory-config.json", names)
            self.assertIn("app/src/main/res/drawable-nodpi/ic_customer.png", names)
            self.assertIn("app/src/main/AndroidManifest.xml", names)
            properties = archive.read("customer.properties").decode("utf-8")
            self.assertIn("applicationId=com.voxellive.customer.voxelsurvival", properties)
            factory = json.loads(archive.read("app/src/main/assets/factory-config.json"))
            self.assertEqual(factory["plugin_control_url"], "https://plugin-control.example.workers.dev")
            self.assertTrue(factory["factory_mode"])
            self.assertFalse(factory["customer_can_edit"])
        self.assertEqual(archive_path.stat().st_size > 1000, True)

    def test_application_identifier_is_sanitized_for_numeric_name(self):
        app = self.store.create_app({
            "application_name": "123 Parkour",
            "icon_data_url": "data:image/png;base64," + PNG_1PX,
        })
        self.assertTrue(app["application_id"].split(".")[-1].startswith("app"))


if __name__ == "__main__":
    unittest.main()
