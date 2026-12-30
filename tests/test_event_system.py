import asyncio
import pathlib
import tempfile
import unittest
import sys
import types
from unittest import mock

from app.src.main.python import event_system


class FakeBackend:
    def __init__(self, data_dir):
        self.state = {
            "tiktok_username": "streamer_a",
            "tiktok_status": "connected",
            "minecraft_connected": True,
        }
        self.DATA_DIR = data_dir
        self.sent = []

    async def send_minecraft_command_async(self, command):
        self.sent.append(command)
        return True


class EventSystemTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.backend = FakeBackend(self.temp_dir.name)
        self.manager = event_system.EventSystem()
        self.manager.backend = self.backend
        self.manager.data_dir = pathlib.Path(self.temp_dir.name)
        self.manager.config_path = self.manager.data_dir / "event_system.json"
        self.manager._load_config()

    def tearDown(self):
        self.temp_dir.cleanup()

    async def test_like_threshold_carries_remainder_for_each_user(self):
        self.manager.save_config({
            "like": {"enabled": True, "target": 18, "command": "/say {PlayerName} {Username}"},
            "follow": {"storage_mode": "permanent"},
            "share": {"enabled": False, "storage_mode": "per_live", "command": ""},
        })
        alice = {"user": {"unique_id": "alice_handle", "nickname": "Alice Display", "user_id": "100"}, "count": 20, "room_id": "room-1"}
        await self.manager.handle_event("like", alice)
        self.assertEqual(self.backend.sent, ["/say alice_handle Alice Display"])
        self.assertEqual(self.manager._like_counts["100"], 20)

        await self.manager.handle_event("like", {"user": alice["user"], "count": 15, "room_id": "room-1"})
        self.assertEqual(len(self.backend.sent), 1)  # 2 leftover + 15 = 17
        await self.manager.handle_event("like", {"user": alice["user"], "count": 1, "room_id": "room-1"})
        self.assertEqual(len(self.backend.sent), 2)  # 18 reaches the next threshold

        bob = {"user": {"unique_id": "bob_handle", "nickname": "Bob", "user_id": "200"}, "count": 17, "room_id": "room-1"}
        await self.manager.handle_event("like", bob)
        self.assertEqual(len(self.backend.sent), 2)  # Each viewer has a separate count

    async def test_share_per_live_deduplicates_until_live_end(self):
        self.manager.save_config({
            "like": {"enabled": False, "target": 18, "command": ""},
            "follow": {"storage_mode": "permanent"},
            "share": {"enabled": True, "storage_mode": "per_live", "command": "/say shared by {PlayerName} ({Username})"},
        })
        event = {"user": {"unique_id": "alice", "nickname": "Alice", "user_id": "100"}, "room_id": "room-1"}
        await self.manager.handle_event("share", event)
        await self.manager.handle_event("share", event)
        self.assertEqual(self.backend.sent, ["/say shared by alice (Alice)"])
        self.manager.on_live_end()
        await self.manager.handle_event("share", {**event, "room_id": "room-2"})
        self.assertEqual(len(self.backend.sent), 2)

    async def test_share_permanent_survives_manager_restart(self):
        self.manager.save_config({
            "like": {"enabled": False, "target": 18, "command": ""},
            "follow": {"storage_mode": "permanent"},
            "share": {"enabled": True, "storage_mode": "permanent", "command": "/say {PlayerName}"},
        })
        event = {"user": {"unique_id": "alice", "nickname": "Alice", "user_id": "100"}, "room_id": "room-1"}
        await self.manager.handle_event("share", event)
        restarted = event_system.EventSystem()
        restarted.backend = self.backend
        restarted.data_dir = pathlib.Path(self.temp_dir.name)
        restarted.config_path = restarted.data_dir / "event_system.json"
        restarted._load_config()
        self.assertFalse(restarted._claim_once("share", "100", "permanent"))

    async def test_history_is_separated_by_creator_account(self):
        self.manager._claim_once("follow", "100", "permanent")
        self.backend.state["tiktok_username"] = "streamer_b"
        self.assertTrue(self.manager._claim_once("follow", "100", "permanent"))
        self.backend.state["tiktok_username"] = "streamer_a"
        self.assertFalse(self.manager._claim_once("follow", "100", "permanent"))

    async def test_clear_history_removes_per_live_and_permanent(self):
        self.manager._claim_once("follow", "100", "permanent")
        self.manager._ensure_session("room-1")
        self.manager._claim_once("follow", "200", "per_live")
        self.manager.clear_history("follow")
        self.assertTrue(self.manager._claim_once("follow", "100", "permanent"))
        self.assertTrue(self.manager._claim_once("follow", "200", "per_live"))

    async def test_placeholder_mapping_is_exactly_requested(self):
        command = event_system.replace_placeholders(
            "/say {Username} / @{PlayerName}",
            player_name="vxelkyyy",
            username="志丹",
        )
        self.assertEqual(command, "/say 志丹 / @vxelkyyy")

    async def test_follow_claim_once_respects_per_live_and_permanent_modes(self):
        self.manager.save_config({
            "like": {"enabled": False, "target": 18, "command": ""},
            "follow": {"storage_mode": "per_live"},
            "share": {"enabled": False, "storage_mode": "per_live", "command": ""},
        })
        self.manager._ensure_session("room-1")
        self.assertTrue(self.manager.claim_follow_once("alice"))
        self.assertFalse(self.manager.claim_follow_once("alice"))
        self.manager.on_live_end()
        self.manager._ensure_session("room-2")
        self.assertTrue(self.manager.claim_follow_once("alice"))
        self.manager.save_config({
            "like": {"enabled": False, "target": 18, "command": ""},
            "follow": {"storage_mode": "permanent"},
            "share": {"enabled": False, "storage_mode": "per_live", "command": ""},
        })
        self.assertTrue(self.manager.claim_follow_once("bob"))
        self.assertFalse(self.manager.claim_follow_once("bob"))

    async def test_account_switch_restores_separate_session_state(self):
        self.manager.save_config({
            "like": {"enabled": True, "target": 18, "command": "/say like"},
            "follow": {"storage_mode": "per_live"},
            "share": {"enabled": False, "storage_mode": "per_live", "command": ""},
        })
        self.manager._ensure_session("room-a")
        await self.manager.handle_event("like", {
            "user": {"unique_id": "alice", "nickname": "Alice", "user_id": "100"},
            "count": 7,
            "room_id": "room-a",
        })
        self.backend.state["tiktok_username"] = "streamer_b"
        self.manager._ensure_session("room-b")
        self.assertEqual(self.manager._like_counts, {})
        self.manager._claim_once("share", "100", "permanent")
        self.backend.state["tiktok_username"] = "streamer_a"
        self.manager._ensure_session("room-a")
        self.assertEqual(self.manager._like_counts.get("100"), 7)
        self.assertTrue(self.manager._claim_once("share", "100", "permanent"))
        self.backend.state["tiktok_username"] = "streamer_b"
        self.assertFalse(self.manager._claim_once("share", "100", "permanent"))

    async def test_live_end_clears_only_per_live_follow_and_share_history(self):
        self.manager._ensure_session("room-1")
        self.manager._claim_once("follow", "viewer-1", "per_live")
        self.manager._claim_once("share", "viewer-2", "per_live")
        self.manager._claim_once("follow", "viewer-3", "permanent")
        self.manager.on_live_end()
        follow_live = self.manager._read_history("follow", "per_live")
        share_live = self.manager._read_history("share", "per_live")
        follow_permanent = self.manager._read_history("follow", "permanent")
        self.assertEqual(follow_live.get("users"), [])
        self.assertEqual(share_live.get("users"), [])
        self.assertEqual(follow_permanent.get("users"), ["viewer-3"])

    async def test_follow_event_context_replaces_placeholders_and_uses_stable_user_id(self):
        class FollowBackend(FakeBackend):
            def __init__(self, data_dir):
                super().__init__(data_dir)
                self.follow_result = None

            def claim_follow_once(self, username):
                self.follow_result = username
                return True

            async def process_tiktok_follow(self, event):
                await self.send_minecraft_command_async("say {PlayerName} / {Username}")
                return self.claim_follow_once(event["user"]["unique_id"])

        backend = FollowBackend(self.temp_dir.name)
        manager = event_system.EventSystem()
        manager.backend = backend
        manager.data_dir = pathlib.Path(self.temp_dir.name)
        manager.config_path = manager.data_dir / "event_system.json"
        manager._load_config()
        manager._loaded_account = manager._creator_account()
        manager._patch_follow_storage()
        manager._patch_placeholder_context()
        event = {
            "user": {"unique_id": "vxelkyyy", "nickname": "志丹", "user_id": "998877"},
            "room_id": "room-follow",
        }
        await backend.process_tiktok_follow(event)
        self.assertEqual(backend.sent, ["say vxelkyyy / 志丹"])
        self.assertIsNone(backend.follow_result)  # The event identity is taken from its stable TikTok user ID.
        stored = manager._read_history("follow", "per_live")
        self.assertIn("998877", stored["users"])
        self.assertEqual(stored["profiles"]["998877"]["username"], "vxelkyyy")
        self.assertEqual(stored["profiles"]["998877"]["display_name"], "志丹")

    async def test_placeholder_replacement_does_not_rewrite_username_inside_handle(self):
        command = event_system.replace_placeholders(
            "say {PlayerName} and {Username}",
            player_name="viewerUsername42",
            username="志丹",
        )
        self.assertEqual(command, "say viewerUsername42 and 志丹")


    async def test_tiktok_client_registers_like_share_follow_and_live_end_listeners(self):
        class LikeEvent: pass
        class ShareEvent: pass
        class FollowEvent: pass
        class LiveEndEvent: pass

        class FakeTikTokClient:
            def __init__(self, *args, **kwargs):
                self.listeners = {}

            def add_listener(self, event_type, callback):
                self.listeners.setdefault(event_type, []).append(callback)
                return self

        fake_tiktok = types.ModuleType("TikTokLive")
        fake_tiktok.TikTokLiveClient = FakeTikTokClient
        fake_events = types.ModuleType("TikTokLive.events")
        fake_events.LikeEvent = LikeEvent
        fake_events.ShareEvent = ShareEvent
        fake_events.FollowEvent = FollowEvent
        fake_events.LiveEndEvent = LiveEndEvent

        self.manager.save_config({
            "like": {"enabled": True, "target": 2, "command": "/say like {PlayerName} {Username}"},
            "follow": {"storage_mode": "per_live"},
            "share": {"enabled": True, "storage_mode": "per_live", "command": "/say share {PlayerName} {Username}"},
        })
        with mock.patch.dict(sys.modules, {"TikTokLive": fake_tiktok, "TikTokLive.events": fake_events}):
            self.manager._patch_tiktok_client()
            client = FakeTikTokClient()
            self.assertEqual(set(client.listeners), {LikeEvent, ShareEvent, FollowEvent, LiveEndEvent})
            like = {"user": {"unique_id": "vxelkyyy", "nickname": "志丹", "user_id": "998"}, "count": 2, "room_id": "room-xyz"}
            await client.listeners[LikeEvent][0](like)
            await client.listeners[ShareEvent][0](like)
            self.assertEqual(self.backend.sent, ["/say like vxelkyyy 志丹", "/say share vxelkyyy 志丹"])
            self.assertIn("room-xyz", self.manager._active_session_id)
            self.assertTrue(self.manager._claim_once("share", "manual", "per_live"))
            await client.listeners[LiveEndEvent][0]({})
            self.assertEqual(self.manager._active_session_id, "")



if __name__ == "__main__":
    unittest.main(verbosity=2)
