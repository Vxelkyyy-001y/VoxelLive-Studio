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


    def test_websocket_snapshot_returns_private_lan_url_when_listener_is_ready(self):
        import socket

        class FakeBackend:
            state = {}
            get_lan_ip = lambda self: "192.168.1.44"

            def __init__(self, port):
                self.MC_PORT = port

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            snapshot = local_launcher._websocket_snapshot(FakeBackend(port))

        self.assertTrue(snapshot["websocket_ready"])
        self.assertEqual(snapshot["websocket_host"], "192.168.1.44")
        self.assertEqual(snapshot["websocket_port"], port)
        self.assertEqual(snapshot["websocket_url"], f"ws://192.168.1.44:{port}")

    def test_websocket_snapshot_hides_non_private_addresses(self):
        class FakeBackend:
            state = {}
            MC_PORT = 6464

            def get_lan_ip(self):
                return "8.8.8.8"

        snapshot = local_launcher._websocket_snapshot(FakeBackend())
        self.assertFalse(snapshot["websocket_ready"])
        self.assertEqual(snapshot["websocket_host"], "")
        self.assertEqual(snapshot["websocket_url"], "")

    def test_websocket_snapshot_reports_not_ready_when_port_is_closed(self):
        import socket

        class FakeBackend:
            state = {}
            get_lan_ip = lambda self: "192.168.1.44"

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as unused:
            unused.bind(("127.0.0.1", 0))
            port = unused.getsockname()[1]
        backend = FakeBackend()
        backend.MC_PORT = port
        snapshot = local_launcher._websocket_snapshot(backend)
        self.assertFalse(snapshot["websocket_ready"])


if __name__ == "__main__":
    unittest.main()
