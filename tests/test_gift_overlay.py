import unittest
from types import SimpleNamespace

try:
    from app.src.main.python import gift_overlay
except ImportError:
    import gift_overlay


class GiftOverlayConfigTests(unittest.TestCase):
    def test_amount_and_sender_are_one_setting(self):
        cfg = gift_overlay.normalise_config({
            "rules": {"rose": {
                "gift_name": "Rose", "show_gift_information": True,
                "sender_field": "display_name", "custom_text": "PUNCH II!"
            }}
        })
        rule = cfg["rules"]["rose"]
        self.assertTrue(rule["show_gift_information"])
        self.assertEqual(rule["sender_field"], "display_name")
        self.assertEqual(rule["custom_text"], "PUNCH II!")
        self.assertNotIn("show_gift_amount", rule)
        self.assertNotIn("show_sender", rule)

    def test_normalise_rule_keeps_uploaded_image_animation_and_duration(self):
        image = "data:image/webp;base64," + ("A" * 120)
        rule = gift_overlay._normalise_rule({
            "gift_name": "Rose", "icon_data": image, "animation": "pulse",
            "duration_ms": 6000, "sender_field": "display_name",
        })
        self.assertEqual(rule["icon_data"], image)
        self.assertEqual(rule["animation"], "pulse")
        self.assertEqual(rule["duration_ms"], 6000)
        self.assertEqual(rule["sender_field"], "display_name")

    def test_normalise_config_preserves_rules_per_preset(self):
        image = "data:image/webp;base64," + ("A" * 120)
        cfg = gift_overlay.normalise_config({
            "active_preset_id": "preset-main",
            "preset_rules": {
                "preset-main": {"7": {"gift_name": "Rose", "icon_data": image}},
                "preset-other": {"8": {"gift_name": "Finger Heart", "custom_text": "HEART"}},
            },
        })
        self.assertEqual(cfg["active_preset_id"], "preset-main")
        self.assertEqual(cfg["preset_rules"]["preset-main"]["7"]["icon_data"], image)
        self.assertEqual(cfg["preset_rules"]["preset-other"]["8"]["custom_text"], "HEART")

    def test_gift_icon_rules_are_isolated_and_copied_with_preset_creation(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            manager = gift_overlay.GiftOverlayManager()
            manager.bind(SimpleNamespace(ACTIVE_USER_ID="preset-scope-user"), folder)
            manager.save_rule({"gift_id": "7", "gift_name": "Rose", "custom_text": "PUNCH"})
            manager.set_active_preset("preset-one")
            manager.save_rule({"gift_id": "7", "gift_name": "Rose", "custom_text": "PUNCH II!"})
            manager.set_active_preset("preset-two")
            self.assertEqual(manager.get_rules("preset-two")["7"]["custom_text"], "PUNCH II!")
            manager.save_rule({"gift_id": "8", "gift_name": "Finger Heart", "custom_text": "HEART"})
            manager.set_active_preset("preset-one")
            self.assertEqual(manager.get_rules("preset-one")["7"]["custom_text"], "PUNCH II!")
            self.assertNotIn("8", manager.get_rules("preset-one"))
            manager.set_active_preset("preset-two")
            self.assertEqual(manager.get_rules("preset-two")["8"]["custom_text"], "HEART")

    def test_live_event_runtime_uses_rules_from_active_preset(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            manager = gift_overlay.GiftOverlayManager()
            manager.bind(SimpleNamespace(ACTIVE_USER_ID="runtime-preset-user"), folder)
            manager.set_active_preset("preset-a")
            manager.save_rule({"gift_id": "7", "gift_name": "Rose", "custom_text": "A"})
            manager.set_active_preset("preset-b")
            manager.save_rule({"gift_id": "7", "gift_name": "Rose", "custom_text": "B"})
            self.assertEqual(manager._runtime_config()["rules"]["7"]["custom_text"], "B")
            manager.set_active_preset("preset-a")
            self.assertEqual(manager._runtime_config()["rules"]["7"]["custom_text"], "A")

    def test_share_preset_attachment_uploads_image_and_never_sends_write_token_in_body(self):
        import tempfile
        image = "data:image/webp;base64," + ("A" * 120)
        with tempfile.TemporaryDirectory() as folder:
            manager = gift_overlay.GiftOverlayManager()
            manager.bind(SimpleNamespace(ACTIVE_USER_ID="preset-share-source"), folder)
            manager.set_active_preset("preset-source")
            manager.save_rule({"gift_id": "7", "gift_name": "Rose", "icon_data": image, "custom_text": "PUNCH II!"})
            config = manager.get_config(include_secret=True)
            config.update({"public_id": "a" * 32, "write_token": "w" * 48,
                           "public_url": "https://overlay.example/o/" + "a" * 32})
            manager._write_config(config)
            captured = {}
            def fake_http(url, payload, headers=None, timeout=8.0):
                captured.update(url=url, payload=payload, headers=headers or {})
                return {"ok": True, "message": "stored"}
            manager._http_json = fake_http
            result = manager.share_preset_attachment("b" * 48, "preset-source")
            self.assertTrue(result["ok"])
            self.assertIn("/api/preset-share/", captured["url"])
            self.assertEqual(captured["payload"]["rules"]["7"]["icon_data"], image)
            self.assertEqual(captured["headers"]["Authorization"], "Bearer " + "w" * 48)
            self.assertNotIn("write_token", captured["payload"])

    def test_import_preset_attachment_restores_image_into_target_preset(self):
        import tempfile
        image = "data:image/webp;base64," + ("B" * 120)
        with tempfile.TemporaryDirectory() as folder:
            manager = gift_overlay.GiftOverlayManager()
            manager.bind(SimpleNamespace(ACTIVE_USER_ID="preset-share-target"), folder)
            manager._http_get_json = lambda url, **kwargs: {
                "ok": True,
                "rules": {"7": {"gift_id": "7", "gift_name": "Rose", "icon_data": image,
                                 "custom_text": "PUNCH II!", "animation": "pulse", "duration_ms": 6000}},
            }
            result = manager.import_preset_attachment("a" * 32, "b" * 48, "imported-preset")
            self.assertTrue(result["ok"])
            restored = manager.get_rules("imported-preset")["7"]
            self.assertEqual(restored["icon_data"], image)
            self.assertEqual(restored["custom_text"], "PUNCH II!")
            self.assertEqual(restored["duration_ms"], 6000)

    def test_normalise_rule_rejects_unsafe_image_and_clamps_options(self):
        rule = gift_overlay._normalise_rule({
            "icon_data": "data:text/html;base64,PHNjcmlwdD4=",
            "duration_ms": 999999, "animation": "javascript",
        })
        self.assertEqual(rule["icon_data"], "")
        self.assertEqual(rule["duration_ms"], 12000)
        self.assertEqual(rule["animation"], "glow_rotate_pulse")

    def test_save_and_remove_rule_are_persisted_per_account(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            manager = gift_overlay.GiftOverlayManager()
            manager.bind(SimpleNamespace(ACTIVE_USER_ID="test-user"), folder)
            manager.save_rule({"gift_id": "7", "gift_name": "Rose", "enabled": True, "custom_text": "PUNCH II!"})
            self.assertIn("7", manager.get_rules())
            manager.remove_rule({"gift_id": "7", "gift_name": "Rose"})
            self.assertNotIn("7", manager.get_rules())

    def test_handle_gift_forwards_uploaded_icon_sender_animation_and_duration(self):
        import asyncio
        icon = "data:image/webp;base64," + ("A" * 120)
        config = gift_overlay.normalise_config({
            "enabled": True,
            "rules": {"7": {
                "gift_id": "7", "gift_name": "Rose", "enabled": True,
                "custom_text": "PUNCH II!", "icon_data": icon,
                "show_gift_information": True, "sender_field": "display_name",
                "animation": "pulse", "duration_ms": 6000,
            }},
        })
        event = SimpleNamespace(
            gift=SimpleNamespace(id=7, name="Rose", streakable=False),
            repeat_count=79,
            user=SimpleNamespace(unique_id="vxelkyyy", nickname="Vxelzz"),
        )
        manager = gift_overlay.GiftOverlayManager()
        manager.get_config = lambda include_secret=False: config
        delivered = []
        manager._push_event = delivered.append
        asyncio.run(manager.handle_gift(event))
        self.assertEqual(len(delivered), 1)
        payload = delivered[0]
        self.assertEqual(payload["icon_url"], icon)
        self.assertEqual(payload["sender"], "Vxelzz")
        self.assertEqual(payload["amount"], 79)
        self.assertEqual(payload["animation"], "pulse")
        self.assertEqual(payload["duration_ms"], 6000)

    def test_auto_provision_uses_publisher_worker_and_reuses_public_url(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            manager = gift_overlay.GiftOverlayManager()
            manager.bind(SimpleNamespace(ACTIVE_USER_ID="auto-provision-user"), folder)
            calls = []

            def fake_request(url, payload, headers=None, timeout=8.0):
                calls.append((url, payload))
                return {"ok": True, "public_url": "https://voxellive-public-overlay.zyuwafiqillah.workers.dev/o/" + url.split("/api/register/")[1]}

            manager._http_json = fake_request
            first = manager.ensure_public_url()
            second = manager.ensure_public_url()

            self.assertTrue(first["ok"])
            self.assertFalse(first["already_registered"])
            self.assertTrue(second["already_registered"])
            self.assertEqual(first["public_url"], second["public_url"])
            self.assertEqual(len(calls), 1)
            self.assertEqual(manager.get_config()["worker_url"], gift_overlay.DEFAULT_WORKER_URL)
            self.assertTrue(manager.get_config()["enabled"])


    def test_http_json_sends_descriptive_user_agent_for_workers_dev(self):
        from unittest.mock import patch

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self, _limit):
                return b'{"ok": true}'

        captured = {}

        def fake_urlopen(request, timeout=8.0):
            captured["user_agent"] = request.get_header("User-agent")
            captured["timeout"] = timeout
            return FakeResponse()

        with patch.object(gift_overlay.urllib.request, "urlopen", side_effect=fake_urlopen):
            result = gift_overlay.GiftOverlayManager._http_json(
                "https://voxellive-public-overlay.zyuwafiqillah.workers.dev/api/test",
                {"probe": True},
            )

        self.assertTrue(result["ok"])
        self.assertEqual(captured["user_agent"], "VoxelLive-PublicOverlay/4.0.1")
        self.assertEqual(captured["timeout"], 8.0)


    def test_simulated_gift_uses_saved_gift_icon_rule_and_returns_browser_source_count(self):
        config = gift_overlay.normalise_config({
            "enabled": True,
            "public_url": "https://overlay.example/o/test-room",
            "rules": {"7": {
                "gift_id": "7", "gift_name": "Rose", "enabled": True,
                "custom_text": "PUNCH II!", "show_gift_information": True,
                "sender_field": "display_name", "animation": "pulse", "duration_ms": 6000,
                "icon_url": "https://cdn.example/rose.webp",
            }},
        })
        manager = gift_overlay.GiftOverlayManager()
        manager.get_config = lambda include_secret=False: config
        captured = []
        manager._push_event = lambda payload: (captured.append(payload) or {"ok": True, "viewers_notified": 1})
        result = manager.send_test_gift({"gift_id": "7", "gift_name": "Rose", "amount": 1})
        self.assertTrue(result["ok"])
        self.assertEqual(result["viewers_notified"], 1)
        self.assertEqual(result["public_url"], "https://overlay.example/o/test-room")
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0]["custom_text"], "PUNCH II!")
        self.assertEqual(captured[0]["icon_url"], "https://cdn.example/rose.webp")
        self.assertEqual(captured[0]["sender"], "Vxelzz")
        self.assertEqual(captured[0]["animation"], "pulse")
        self.assertEqual(captured[0]["duration_ms"], 6000)

    def test_simulated_gift_requires_enabled_overlay_rule(self):
        config = gift_overlay.normalise_config({
            "enabled": True,
            "rules": {"7": {"gift_id": "7", "gift_name": "Rose", "enabled": False}},
        })
        manager = gift_overlay.GiftOverlayManager()
        manager.get_config = lambda include_secret=False: config
        with self.assertRaisesRegex(ValueError, "Enable Gift Icon"):
            manager.send_test_gift({"gift_id": "7", "gift_name": "Rose"})

    def test_private_or_non_https_worker_url_is_rejected(self):
        with self.assertRaises(ValueError):
            gift_overlay.normalise_config({"worker_url": "http://localhost:8787"})

    def test_rule_matches_gift_id_before_name(self):
        rules = {
            "7": {"gift_id": "7", "gift_name": "Rose"},
            "name:rose": {"gift_name": "Rose", "custom_text": "by name"},
        }
        # Match the numeric TikTok Gift ID before falling back to the name.
        found = gift_overlay.GiftOverlayManager._rule_for({"rules": rules}, "7", "Rose")
        self.assertEqual(found["gift_id"], "7")

    def test_event_extraction_uses_repeat_count_and_sender_fields(self):
        event = SimpleNamespace(
            gift=SimpleNamespace(id=7, name="Rose", streakable=False),
            repeat_count=79,
            user=SimpleNamespace(unique_id="vxelkyyy", nickname="Vxelzz"),
        )
        manager = gift_overlay.GiftOverlayManager()
        gid, name, gift = manager._gift_identity(event)
        handle, display = manager._sender(event)
        self.assertEqual((gid, name), ("7", "Rose"))
        self.assertEqual(manager._amount(event), 79)
        self.assertEqual((handle, display), ("vxelkyyy", "Vxelzz"))


if __name__ == "__main__":
    unittest.main()
