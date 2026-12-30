import unittest
from pathlib import Path


class PluginStudioUITests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[1]
        self.web = self.root / "windows" / "studio_web"
        self.html = (self.web / "index.html").read_text(encoding="utf-8")
        self.js = (self.web / "app.js").read_text(encoding="utf-8")

    def test_overview_contains_create_application_identity_fields(self):
        self.assertIn('id="page-overview"', self.html)
        self.assertIn('id="create-form"', self.html)
        self.assertIn('id="new-app-name"', self.html)
        self.assertIn('id="new-app-icon"', self.html)
        self.assertIn('Create Application', self.html)
        self.assertIn("if (!iconDataUrl)", self.js)

    def test_required_studio_sections_exist(self):
        for page in ("applications", "permissions", "settings", "workspace"):
            self.assertIn(f'id="page-{page}"', self.html)
        for workspace in ("events", "catalog", "icons", "map", "overlay", "build"):
            self.assertIn(f'id="workspace-{workspace}"', self.html)

    def test_gift_catalog_searches_name_id_and_coin(self):
        self.assertIn('id="catalog-search"', self.html)
        self.assertIn("function catalogItems()", self.js)
        self.assertIn("item.gift_name} ${item.gift_id} ${item.coins", self.js)
        self.assertIn("Import Catalog JSON", self.html)

    def test_multi_command_preserves_internal_spaces(self):
        self.assertIn("function normalizeCommandLines", self.js)
        self.assertIn("line.trim()", self.js)
        self.assertIn("line.startsWith('/')", self.js)
        self.assertIn("Maksimal 10 command", self.js)

    def test_overlay_copy_says_per_voxellive_account(self):
        self.assertIn("bukan per aplikasi", self.html)
        self.assertIn("satu akun", self.html.lower())


if __name__ == "__main__":
    unittest.main()
