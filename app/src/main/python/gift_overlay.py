"""VoxelLive Gift Icon + public OBS overlay integration.

This module is additive: it does not replace the legacy Gift command pipeline.
It listens to TikTok GiftEvent, matches per-gift display rules, and forwards
presentation events to a separately deployed VoxelLive Cloudflare Worker.
The local settings page is served only by the existing loopback dashboard server.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import secrets
import threading
import urllib.error
import urllib.request
from functools import wraps
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

DEFAULT_WORKER_URL = "https://voxellive-public-overlay.zyuwafiqillah.workers.dev"

DEFAULT_CONFIG = {
    "enabled": False,
    "worker_url": DEFAULT_WORKER_URL,
    "public_id": "",
    "write_token": "",
    "public_url": "",
    "rules": {},
    "preset_rules": {},
    "active_preset_id": "",
}


def _read(obj: Any, *names: str, default=None):
    for name in names:
        if isinstance(obj, dict) and name in obj:
            value = obj[name]
        else:
            try:
                value = getattr(obj, name)
            except Exception:
                continue
        if value is not None:
            return value
    return default


def _clean(value: Any, limit: int = 120) -> str:
    text = str(value or "").replace("\r", " ").replace("\n", " ").replace("\t", " ")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    return re.sub(r"\s+", " ", text).strip()[:limit]


def _normalise_worker_url(value: str) -> str:
    url = str(value or "").strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise ValueError("Worker URL harus berupa alamat HTTPS publik, misalnya https://nama-worker.user.workers.dev")
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("Worker URL cukup sampai domain, tanpa path, query, atau fragment.")
    return url


def _safe_icon_data(value: Any) -> str:
    """Accept only small, self-contained raster image data URLs for uploaded icons."""
    data = str(value or "").strip()
    if len(data) > 100_000:
        return ""
    if not re.fullmatch(r"data:image/(?:png|jpeg|webp);base64,[A-Za-z0-9+/]+={0,2}", data):
        return ""
    return data


def _normalise_rule(raw: Any) -> dict:
    value = raw if isinstance(raw, dict) else {}
    sender_field = str(value.get("sender_field", "handle")).lower()
    if sender_field not in ("handle", "display_name"):
        sender_field = "handle"
    icon_url = _clean(value.get("icon_url", ""), 600)
    if icon_url and not icon_url.startswith("https://"):
        icon_url = ""
    animation = str(value.get("animation", "glow_rotate_pulse")).lower()
    if animation not in ("glow_rotate_pulse", "glow", "pulse", "rotate", "none"):
        animation = "glow_rotate_pulse"
    try:
        duration_ms = max(1500, min(12000, int(value.get("duration_ms", 4500))))
    except (TypeError, ValueError, OverflowError):
        duration_ms = 4500
    return {
        "gift_id": _clean(value.get("gift_id", ""), 40),
        "gift_name": _clean(value.get("gift_name", ""), 80),
        "enabled": bool(value.get("enabled", True)),
        "custom_text": _clean(value.get("custom_text", ""), 80),
        "show_gift_information": bool(value.get("show_gift_information", True)),
        "sender_field": sender_field,
        "icon_url": icon_url,
        "icon_data": _safe_icon_data(value.get("icon_data", "")),
        "animation": animation,
        "duration_ms": duration_ms,
    }


def normalise_config(raw: Any) -> dict:
    src = raw if isinstance(raw, dict) else {}
    rules = {}
    source_rules = src.get("rules", {})
    if isinstance(source_rules, dict):
        for key, value in list(source_rules.items())[:300]:
            safe_key = _clean(key, 100)
            if safe_key:
                rules[safe_key] = _normalise_rule(value)
    preset_rules = {}
    source_preset_rules = src.get("preset_rules", {})
    if isinstance(source_preset_rules, dict):
        for preset_id, preset_map in list(source_preset_rules.items())[:50]:
            safe_preset_id = _clean(preset_id, 100)
            if not safe_preset_id or not isinstance(preset_map, dict):
                continue
            clean_map = {}
            for key, value in list(preset_map.items())[:300]:
                safe_key = _clean(key, 100)
                if safe_key:
                    clean_map[safe_key] = _normalise_rule(value)
            preset_rules[safe_preset_id] = clean_map
    active_preset_id = _clean(src.get("active_preset_id", ""), 100)
    worker_url = _normalise_worker_url(src.get("worker_url") or DEFAULT_WORKER_URL)
    return {
        "enabled": bool(src.get("enabled", False)),
        "worker_url": worker_url,
        "public_id": _clean(src.get("public_id", ""), 100),
        "write_token": _clean(src.get("write_token", ""), 120),
        "public_url": _clean(src.get("public_url", ""), 700),
        "rules": rules,
        "preset_rules": preset_rules,
        "active_preset_id": active_preset_id,
    }


def account_key(server: Any) -> str:
    """Prefer the VoxelLive local user id; fall back to the connected TikTok creator."""
    raw = _read(server, "ACTIVE_USER_ID", "active_user_id", "CURRENT_USER_ID", default="")
    if isinstance(raw, dict):
        raw = _read(raw, "id", "user_id", "username", default="")
    if not raw:
        state = getattr(server, "state", {}) or {}
        raw = _read(state, "tiktok_username", "username", default="default")
    digest = hashlib.sha256(str(raw or "default").strip().lower().encode("utf-8")).hexdigest()[:20]
    return digest


class GiftOverlayManager:
    def __init__(self):
        self.server = None
        self.data_dir: Path | None = None
        self._lock = threading.RLock()
        self._handler_classes: set[int] = set()
        self._registered_clients: set[int] = set()
        self._patched_client = False
        self._active_preset_id = ""

    def bind(self, server: Any, data_dir: str | Path):
        self.server = server
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._patch_tiktok_client()
        self._patch_http_server_factory()

    def _account_dir(self) -> Path:
        path = (self.data_dir or Path("data")) / "gift_overlay" / account_key(self.server)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _config_path(self) -> Path:
        return self._account_dir() / "config.json"

    def get_config(self, include_secret: bool = False) -> dict:
        try:
            raw = json.loads(self._config_path().read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            raw = {}
        config = normalise_config(raw)
        if not include_secret:
            config.pop("write_token", None)
        return config

    def save_config(self, raw: Any) -> dict:
        current = self.get_config(include_secret=True)
        incoming = raw if isinstance(raw, dict) else {}
        merged = dict(current)
        merged.update(incoming)
        config = normalise_config(merged)
        if config["enabled"] and not config["worker_url"]:
            raise ValueError("Masukkan Public Overlay Worker URL terlebih dahulu.")
        self._write_config(config)
        return self.get_config()

    @staticmethod
    def _preset_id(value: Any) -> str:
        preset_id = _clean(value, 100)
        if preset_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", preset_id):
            raise ValueError("Preset ID tidak valid.")
        return preset_id

    def set_active_preset(self, preset_id: Any) -> dict:
        preset_id = self._preset_id(preset_id)
        if not preset_id:
            raise ValueError("Preset ID kosong.")
        config = self.get_config(include_secret=True)
        preset_rules = config.setdefault("preset_rules", {})
        previous_id = self._active_preset_id or config.get("active_preset_id", "")
        if preset_id not in preset_rules:
            source = preset_rules.get(previous_id) if previous_id else None
            if source is None:
                source = config.get("rules", {})
            preset_rules[preset_id] = {
                key: _normalise_rule(value) for key, value in list((source or {}).items())[:300]
            }
        config["active_preset_id"] = preset_id
        self._write_config(config)
        self._active_preset_id = preset_id
        return {"ok": True, "preset_id": preset_id, "rules": self.get_rules(preset_id)}

    def get_rules(self, preset_id: Any = None) -> dict:
        config = self.get_config()
        target = self._preset_id(preset_id or self._active_preset_id or config.get("active_preset_id", ""))
        preset_rules = config.get("preset_rules", {})
        if target and target in preset_rules:
            return preset_rules[target]
        return config.get("rules", {})

    def save_rule(self, raw: Any, preset_id: Any = None) -> dict:
        value = raw if isinstance(raw, dict) else {}
        gift_id = _clean(value.get("gift_id", ""), 40)
        gift_name = _clean(value.get("gift_name", ""), 80)
        if not gift_id and not gift_name:
            raise ValueError("Pilih gift dari Gift Catalog atau isi nama gift.")
        target = self._preset_id(preset_id or value.get("preset_id") or self._active_preset_id)
        key = gift_id or ("name:" + gift_name.casefold())
        config = self.get_config(include_secret=True)
        if target:
            preset_rules = config.setdefault("preset_rules", {})
            if target not in preset_rules:
                preset_rules[target] = dict(config.get("rules", {}))
            rules = preset_rules[target]
        else:
            rules = config.setdefault("rules", {})
        rules[key] = _normalise_rule(value)
        self._write_config(config)
        return self.get_rules(target).get(key, {})

    def remove_rule(self, raw: Any, preset_id: Any = None) -> dict:
        value = raw if isinstance(raw, dict) else {}
        gift_id = _clean(value.get("gift_id", ""), 40)
        gift_name = _clean(value.get("gift_name", ""), 80)
        target = self._preset_id(preset_id or value.get("preset_id") or self._active_preset_id)
        config = self.get_config(include_secret=True)
        if target:
            preset_rules = config.setdefault("preset_rules", {})
            if target not in preset_rules:
                preset_rules[target] = dict(config.get("rules", {}))
            rules = preset_rules[target]
        else:
            rules = config.setdefault("rules", {})
        keys = set()
        if gift_id:
            keys.add(gift_id)
        if gift_name:
            keys.add("name:" + gift_name.casefold())
        for key, rule in list(rules.items()):
            if (gift_id and rule.get("gift_id") == gift_id) or (gift_name and rule.get("gift_name", "").casefold() == gift_name.casefold()):
                keys.add(key)
        for key in keys:
            rules.pop(key, None)
        self._write_config(config)
        return self.get_rules(target)

    def replace_preset_rules(self, preset_id: Any, raw_rules: Any) -> dict:
        target = self._preset_id(preset_id)
        if not target:
            raise ValueError("Preset ID tidak valid untuk memasang Gift Icon.")
        if not isinstance(raw_rules, dict) or len(raw_rules) > 300:
            raise ValueError("Daftar Gift Icon pada preset tidak valid.")
        normalized = {}
        for key, value in raw_rules.items():
            safe_key = _clean(key, 100)
            if safe_key:
                normalized[safe_key] = _normalise_rule(value)
        config = self.get_config(include_secret=True)
        config.setdefault("preset_rules", {})[target] = normalized
        config["active_preset_id"] = target
        self._active_preset_id = target
        self._write_config(config)
        return normalized

    def _runtime_config(self) -> dict:
        config = self.get_config(include_secret=True)
        preset_id = self._active_preset_id or config.get("active_preset_id", "")
        if preset_id:
            preset_map = config.get("preset_rules", {}).get(preset_id)
            if preset_map is not None:
                config["rules"] = preset_map
        return config

    def _write_config(self, config: dict):
        path = self._config_path()
        temp = path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(normalise_config(config), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, path)

    @staticmethod
    def _http_json(url: str, payload: dict, headers: dict | None = None, timeout: float = 8.0) -> dict:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        # Cloudflare applies Browser Integrity Check to workers.dev hostnames.
        # The default Python-urllib User-Agent is blocked with Error 1010, so
        # identify this client explicitly instead of sending the library default.
        request_headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "VoxelLive-PublicOverlay/4.0.1",
        }
        request_headers.update(headers or {})
        request = urllib.request.Request(url, data=body, headers=request_headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                result = json.loads(response.read(128 * 1024).decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read(2048).decode("utf-8", "replace")
            raise RuntimeError(f"Public Overlay server menolak request ({exc.code}): {detail[:180]}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"Tidak dapat menghubungi Public Overlay server: {type(exc).__name__}") from exc
        if not isinstance(result, dict) or not result.get("ok"):
            raise RuntimeError(_clean((result or {}).get("message", "Respons Public Overlay tidak valid."), 180))
        return result

    @staticmethod
    def _http_get_json(url: str, timeout: float = 10.0, max_response_bytes: int = 4 * 1024 * 1024) -> dict:
        request = urllib.request.Request(url, headers={
            "Accept": "application/json",
            "User-Agent": "VoxelLive-PresetShare/4.0.1",
        }, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read(max_response_bytes + 1)
            if len(raw) > max_response_bytes:
                raise RuntimeError("Paket Gift Icon dari preset melebihi batas ukuran 4 MB.")
            result = json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read(2048).decode("utf-8", "replace")
            raise RuntimeError(f"Preset Gift Icon tidak dapat diambil ({exc.code}): {detail[:180]}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"Tidak dapat mengambil Gift Icon preset: {type(exc).__name__}") from exc
        if not isinstance(result, dict) or not result.get("ok"):
            raise RuntimeError(_clean((result or {}).get("message", "Respons preset Gift Icon tidak valid."), 180))
        return result

    def share_preset_attachment(self, share_id: Any, preset_id: Any = None) -> dict:
        share_id = self._preset_id(share_id)
        if not share_id:
            raise ValueError("Share ID tidak valid.")
        config = self.get_config(include_secret=True)
        if not (config.get("public_id") and config.get("write_token") and config.get("public_url")):
            self.ensure_public_url()
            config = self.get_config(include_secret=True)
        target = self._preset_id(preset_id or self._active_preset_id or config.get("active_preset_id", ""))
        rules = self.get_rules(target)
        payload = json.dumps({"version": 1, "rules": rules}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(payload) > 4 * 1024 * 1024:
            raise ValueError("Gift Icon preset melebihi 4 MB. Kurangi jumlah gambar atau ukuran ikonnya.")
        result = self._http_json(
            f"{config['worker_url']}/api/preset-share/{config['public_id']}/{share_id}",
            {"version": 1, "rules": rules},
            headers={"Authorization": "Bearer " + config["write_token"]},
        )
        return {"ok": True, "public_id": config["public_id"], "share_id": share_id,
                "rule_count": len(rules), "message": result.get("message", "Gift Icon tersimpan bersama kode preset.")}

    def import_preset_attachment(self, public_id: Any, share_id: Any, preset_id: Any) -> dict:
        public_id = self._preset_id(public_id)
        share_id = self._preset_id(share_id)
        target = self._preset_id(preset_id)
        if not public_id or not share_id or not target:
            raise ValueError("Informasi kode preset Gift Icon tidak lengkap.")
        config = self.get_config(include_secret=True)
        result = self._http_get_json(
            f"{config['worker_url']}/api/preset-share/{public_id}/{share_id}"
        )
        rules = self.replace_preset_rules(target, result.get("rules", {}))
        return {"ok": True, "rule_count": len(rules), "message": "Gift Icon dan gambarnya berhasil dipulihkan dari preset."}

    def register_public_url(self) -> dict:
        config = self.get_config(include_secret=True)
        if not config["worker_url"]:
            raise ValueError("Masukkan Worker URL HTTPS terlebih dahulu.")
        if config["public_id"] and config["write_token"] and config["public_url"]:
            return {"ok": True, "public_url": config["public_url"], "already_registered": True}
        public_id = secrets.token_urlsafe(24)
        write_token = secrets.token_urlsafe(32)
        result = self._http_json(
            f"{config['worker_url']}/api/register/{public_id}",
            {"write_token": write_token},
        )
        public_url = _clean(result.get("public_url") or f"{config['worker_url']}/o/{public_id}", 700)
        with self._lock:
            config["public_id"] = public_id
            config["write_token"] = write_token
            config["public_url"] = public_url
            path = self._config_path()
            temp = path.with_suffix(".json.tmp")
            temp.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp, path)
        return {"ok": True, "public_url": public_url}

    def ensure_public_url(self) -> dict:
        """Create the account's public OBS URL once and reuse it on later logins.

        The Worker origin is bundled by the VoxelLive publisher, so end users do
        not need to enter infrastructure URLs or open a second settings page.
        The generated write token remains local and is never returned to the UI.
        """
        config = self.get_config(include_secret=True)
        if not config.get("worker_url"):
            config["worker_url"] = DEFAULT_WORKER_URL
        already_registered = bool(config.get("public_id") and config.get("write_token") and config.get("public_url"))
        if not already_registered:
            self.register_public_url()
            config = self.get_config(include_secret=True)
        # Global delivery is enabled; individual Gift Icon rules still control
        # which gifts are displayed.
        config["enabled"] = True
        self._write_config(config)
        return {
            "ok": True,
            "public_url": config["public_url"],
            "already_registered": already_registered,
            "enabled": bool(config["enabled"]),
        }

    def _local_request_authorized(self, handler) -> bool:
        auth = str(handler.headers.get("Authorization", ""))
        if not auth.lower().startswith("bearer "):
            return False
        token = auth[7:].strip()
        validator = getattr(self.server, "validate_local_token", None)
        if not callable(validator):
            return bool(getattr(self.server, "ACTIVE_USER_ID", None))
        try:
            result = validator(token)
        except Exception:
            return False
        if isinstance(result, tuple):
            return bool(result[0])
        return bool(result)

    def _gift_identity(self, event: Any) -> tuple[str, str, Any]:
        gift = _read(event, "gift", "gift_info", default={})
        gift_id = _clean(_read(gift, "id", "gift_id", "giftId", default=_read(event, "gift_id", "giftId", default="")), 40)
        gift_name = _clean(_read(gift, "name", "gift_name", "describe", default=_read(event, "gift_name", "giftName", default="Gift")), 80)
        return gift_id, gift_name, gift

    @staticmethod
    def _image_url(gift: Any, event: Any) -> str:
        image = _read(gift, "image", "icon", "gift_image", default=_read(event, "image", "gift_image", "icon_url", default=None))
        if isinstance(image, str):
            candidate = image
        else:
            urls = _read(image, "url_list", "urlList", "urls", default=[])
            if isinstance(urls, (list, tuple)) and urls:
                candidate = urls[0]
            else:
                candidate = _read(image, "url", "uri", default="")
        candidate = _clean(candidate, 600)
        return candidate if candidate.startswith("https://") else ""

    @staticmethod
    def _amount(event: Any) -> int:
        raw = _read(event, "repeat_count", "repeatCount", "gift_count", "giftCount", "count", "amount", default=1)
        try:
            return max(1, min(1_000_000, int(raw)))
        except (ValueError, TypeError, OverflowError):
            return 1

    @staticmethod
    def _sender(event: Any) -> tuple[str, str]:
        user = _read(event, "user", "author", "user_info", default={})
        handle = _clean(_read(user, "unique_id", "uniqueId", "username", default=""), 50).lstrip("@")
        display = _clean(_read(user, "nickname", "display_name", "displayName", "name", default=""), 80)
        return handle, display

    @staticmethod
    def _rule_for(config: dict, gift_id: str, gift_name: str) -> dict | None:
        rules = config.get("rules", {})
        if gift_id and gift_id in rules:
            return rules[gift_id]
        name_key = "name:" + gift_name.casefold()
        if name_key in rules:
            return rules[name_key]
        for rule in rules.values():
            if gift_id and rule.get("gift_id") == gift_id:
                return rule
            if gift_name and rule.get("gift_name", "").casefold() == gift_name.casefold():
                return rule
        return None

    async def handle_gift(self, event: Any):
        config = self._runtime_config()
        if not config["enabled"]:
            return
        gift_id, gift_name, gift = self._gift_identity(event)
        rule = self._rule_for(config, gift_id, gift_name)
        if not rule or not rule.get("enabled"):
            return
        # Streakable Gifts can send intermediate updates. Only publish the final
        # count so the amount displayed is not repeated or incremented twice.
        streakable = bool(_read(gift, "streakable", "is_streakable", default=False))
        repeat_end = bool(_read(event, "repeat_end", "repeatEnd", default=not streakable))
        if streakable and not repeat_end:
            return
        handle, display = self._sender(event)
        sender_value = display if rule.get("sender_field") == "display_name" else handle
        payload = {
            "kind": "gift",
            "gift_id": gift_id,
            "gift_name": gift_name,
            "amount": self._amount(event),
            "icon_url": rule.get("icon_data") or rule.get("icon_url") or self._image_url(gift, event),
            "custom_text": rule.get("custom_text", ""),
            "show_gift_information": bool(rule.get("show_gift_information", True)),
            "sender": _clean(sender_value, 80),
            "duration_ms": rule.get("duration_ms", 4500),
            "animation": rule.get("animation", "glow_rotate_pulse"),
        }
        await asyncio.to_thread(self._push_event, payload)

    def _push_event(self, payload: dict):
        config = self.get_config(include_secret=True)
        if not config["public_id"] or not config["write_token"]:
            self.register_public_url()
            config = self.get_config(include_secret=True)
        return self._http_json(
            f"{config['worker_url']}/api/push/{config['public_id']}",
            payload,
            headers={"Authorization": "Bearer " + config["write_token"]},
        )

    def send_test_gift(self, raw: Any) -> dict:
        """Publish a simulation event using the selected gift's saved overlay rule."""
        value = raw if isinstance(raw, dict) else {}
        config = self._runtime_config()
        gift_id = _clean(value.get("gift_id", ""), 40)
        gift_name = _clean(value.get("gift_name", ""), 80)
        rule = self._rule_for(config, gift_id, gift_name)
        if not rule or not rule.get("enabled"):
            raise ValueError(
                "Gift Icon untuk gift ini belum aktif. Buka Gift Rules → Edit Gift, lalu aktifkan Enable Gift Icon."
            )
        try:
            amount = max(1, min(1_000_000, int(value.get("amount", 1))))
        except (TypeError, ValueError, OverflowError):
            amount = 1
        sender = _clean(value.get("sender", ""), 80)
        if not sender:
            sender = "Vxelzz" if rule.get("sender_field") == "display_name" else "vxelkyyy"
        supplied_icon = value.get("icon_url", "")
        if isinstance(supplied_icon, str) and supplied_icon.startswith("data:image/"):
            supplied_icon = _safe_icon_data(supplied_icon)
        else:
            supplied_icon = _clean(supplied_icon, 600)
            if supplied_icon and not supplied_icon.startswith("https://"):
                supplied_icon = ""
        event = {
            "kind": "gift",
            "gift_id": gift_id,
            "gift_name": gift_name or rule.get("gift_name", "Gift"),
            "amount": amount,
            "icon_url": rule.get("icon_data") or rule.get("icon_url") or supplied_icon,
            "custom_text": rule.get("custom_text", ""),
            "show_gift_information": bool(rule.get("show_gift_information", True)),
            "sender": sender,
            "duration_ms": rule.get("duration_ms", 4500),
            "animation": rule.get("animation", "glow_rotate_pulse"),
        }
        result = self._push_event(event)
        return {
            "ok": True,
            "message": "Simulasi Gift Icon berhasil dikirim ke Public Overlay.",
            "viewers_notified": int(result.get("viewers_notified", 0) or 0),
            "public_url": self.get_config().get("public_url", ""),
        }

    def _patch_tiktok_client(self):
        try:
            import TikTokLive
            import TikTokLive.events as events
            client_class = TikTokLive.TikTokLiveClient
            gift_event = getattr(events, "GiftEvent", None)
            add_listener = getattr(client_class, "add_listener", None)
            original_init = getattr(client_class, "__init__", None)
            if gift_event is None or not callable(add_listener) or not callable(original_init):
                print("VoxelLive Gift Overlay: TikTok GiftEvent hook belum tersedia.", flush=True)
                return
        except Exception as exc:
            print("VoxelLive Gift Overlay: listener belum siap (%s)." % type(exc).__name__, flush=True)
            return

        manager = self

        def install(client):
            marker = id(client)
            with manager._lock:
                if marker in manager._registered_clients:
                    return
                manager._registered_clients.add(marker)
            async def on_gift(event):
                try:
                    await manager.handle_gift(event)
                except Exception as exc:
                    print("VoxelLive Gift Overlay event error: %s: %s" % (type(exc).__name__, str(exc)[:160]), flush=True)
            try:
                add_listener(client, gift_event, on_gift)
            except Exception as exc:
                with manager._lock:
                    manager._registered_clients.discard(marker)
                print("VoxelLive Gift Overlay: gagal memasang GiftEvent (%s)." % type(exc).__name__, flush=True)

        if not getattr(original_init, "_voxellive_gift_overlay_init_patch", False):
            @wraps(original_init)
            def init_with_gift_overlay(client, *args, **kwargs):
                result = original_init(client, *args, **kwargs)
                install(client)
                return result
            init_with_gift_overlay._voxellive_gift_overlay_init_patch = True
            client_class.__init__ = init_with_gift_overlay
        for value in vars(self.server).values():
            try:
                if isinstance(value, client_class):
                    install(value)
            except Exception:
                pass
        self._patched_client = True

    @staticmethod
    def _json(handler, status: int, value: dict):
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(body)

    def _page(self, handler):
        html = SETTINGS_HTML.encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(html)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(html)

    def _handle_get(self, handler, path: str, query: str = ""):
        if path == "/gift-overlay-settings":
            # Keep the legacy path harmless, but send users back to the single
            # VoxelLive dashboard instead of opening a second settings website.
            handler.send_response(302)
            handler.send_header("Location", "/")
            handler.send_header("Cache-Control", "no-store")
            handler.end_headers()
            return
        if path == "/api/gift-overlay/auto-provision":
            if not self._local_request_authorized(handler):
                self._json(handler, 401, {"ok": False, "message": "Login VoxelLive diperlukan."})
                return
            try:
                self._json(handler, 200, self.ensure_public_url())
            except Exception as exc:
                self._json(handler, 502, {"ok": False, "message": _clean(str(exc), 220) or "Gagal membuat Public Overlay URL."})
            return
        if path == "/api/gift-overlay/config":
            self._json(handler, 200, {"ok": True, "config": self.get_config()})
            return
        if path == "/api/gift-overlay/rules":
            preset_id = parse_qs(query).get("preset_id", [""])[0]
            self._json(handler, 200, {"ok": True, "rules": self.get_rules(preset_id)})
            return
        self._json(handler, 404, {"ok": False, "message": "Endpoint tidak ditemukan."})

    @staticmethod
    def _origin_allowed(handler) -> bool:
        origin = str(handler.headers.get("Origin", "")).strip()
        if not origin:
            return True  # native/local clients may omit Origin
        parsed = urlparse(origin)
        return parsed.scheme in ("http", "https") and parsed.netloc in {
            "127.0.0.1:8766", "localhost:8766"
        }

    def _handle_post(self, handler, path: str):
        if not self._origin_allowed(handler):
            self._json(handler, 403, {"ok": False, "message": "Origin tidak diizinkan."})
            return
        try:
            length = int(handler.headers.get("Content-Length", "0"))
            if length < 0 or length > 140000:
                raise ValueError("Ukuran request tidak valid.")
            raw = handler.rfile.read(length) if length else b"{}"
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Payload harus berupa object JSON.")
            if path == "/api/gift-overlay/config":
                result = self.save_config(payload.get("config", payload))
                self._json(handler, 200, {"ok": True, "config": result})
            elif path == "/api/gift-overlay/active-preset":
                result = self.set_active_preset(payload.get("preset_id", ""))
                self._json(handler, 200, result)
            elif path == "/api/gift-overlay/rules":
                preset_id = payload.get("preset_id", "")
                action = str(payload.get("action", "save")).lower()
                if action == "delete":
                    result = self.remove_rule(payload, preset_id)
                    self._json(handler, 200, {"ok": True, "rules": result})
                elif action == "save":
                    self.save_rule(payload, preset_id)
                    self._json(handler, 200, {"ok": True, "rules": self.get_rules(preset_id)})
                else:
                    raise ValueError("Aksi Gift Icon tidak dikenal.")
            elif path == "/api/gift-overlay/preset-share":
                result = self.share_preset_attachment(payload.get("share_id", ""), payload.get("preset_id", ""))
                self._json(handler, 200, result)
            elif path == "/api/gift-overlay/preset-import":
                result = self.import_preset_attachment(
                    payload.get("public_id", ""), payload.get("share_id", ""), payload.get("preset_id", "")
                )
                self._json(handler, 200, result)
            elif path == "/api/gift-overlay/register":
                result = self.register_public_url()
                self._json(handler, 200, result)
            elif path == "/api/gift-overlay/test":
                result = self.send_test_gift(payload)
                self._json(handler, 200, result)
            else:
                self._json(handler, 404, {"ok": False, "message": "Endpoint tidak ditemukan."})
        except (ValueError, json.JSONDecodeError) as exc:
            self._json(handler, 400, {"ok": False, "message": str(exc)[:180]})
        except Exception as exc:
            self._json(handler, 502, {"ok": False, "message": str(exc)[:220]})

    def _patch_handler_class(self, handler_class):
        marker = id(handler_class)
        if marker in self._handler_classes:
            return
        old_get = handler_class.do_GET
        old_post = handler_class.do_POST
        manager = self

        def do_get(handler):
            parsed = urlparse(handler.path)
            path = parsed.path
            if path in ("/gift-overlay-settings", "/api/gift-overlay/auto-provision", "/api/gift-overlay/config", "/api/gift-overlay/rules"):
                manager._handle_get(handler, path, parsed.query)
                return
            return old_get(handler)

        def do_post(handler):
            path = urlparse(handler.path).path
            if path in ("/api/gift-overlay/config", "/api/gift-overlay/rules", "/api/gift-overlay/register", "/api/gift-overlay/test", "/api/gift-overlay/active-preset", "/api/gift-overlay/preset-share", "/api/gift-overlay/preset-import"):
                manager._handle_post(handler, path)
                return
            return old_post(handler)

        handler_class.do_GET = do_get
        handler_class.do_POST = do_post
        self._handler_classes.add(marker)

    def _patch_http_server_factory(self):
        original = getattr(self.server, "ThreadingHTTPServer", None)
        if not callable(original) or getattr(original, "_voxellive_gift_overlay_factory", False):
            return
        manager = self
        def factory(address, handler_class, *args, **kwargs):
            manager._patch_handler_class(handler_class)
            return original(address, handler_class, *args, **kwargs)
        factory._voxellive_gift_overlay_factory = True
        self.server.ThreadingHTTPServer = factory


SETTINGS_HTML = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>VoxelLive Gift Icon</title>
<style>
:root{color-scheme:dark;--bg:#090b14;--panel:#121727;--line:#29334b;--text:#f4f6ff;--muted:#9ba8c3;--accent:#8b5cf6;--green:#23c98b}*{box-sizing:border-box}body{margin:0;background:radial-gradient(circle at 15% 0,#1b1740 0,transparent 35%),var(--bg);color:var(--text);font:14px Inter,Segoe UI,Arial,sans-serif}.wrap{max-width:920px;margin:32px auto;padding:0 18px}.head{display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap}.brand{font-size:22px;font-weight:800}.sub{color:var(--muted);margin-top:6px}.panel{background:rgba(18,23,39,.96);border:1px solid var(--line);border-radius:16px;padding:20px;margin-top:18px;box-shadow:0 18px 60px #0005}.panel h2{font-size:16px;margin:0 0 14px}.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.field{display:flex;flex-direction:column;gap:7px}.field.full{grid-column:1/-1}label{font-size:12px;color:var(--muted)}input,select{width:100%;background:#0c1120;border:1px solid #303b55;border-radius:9px;color:#fff;padding:11px 12px;outline:none}input:focus,select:focus{border-color:var(--accent)}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.check{display:flex;align-items:center;gap:9px;color:var(--text);margin-top:12px}.check input{width:auto}.btn{border:0;border-radius:9px;background:var(--accent);color:white;padding:11px 15px;font-weight:700;cursor:pointer}.btn.secondary{background:#26314b}.btn.green{background:#157b5b}.url{word-break:break-all;background:#0b1020;border:1px dashed #4c5b7a;padding:12px;border-radius:9px;color:#c9d5ff;margin-top:12px}.rule{border:1px solid var(--line);border-radius:12px;padding:14px;margin-top:12px}.rulehead{display:flex;align-items:center;justify-content:space-between;gap:8px}.rulehead strong{font-size:14px}.muted{color:var(--muted)}.danger{background:#6f2940}.status{min-height:20px;color:#a9b8d8;margin-top:12px}.hidden{display:none}@media(max-width:640px){.grid{grid-template-columns:1fr}.field.full{grid-column:auto}.wrap{margin:18px auto}.panel{padding:15px}}
</style></head><body><div class="wrap"><div class="head"><div><div class="brand">VoxelLive <span style="color:#b49aff">Gift Icon</span></div><div class="sub">Atur Gift Animation dan Public OBS Overlay.</div></div><button class="btn secondary" onclick="location.href='/'">Back to Dashboard</button></div>
<section class="panel"><h2>Public Overlay Connection</h2><div class="grid"><div class="field full"><label>Cloudflare Worker URL (HTTPS)</label><input id="workerUrl" placeholder="https://voxellive-overlay.username.workers.dev"></div></div><label class="check"><input id="enabled" type="checkbox"> Enable Gift Icon Overlay</label><div class="row" style="margin-top:14px"><button class="btn" id="save">Save Settings</button><button class="btn green" id="register">Create / Get Public URL</button><button class="btn secondary" id="test">Send Test Gift</button></div><div class="url" id="publicUrl">Public Overlay URL belum dibuat.</div><div class="status" id="status"></div></section>
<section class="panel"><h2>Per-Gift Display Settings</h2><p class="muted">Pengaturan Gift Icon untuk setiap gift sekarang tersedia langsung di Dashboard → Gift Rules → Add gift / Edit. Worker URL dan Public Overlay URL tetap diatur pada halaman ini.</p></section>
</div><script>
let cfg={enabled:false,worker_url:'',rules:{}};const $=id=>document.getElementById(id);const status=(s)=>$('status').textContent=s;const esc=s=>String(s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(path,body){const opts=body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)};const r=await fetch(path,opts);const j=await r.json();if(!r.ok||!j.ok)throw Error(j.message||('HTTP '+r.status));return j}
function render(){const rules=cfg.rules||{};$('rules').innerHTML=Object.entries(rules).map(([k,v])=>`<div class="rule"><div class="rulehead"><strong>${esc(v.gift_name||k)} ${v.gift_id?'· ID '+esc(v.gift_id):''}</strong><button class="btn danger" data-remove="${esc(k)}">Remove</button></div><div class="muted" style="margin-top:7px">Text: ${esc(v.custom_text||'—')} · Gift Information: ${v.show_gift_information?'ON':'OFF'} · Sender: ${v.sender_field==='display_name'?'Nama tampilan':'Username'}</div><label class="check"><input type="checkbox" data-enabled="${esc(k)}" ${v.enabled?'checked':''}> Enable Gift Icon</label></div>`).join('')||'<div class="muted" style="margin-top:12px">Belum ada Gift Rule.</div>';$('rules').querySelectorAll('[data-remove]').forEach(b=>b.onclick=async()=>{delete cfg.rules[b.dataset.remove];await save();});$('rules').querySelectorAll('[data-enabled]').forEach(b=>b.onchange=async()=>{cfg.rules[b.dataset.enabled].enabled=b.checked;await save();});}
async function load(){try{const j=await api('/api/gift-overlay/config');cfg=j.config||cfg;$('workerUrl').value=cfg.worker_url||'';$('enabled').checked=!!cfg.enabled;$('publicUrl').textContent=cfg.public_url||'Public Overlay URL belum dibuat.';render();}catch(e){status(e.message)}}
async function save(){cfg.worker_url=$('workerUrl').value.trim();cfg.enabled=$('enabled').checked;try{const j=await api('/api/gift-overlay/config',{config:cfg});cfg=j.config;$('publicUrl').textContent=cfg.public_url||'Public Overlay URL belum dibuat.';render();status('Pengaturan tersimpan.')}catch(e){status(e.message);throw e}}
$('save').onclick=()=>save().catch(()=>{});
$('addRule').onclick=async()=>{const name=$('giftName').value.trim(),id=$('giftId').value.trim();if(!name&&!id){status('Isi Gift Name atau Gift ID.');return;}const key=id||('name:'+name.toLowerCase());cfg.rules=cfg.rules||{};cfg.rules[key]={gift_id:id,gift_name:name,enabled:$('ruleEnabled').checked,custom_text:$('customText').value,show_gift_information:$('showInfo').checked,sender_field:$('senderField').value,icon_url:$('iconUrl').value};try{await save();$('giftName').value='';$('giftId').value='';$('customText').value='';$('iconUrl').value='';}catch(e){}};
$('register').onclick=async()=>{try{await save();const j=await api('/api/gift-overlay/register',{});$('publicUrl').textContent=j.public_url;status('Public Overlay URL siap. Tempel URL ini ke OBS → Browser Source.');}catch(e){status(e.message)}};
$('test').onclick=async()=>{try{await save();await api('/api/gift-overlay/test',{});status('Test Gift dikirim.')}catch(e){status(e.message)}};load();
</script></body></html>'''


GIFT_OVERLAY = GiftOverlayManager()
