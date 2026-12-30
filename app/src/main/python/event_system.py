"""VoxelLive 4 event system: Like/Share commands and per-account Follow/Share history.

The original compiled VoxelLive backend remains the owner of Gift and Follow
command execution. This module adds Like and Share command events, configurable
Follow/Share de-duplication, and the Username placeholder without replacing the
original Gift Catalog, presets, authentication, or Minecraft command pipeline.
"""
from __future__ import annotations

import inspect
import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from functools import wraps
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

DEFAULT_CONFIG = {
    "like": {
        "enabled": False,
        "target": 18,
        "command": "/title @a title {PlayerName} liked!",
    },
    "follow": {"storage_mode": "per_live"},
    "share": {
        "enabled": False,
        "storage_mode": "per_live",
        "command": "/title @a title {PlayerName} shared!",
    },
}


def _read(value: Any, *names: str, default=None):
    for name in names:
        if isinstance(value, dict) and name in value:
            return value[name]
        try:
            result = getattr(value, name)
        except Exception:
            continue
        if result is not None:
            return result
    return default


def _clean_text(value: Any, limit: int = 80) -> str:
    text = str(value or "")
    text = text.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def _safe_filename(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "default")).strip("._-")
    return (value or "default")[:64]


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(temporary), str(path))


def _valid_mode(value: Any, default: str) -> str:
    mode = str(value or "").strip().lower()
    return mode if mode in ("per_live", "permanent") else default


def _normalise_config(raw: Any) -> dict:
    source = raw if isinstance(raw, dict) else {}
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))

    like = source.get("like") if isinstance(source.get("like"), dict) else {}
    cfg["like"]["enabled"] = bool(like.get("enabled", False))
    try:
        cfg["like"]["target"] = max(1, min(1_000_000, int(like.get("target", 18))))
    except (TypeError, ValueError, OverflowError):
        cfg["like"]["target"] = 18
    cfg["like"]["command"] = str(like.get("command", ""))[:5000]

    follow = source.get("follow") if isinstance(source.get("follow"), dict) else {}
    cfg["follow"]["storage_mode"] = _valid_mode(follow.get("storage_mode"), "per_live")

    share = source.get("share") if isinstance(source.get("share"), dict) else {}
    cfg["share"]["enabled"] = bool(share.get("enabled", False))
    cfg["share"]["storage_mode"] = _valid_mode(share.get("storage_mode"), "per_live")
    cfg["share"]["command"] = str(share.get("command", ""))[:5000]
    return cfg


def _command_lines(value: Any) -> list[str]:
    lines = [line.strip() for line in str(value or "").replace("\r", "").split("\n") if line.strip()]
    if len(lines) > 10:
        raise ValueError("Maksimal 10 command, satu command per baris.")
    for line in lines:
        if len(line) > 500:
            raise ValueError("Setiap command maksimal 500 karakter.")
        if any(ord(ch) < 32 for ch in line):
            raise ValueError("Command mengandung karakter kontrol yang tidak valid.")
    return lines


def _user_fields(event: Any) -> tuple[str, str, str]:
    user = _read(event, "user", "author", "user_info", default={})
    handle = _clean_text(_read(user, "unique_id", "uniqueId", "username", default=""), 50).lstrip("@")
    display = _clean_text(_read(user, "nickname", "display_name", "displayName", "name", default=""), 80)
    stable_id = _clean_text(_read(user, "user_id", "id", "sec_uid", default="") or handle, 100)
    return handle, display, stable_id


def _event_room_id(event: Any) -> str:
    common = _read(event, "common", default={})
    return str(_read(event, "room_id", "roomId", default=_read(common, "room_id", "roomId", default="")) or "").strip()


def replace_placeholders(command: str, player_name: str = "", username: str = "", name_gift: str = "", amount_gift: Any = "1") -> str:
    """Expand placeholders once, without rewriting placeholder-like text inside user values."""
    values = {
        "PlayerName": _clean_text(player_name, 50).replace("\\", "\\\\").replace('"', '\\"'),
        "Username": _clean_text(username, 80).replace("\\", "\\\\").replace('"', '\\"'),
        "NameGift": _clean_text(name_gift, 50).replace("\\", "\\\\").replace('"', '\\"'),
        "AmountGift": str(amount_gift if amount_gift is not None else "1"),
    }
    text = str(command or "")
    # Protect a PlayerName that may already have been expanded by the legacy Gift
    # helper before this final sender hook runs.
    handle = values["PlayerName"]
    marker = "\x00VOXELLIVE_PLAYER_HANDLE\x00"
    if handle:
        text = text.replace(handle, marker)
    pattern = re.compile(r"\{(PlayerName|Username|NameGift|AmountGift)\}|(PlayerName|Username|NameGift|AmountGift)")
    text = pattern.sub(lambda match: values[match.group(1) or match.group(2)], text)
    return text.replace(marker, handle)


class EventSystem:
    def __init__(self):
        self.backend = None
        self.data_dir: Path | None = None
        self.config_path: Path | None = None
        self._config = json.loads(json.dumps(DEFAULT_CONFIG))
        self._lock = threading.RLock()
        self._patched = False
        self._registered_clients: set[int] = set()
        self._handler_classes: set[int] = set()
        self._like_counts: dict[str, int] = {}
        self._active_room_id = ""
        self._active_session_id = ""
        self._loaded_account = ""
        self._event_counts = {"like": 0, "share": 0, "follow": 0, "like_commands": 0, "share_commands": 0}
        self._context = None

    def bind(self, backend, data_dir: str | Path):
        self.backend = backend
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = self.data_dir / "event_system.json"
        self._load_config()
        self._loaded_account = self._creator_account()
        self._restore_active_session()
        self._patch_placeholder_context()
        self._patch_follow_storage()
        self._patch_tiktok_client()
        self._patch_http_server_factory()

    def _load_config(self):
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            raw = {}
        self._config = _normalise_config(raw)
        self._save_config()

    def _save_config(self):
        if self.config_path:
            with self._lock:
                payload = json.loads(json.dumps(self._config))
            _atomic_json(self.config_path, payload)

    def get_config(self) -> dict:
        with self._lock:
            return json.loads(json.dumps(self._config))

    def save_config(self, raw: Any) -> dict:
        config = _normalise_config(raw)
        _command_lines(config["like"]["command"])
        _command_lines(config["share"]["command"])
        with self._lock:
            self._config = config
        self._save_config()
        return self.get_config()

    def _creator_account(self) -> str:
        state = getattr(self.backend, "state", {}) or {}
        handle = _read(state, "tiktok_username", "username", default="")
        if not handle:
            handle = _read(self.backend, "tiktok_username", "username", default="default")
        return _safe_filename(str(handle or "default").lstrip("@").lower())

    def _account_dir(self) -> Path:
        path = self.data_dir / "accounts" / self._creator_account()
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _ensure_account_context(self) -> None:
        """Switch in-memory session state when the connected creator account changes."""
        current = self._creator_account()
        if current == self._loaded_account:
            return
        with self._lock:
            if current == self._loaded_account:
                return
            self._active_room_id = ""
            self._active_session_id = ""
            self._like_counts.clear()
            self._loaded_account = current
        self._restore_active_session()

    def _history_path(self, kind: str, mode: str) -> Path:
        filename = f"{kind}_{'permanent' if mode == 'permanent' else 'per_live'}.json"
        return self._account_dir() / filename

    def _read_history(self, kind: str, mode: str) -> dict:
        path = self._history_path(kind, mode)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError, TypeError):
            return {}

    def _write_history(self, kind: str, mode: str, data: dict) -> None:
        _atomic_json(self._history_path(kind, mode), data)

    def _restore_active_session(self):
        path = self._account_dir() / "active_live_session.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            self._active_session_id = str(value.get("session_id", "") or "")
            self._active_room_id = str(value.get("room_id", "") or "")
        except (OSError, ValueError, TypeError):
            self._active_session_id = ""
            self._active_room_id = ""
        if self._active_session_id:
            self._load_like_counts()

    def _ensure_session(self, room_id: str = "") -> str:
        self._ensure_account_context()
        changed_live = False
        with self._lock:
            if room_id and self._active_room_id and room_id != self._active_room_id:
                self._active_session_id = ""
                self._like_counts.clear()
                changed_live = True
            if room_id:
                self._active_room_id = room_id
            if not self._active_session_id:
                self._active_session_id = room_id or uuid.uuid4().hex
            elif room_id:
                self._active_session_id = room_id
            session_id = self._active_session_id
            active = {"session_id": session_id, "room_id": self._active_room_id}
        if changed_live:
            for kind in ("follow", "share"):
                self._write_history(kind, "per_live", {"session_id": session_id, "users": [], "profiles": {}})
        _atomic_json(self._account_dir() / "active_live_session.json", active)
        return session_id

    def _load_like_counts(self):
        data = self._read_history("like_counts", "per_live")
        if str(data.get("session_id", "")) == self._active_session_id:
            raw = data.get("users", {})
            self._like_counts = {str(k): max(0, int(v)) for k, v in raw.items() if str(v).isdigit()}

    def _save_like_counts(self):
        self._write_history("like_counts", "per_live", {
            "session_id": self._active_session_id,
            "users": dict(self._like_counts),
        })

    def _claim_once(self, kind: str, user_key: str, mode: str, profile: dict | None = None) -> bool:
        self._ensure_account_context()
        user_key = str(user_key or "").strip()
        if not user_key:
            return False
        with self._lock:
            if mode == "permanent":
                history = self._read_history(kind, "permanent")
                users = set(str(item) for item in history.get("users", []))
                if user_key in users:
                    return False
                users.add(user_key)
                profiles = dict(history.get("profiles", {}))
                if profile:
                    profiles[user_key] = profile
                self._write_history(kind, "permanent", {"users": sorted(users), "profiles": profiles})
                return True
            session_id = self._ensure_session()
            history = self._read_history(kind, "per_live")
            active = history if history.get("session_id") == session_id else {"users": [], "profiles": {}}
            users = set(str(item) for item in active.get("users", []))
            if user_key in users:
                return False
            users.add(user_key)
            profiles = dict(active.get("profiles", {}))
            if profile:
                profiles[user_key] = profile
            self._write_history(kind, "per_live", {"session_id": session_id, "users": sorted(users), "profiles": profiles})
            return True

    def claim_follow_once(self, user_key: Any, handle: str = "", display_name: str = "") -> bool:
        config = self.get_config()
        mode = config["follow"]["storage_mode"]
        profile = {"username": _clean_text(handle, 50), "display_name": _clean_text(display_name, 80)}
        return self._claim_once("follow", str(user_key or ""), mode, profile)

    def _patch_follow_storage(self):
        original = getattr(self.backend, "claim_follow_once", None)
        if not callable(original) or getattr(original, "_voxellive_event_system_patch", False):
            return
        manager = self

        @wraps(original)
        def claim_follow_once_patched(*args, **kwargs):
            try:
                handle, display, stable_id = manager._context.get()
            except Exception:
                handle, display, stable_id = "", "", ""
            candidate = stable_id or kwargs.get("user_id") or kwargs.get("username")
            if not candidate:
                candidate = next((item for item in args if isinstance(item, (str, int)) and str(item).strip()), "")
            if not candidate:
                return original(*args, **kwargs)
            return manager.claim_follow_once(candidate, handle, display)

        claim_follow_once_patched._voxellive_event_system_patch = True
        claim_follow_once_patched._voxellive_original = original
        self.backend.claim_follow_once = claim_follow_once_patched

    def _find_event(self, args, kwargs):
        for value in list(args) + list(kwargs.values()):
            if value is None:
                continue
            user = _read(value, "user", "author", "user_info", default=None)
            if user is not None:
                return value
        return None

    def _patch_placeholder_context(self):
        import contextvars
        manager = self
        self._context = contextvars.ContextVar("voxellive_event_user", default=("", "", ""))

        for function_name in ("process_tiktok_gift", "process_tiktok_follow"):
            original = getattr(self.backend, function_name, None)
            if not callable(original) or getattr(original, "_voxellive_user_context_patch", False):
                continue

            def wrap_event_function(function, name):
                if inspect.iscoroutinefunction(function):
                    @wraps(function)
                    async def async_wrapper(*args, **kwargs):
                        event = manager._find_event(args, kwargs)
                        handle, display, stable_id = _user_fields(event) if event is not None else ("", "", "")
                        if name == "process_tiktok_follow" and event is not None:
                            manager.observe_room(event)
                        token = manager._context.set((handle, display, stable_id))
                        try:
                            return await function(*args, **kwargs)
                        finally:
                            manager._context.reset(token)
                    async_wrapper._voxellive_user_context_patch = True
                    return async_wrapper

                @wraps(function)
                def sync_wrapper(*args, **kwargs):
                    event = manager._find_event(args, kwargs)
                    handle, display, stable_id = _user_fields(event) if event is not None else ("", "", "")
                    if name == "process_tiktok_follow" and event is not None:
                        manager.observe_room(event)
                    token = manager._context.set((handle, display, stable_id))
                    try:
                        result = function(*args, **kwargs)
                    except BaseException:
                        manager._context.reset(token)
                        raise
                    if inspect.isawaitable(result):
                        async def wait_result():
                            async_token = manager._context.set((handle, display, stable_id))
                            try:
                                return await result
                            finally:
                                manager._context.reset(async_token)
                        manager._context.reset(token)
                        return wait_result()
                    manager._context.reset(token)
                    return result
                sync_wrapper._voxellive_user_context_patch = True
                return sync_wrapper

            setattr(self.backend, function_name, wrap_event_function(original, function_name))

        # Catch any remaining placeholders on the final Minecraft sender call.
        for sender_name in ("send_minecraft_command_async", "send_minecraft_command"):
            original_sender = getattr(self.backend, sender_name, None)
            if not callable(original_sender) or getattr(original_sender, "_voxellive_event_placeholder_patch", False):
                continue
            if inspect.iscoroutinefunction(original_sender):
                @wraps(original_sender)
                async def async_sender(command, *args, __original=original_sender, **kwargs):
                    handle, display, _stable = manager._context.get()
                    command = replace_placeholders(str(command), handle, display)
                    return await __original(command, *args, **kwargs)
                async_sender._voxellive_event_placeholder_patch = True
                setattr(self.backend, sender_name, async_sender)
            else:
                @wraps(original_sender)
                def sync_sender(command, *args, __original=original_sender, **kwargs):
                    handle, display, _stable = manager._context.get()
                    command = replace_placeholders(str(command), handle, display)
                    return __original(command, *args, **kwargs)
                sync_sender._voxellive_event_placeholder_patch = True
                setattr(self.backend, sender_name, sync_sender)

    @staticmethod
    def _replace_in_result(value, key: str, replacement: str):
        if isinstance(value, str):
            return value.replace("{Username}", replacement).replace("Username", replacement) if key == "Username" else value
        if isinstance(value, list):
            return [EventSystem._replace_in_result(item, key, replacement) for item in value]
        if isinstance(value, tuple):
            return tuple(EventSystem._replace_in_result(item, key, replacement) for item in value)
        return value

    def _patch_tiktok_client(self):
        if self._patched:
            return
        try:
            import TikTokLive
            import TikTokLive.events as events
            client_class = TikTokLive.TikTokLiveClient
            like_event = getattr(events, "LikeEvent", None)
            share_event = getattr(events, "ShareEvent", None)
            follow_event = getattr(events, "FollowEvent", None)
            live_end_event = getattr(events, "LiveEndEvent", None)
            original_add = getattr(client_class, "add_listener", None)
            original_init = getattr(client_class, "__init__", None)
            if not callable(original_add) or not callable(original_init):
                raise RuntimeError("TikTokLiveClient.add_listener / __init__ tidak tersedia")
        except Exception as exc:
            print("VoxelLive Event System: listener belum tersedia: %s" % type(exc).__name__, flush=True)
            return

        manager = self
        event_map = {
            "like": like_event,
            "share": share_event,
            "follow": follow_event,
            "liveend": live_end_event,
        }

        def install(client):
            client_id = id(client)
            with manager._lock:
                if client_id in manager._registered_clients:
                    return
                manager._registered_clients.add(client_id)
            for kind, event_class in event_map.items():
                if event_class is None:
                    continue
                async def callback(event, event_kind=kind):
                    if event_kind == "liveend":
                        manager.on_live_end()
                    elif event_kind == "follow":
                        manager.observe_room(event)
                    elif event_kind in ("like", "share"):
                        await manager.handle_event(event_kind, event)
                try:
                    original_add(client, event_class, callback)
                except Exception as exc:
                    print("VoxelLive Event System: gagal memasang %s: %s" % (kind, type(exc).__name__), flush=True)

        if not getattr(original_init, "_voxellive_event_system_init_patch", False):
            @wraps(original_init)
            def init_with_event_system(client, *args, **kwargs):
                result = original_init(client, *args, **kwargs)
                install(client)
                return result
            init_with_event_system._voxellive_event_system_init_patch = True
            client_class.__init__ = init_with_event_system
        for value in vars(self.backend).values():
            try:
                if isinstance(value, client_class):
                    install(value)
            except Exception:
                pass
        self._patched = True
        print("VoxelLive Event System: Like/Share/Follow session listeners ready", flush=True)

    def observe_room(self, event: Any):
        room_id = _event_room_id(event)
        if room_id:
            self._ensure_session(room_id)

    def on_live_end(self):
        self._ensure_account_context()
        with self._lock:
            self._active_session_id = ""
            self._active_room_id = ""
            self._like_counts.clear()
        # Per-LIVE history is truly cleared at the end of a LIVE. Permanent files remain.
        for kind in ("follow", "share"):
            self._write_history(kind, "per_live", {"session_id": "", "users": [], "profiles": {}})
        self._save_like_counts()
        _atomic_json(self._account_dir() / "active_live_session.json", {"session_id": "", "room_id": ""})

    async def _send_commands(self, commands: list[str], handle: str, display: str, kind: str, repeats: int = 1):
        state = getattr(self.backend, "state", {}) or {}
        if not bool(_read(state, "minecraft_connected", default=False)):
            return 0
        sender = getattr(self.backend, "send_minecraft_command_async", None)
        if not callable(sender):
            sender = getattr(self.backend, "send_minecraft_command", None)
        if not callable(sender):
            return 0
        sent = 0
        for _ in range(max(1, min(100, int(repeats)))):
            for template in commands:
                command = replace_placeholders(template, handle, display)
                try:
                    result = sender(command)
                    if inspect.isawaitable(result):
                        result = await result
                    if result is False or (isinstance(result, dict) and result.get("ok") is False):
                        continue
                    sent += 1
                except Exception as exc:
                    print("VoxelLive Event System %s command failed: %s" % (kind, type(exc).__name__), flush=True)
        return sent

    async def handle_event(self, kind: str, event: Any):
        self.observe_room(event)
        handle, display, stable_id = _user_fields(event)
        user_key = stable_id or handle
        if not user_key:
            return
        config = self.get_config()
        if kind == "like":
            rule = config["like"]
            if not rule["enabled"]:
                return
            try:
                commands = _command_lines(rule["command"])
            except ValueError as exc:
                print("VoxelLive Event System Like config invalid: %s" % exc, flush=True)
                return
            if not commands:
                return
            try:
                delta = max(1, min(1_000_000, int(_read(event, "count", "like_count", "likeCount", default=1))))
            except (TypeError, ValueError, OverflowError):
                delta = 1
            session_id = self._ensure_session(_event_room_id(event))
            target = int(rule["target"])
            with self._lock:
                previous = self._like_counts.get(user_key, 0)
                current = previous + delta
                fire_count = (current // target) - (previous // target)
                self._like_counts[user_key] = current
                # Keep the full total so any remainder carries into the next Like event.
                self._save_like_counts()
                self._event_counts["like"] += delta
            if fire_count:
                sent = await self._send_commands(commands, handle, display, "like", fire_count)
                with self._lock:
                    self._event_counts["like_commands"] += fire_count if sent else 0
        elif kind == "share":
            rule = config["share"]
            if not rule["enabled"]:
                return
            try:
                commands = _command_lines(rule["command"])
            except ValueError as exc:
                print("VoxelLive Event System Share config invalid: %s" % exc, flush=True)
                return
            if not commands:
                return
            mode = rule["storage_mode"]
            profile = {"username": handle, "display_name": display}
            if not self._claim_once("share", user_key, mode, profile):
                return
            sent = await self._send_commands(commands, handle, display, "share")
            with self._lock:
                self._event_counts["share"] += 1
                if sent:
                    self._event_counts["share_commands"] += 1

    def _history_snapshot(self):
        self._ensure_account_context()
        result = {}
        for kind in ("follow", "share"):
            for mode in ("per_live", "permanent"):
                data = self._read_history(kind, mode)
                count = len(data.get("users", []))
                result[f"{kind}_{mode}"] = count
        return result

    def clear_history(self, kind: str):
        self._ensure_account_context()
        if kind not in ("follow", "share"):
            raise ValueError("Jenis riwayat tidak valid.")
        for mode in ("per_live", "permanent"):
            path = self._history_path(kind, mode)
            try:
                path.unlink()
            except FileNotFoundError:
                pass
        return self._history_snapshot()

    def snapshot(self):
        self._ensure_account_context()
        state = getattr(self.backend, "state", {}) or {}
        return {
            "ok": True,
            "ready": bool(self.backend is not None and self._patched),
            "tiktok_connected": str(_read(state, "tiktok_status", default="disconnected")) == "connected",
            "minecraft_connected": bool(_read(state, "minecraft_connected", default=False)),
            "config": self.get_config(),
            "history": self._history_snapshot(),
            "counters": dict(self._event_counts),
            "account": self._creator_account(),
        }

    def _authorized(self, handler) -> bool:
        auth = str(handler.headers.get("Authorization", ""))
        if not auth.lower().startswith("bearer "):
            return False
        token = auth[7:].strip()
        validator = getattr(self.backend, "validate_local_token", None)
        if not callable(validator):
            return bool(getattr(self.backend, "ACTIVE_USER_ID", None))
        try:
            result = validator(token)
        except Exception:
            return False
        return bool(result[0] if isinstance(result, tuple) else result)

    def _reply(self, handler, status: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(body)

    def _handle_get(self, handler, path: str):
        if not self._authorized(handler):
            self._reply(handler, 401, {"ok": False, "message": "Login diperlukan."})
            return
        if path == "/api/event-system/config":
            self._reply(handler, 200, {"ok": True, "ready": bool(self.backend is not None and self._patched), "config": self.get_config(), "history": self._history_snapshot(), "account": self._creator_account()})
        elif path == "/api/event-system/status":
            self._reply(handler, 200, self.snapshot())
        else:
            self._reply(handler, 404, {"ok": False, "message": "Endpoint tidak ditemukan."})

    def _handle_post(self, handler, path: str):
        if not self._authorized(handler):
            self._reply(handler, 401, {"ok": False, "message": "Login diperlukan."})
            return
        try:
            length = int(handler.headers.get("Content-Length", "0"))
            if length < 0 or length > 12000:
                raise ValueError("Ukuran request tidak valid.")
            payload = json.loads(handler.rfile.read(length).decode("utf-8")) if length else {}
            if not isinstance(payload, dict):
                raise ValueError("Payload harus berupa objek JSON.")
            if path == "/api/event-system/config":
                saved = self.save_config(payload.get("config", payload))
                self._reply(handler, 200, {"ok": True, "ready": bool(self.backend is not None and self._patched), "config": saved, "history": self._history_snapshot(), "account": self._creator_account()})
            elif path == "/api/event-system/history/clear":
                kind = str(payload.get("type", ""))
                history = self.clear_history(kind)
                self._reply(handler, 200, {"ok": True, "history": history, "message": f"Riwayat {kind.title()} berhasil dihapus."})
            else:
                self._reply(handler, 404, {"ok": False, "message": "Endpoint tidak ditemukan."})
        except ValueError as exc:
            self._reply(handler, 400, {"ok": False, "message": str(exc)})
        except Exception as exc:
            self._reply(handler, 500, {"ok": False, "message": "Event System error: " + type(exc).__name__})

    def _patch_http_server_factory(self):
        original_factory = getattr(self.backend, "ThreadingHTTPServer", None)
        if not callable(original_factory) or getattr(original_factory, "_voxellive_event_system_factory", False):
            return
        manager = self

        def patched_factory(server_address, handler_class, *args, **kwargs):
            marker = id(handler_class)
            if marker not in manager._handler_classes:
                original_get = handler_class.do_GET
                original_post = handler_class.do_POST

                def do_get(handler):
                    path = urlparse(handler.path).path
                    if path in ("/api/event-system/config", "/api/event-system/status"):
                        manager._handle_get(handler, path)
                        return
                    return original_get(handler)

                def do_post(handler):
                    path = urlparse(handler.path).path
                    if path in ("/api/event-system/config", "/api/event-system/history/clear"):
                        manager._handle_post(handler, path)
                        return
                    return original_post(handler)

                handler_class.do_GET = do_get
                handler_class.do_POST = do_post
                manager._handler_classes.add(marker)
            return original_factory(server_address, handler_class, *args, **kwargs)

        patched_factory._voxellive_event_system_factory = True
        self.backend.ThreadingHTTPServer = patched_factory


EVENT_SYSTEM = EventSystem()
