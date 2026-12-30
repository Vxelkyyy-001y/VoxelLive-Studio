import json
import sys
import tempfile
import unittest
from pathlib import Path

PYTHON_ROOT = Path(__file__).resolve().parents[1] / "app" / "src" / "main" / "python"
if str(PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(PYTHON_ROOT))

import local_launcher  # noqa: E402


class FactoryRuntimeTests(unittest.TestCase):
    def test_factory_like_share_commands_seed_once_and_keep_spaces(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "factory-config.json").write_text(json.dumps({
                "events": {
                    "like": {"enabled": True, "target": 250, "commands": "/say Hello world\n/summon cow ~ ~ ~"},
                    "share": {"enabled": True, "commands": "say Shared by {PlayerName}"},
                }
            }), encoding="utf-8")
            self.assertTrue(local_launcher._seed_factory_event_config(str(root)))
            seeded = json.loads((root / "event_system.json").read_text(encoding="utf-8"))
            self.assertEqual(seeded["like"]["command"], "/say Hello world\n/summon cow ~ ~ ~")
            self.assertEqual(seeded["like"]["target"], 250)
            self.assertEqual(seeded["share"]["command"], "/say Shared by {PlayerName}")
            self.assertTrue(seeded["share"]["enabled"])
            self.assertFalse(local_launcher._seed_factory_event_config(str(root)))

    def test_factory_command_list_keeps_words_together(self):
        self.assertEqual(
            local_launcher._factory_command_text(["say Hello there", "/title @a title Welcome"]),
            "/say Hello there\n/title @a title Welcome",
        )


if __name__ == "__main__":
    unittest.main()
