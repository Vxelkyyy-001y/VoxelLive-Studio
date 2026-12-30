import tempfile
import unittest
from pathlib import Path

from windows.desktop_app import resolve_android_template


class AndroidTemplateResolutionTests(unittest.TestCase):
    def test_resolves_template_inside_pyinstaller_bundle_root(self):
        with tempfile.TemporaryDirectory() as temp:
            bundle_root = Path(temp)
            template = bundle_root / "source-template"
            (template / "app").mkdir(parents=True)
            (template / "app" / "build.gradle.kts").write_text("plugins {}", encoding="utf-8")
            (template / "settings.gradle.kts").write_text("rootProject.name = \"Customer\"", encoding="utf-8")

            self.assertEqual(resolve_android_template(bundle_root), template.resolve())

    def test_rejects_incomplete_template_with_clear_file_list(self):
        with tempfile.TemporaryDirectory() as temp:
            bundle_root = Path(temp)
            (bundle_root / "source-template" / "app").mkdir(parents=True)
            with self.assertRaises(FileNotFoundError) as context:
                resolve_android_template(bundle_root)

            message = str(context.exception)
            self.assertIn("Template Android tidak lengkap", message)
            self.assertIn("settings.gradle.kts=False", message)


if __name__ == "__main__":
    unittest.main()
