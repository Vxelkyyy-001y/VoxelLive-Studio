"""Local API and project packager for VoxelLive Plugin Studio.

The Studio runs only on 127.0.0.1. It stores projects in the user's profile
and creates a customer Android source ZIP with the factory configuration.
The ZIP is not represented as a compiled APK; GitHub Actions builds the APK.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import shutil
import socket
import threading
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

APP_VERSION = "0.3.3"
HOST = "127.0.0.1"
PORT = 8767


def _slug(value: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")
    return value[:48] or "customer-app"


def _clean_text(value, limit=120):
    text = str(value or "").replace("\x00", "").strip()
    return text[:limit]


def _valid_application_id(value: str) -> str:
    value = str(value or "").strip()
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*){1,5}", value):
        raise ValueError("Application ID harus berupa format paket, contoh com.nama.voxellive.")
    return value


def _default_config(name: str, application_id: str) -> dict:
    return {
        "schema_version": 1,
        "application_name": name,
        "application_id": application_id,
        "version_name": "1.0.0",
        "version_code": 1,
        "factory_configured": True,
        "customer_can_edit": False,
        "plugin_control_url": "",
        "public_overlay_worker_url": "https://voxellive-public-overlay.zyuwafiqillah.workers.dev",
        "minecraft": {"enabled": True, "bind_host": "0.0.0.0", "port": 6464, "lan_only": True, "map_file": ""},
        "events": {
            "gift": {"enabled": True, "rules": []},
            "follow": {"enabled": True, "commands": ""},
            "like": {"enabled": True, "target": 100, "commands": ""},
            "share": {"enabled": True, "commands": ""},
        },
        "gift_catalog": [],
        "gift_icons": {},
        "overlay": {"scope": "voxellive_account", "automatic_after_approval": True, "per_application": False},
        "permissions": {"required": True, "block_revokes_access": True},
        "created_at": int(time.time()),
    }


class StudioStore:
    def __init__(self, root: Path, source_root: Path):
        self.root = root
        self.source_root = source_root
        self.apps_dir = root / "applications"
        self.exports_dir = root / "exports"
        self.settings_path = root / "settings.json"
        self.apps_dir.mkdir(parents=True, exist_ok=True)
        self.exports_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def read_settings(self) -> dict:
        try:
            return json.loads(self.settings_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"plugin_control_url": "", "admin_api_key": ""}

    def save_settings(self, raw: dict) -> dict:
        old = self.read_settings()
        submitted_key = _clean_text(raw.get("admin_api_key", ""), 500)
        merged = {
            "plugin_control_url": _clean_text(raw.get("plugin_control_url", old.get("plugin_control_url", "")), 300).rstrip("/"),
            "admin_api_key": submitted_key or old.get("admin_api_key", ""),
        }
        if merged["plugin_control_url"] and not merged["plugin_control_url"].startswith("https://"):
            raise ValueError("Plugin Control URL harus menggunakan HTTPS.")
        self.settings_path.write_text(json.dumps(merged, indent=2), encoding="utf-8")
        return {"plugin_control_url": merged["plugin_control_url"], "admin_key_configured": bool(merged["admin_api_key"])}

    def list_apps(self) -> list[dict]:
        items = []
        for folder in sorted(self.apps_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            config_path = folder / "application.json"
            if not folder.is_dir() or not config_path.is_file():
                continue
            try:
                cfg = json.loads(config_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            items.append({
                "id": folder.name,
                "name": cfg.get("application_name", folder.name),
                "application_id": cfg.get("application_id", ""),
                "version_name": cfg.get("version_name", "1.0.0"),
                "updated_at": cfg.get("updated_at", cfg.get("created_at", 0)),
                "has_map": bool(cfg.get("minecraft", {}).get("map_file")),
                "source_zip": (self.exports_dir / f"{folder.name}-customer-source.zip").is_file(),
                "icon_url": f"/api/apps/{folder.name}/icon" if (folder / "icon.bin").is_file() else "",
            })
        return items

    def get_app(self, app_id: str) -> dict:
        folder = self._folder(app_id)
        config = json.loads((folder / "application.json").read_text(encoding="utf-8"))
        config["id"] = folder.name
        config["icon_url"] = f"/api/apps/{folder.name}/icon" if (folder / "icon.bin").is_file() else ""
        config["map_attached"] = bool((folder / "customer-map.mcworld").is_file())
        return config

    def _folder(self, app_id: str) -> Path:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,55}", str(app_id or "")):
            raise ValueError("Application ID lokal tidak valid.")
        folder = (self.apps_dir / app_id).resolve()
        if self.apps_dir.resolve() not in folder.parents or not folder.is_dir():
            raise FileNotFoundError("Aplikasi tidak ditemukan.")
        return folder

    def _save_icon(self, folder: Path, data_url: str) -> str:
        if not data_url:
            return ""
        match = re.fullmatch(r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)", data_url)
        if not match:
            raise ValueError("Icon harus PNG, JPG, atau WebP.")
        data = base64.b64decode(match.group(2), validate=True)
        if not data or len(data) > 3_000_000:
            raise ValueError("Ukuran icon maksimal 3 MB.")
        extension = {"png": ".png", "jpeg": ".jpg", "webp": ".webp"}[match.group(1)]
        (folder / "icon.bin").write_bytes(data)
        (folder / "icon.ext").write_text(extension, encoding="ascii")
        return extension

    def create_app(self, raw: dict) -> dict:
        name = _clean_text(raw.get("application_name"), 50)
        if len(name) < 2:
            raise ValueError("Nama aplikasi minimal 2 karakter.")
        default_suffix = _slug(name).replace("-", "")
        if not default_suffix or not default_suffix[0].isalpha():
            default_suffix = "app" + default_suffix
        application_id = _valid_application_id(raw.get("application_id") or f"com.voxellive.customer.{default_suffix}")
        app_id = _slug(name)
        if (self.apps_dir / app_id).exists():
            app_id = f"{app_id}-{uuid.uuid4().hex[:5]}"
        folder = self.apps_dir / app_id
        folder.mkdir(parents=True)
        config = _default_config(name, application_id)
        config["version_name"] = _clean_text(raw.get("version_name") or "1.0.0", 20)
        config["version_code"] = max(1, int(raw.get("version_code") or 1))
        if not raw.get("icon_data_url"):
            shutil.rmtree(folder, ignore_errors=True)
            raise ValueError("Upload Application Icon terlebih dahulu.")
        try:
            self._save_icon(folder, raw.get("icon_data_url", ""))
            (folder / "application.json").write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
            self.build_customer_source(app_id)
            return self.get_app(app_id)
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise

    def update_app(self, app_id: str, raw: dict) -> dict:
        folder = self._folder(app_id)
        current = json.loads((folder / "application.json").read_text(encoding="utf-8"))
        if "application_name" in raw:
            current["application_name"] = _clean_text(raw["application_name"], 50)
        if "application_id" in raw:
            current["application_id"] = _valid_application_id(raw["application_id"])
        if "version_name" in raw:
            current["version_name"] = _clean_text(raw["version_name"], 20)
        if "version_code" in raw:
            current["version_code"] = max(1, int(raw["version_code"]))
        for key in ("events", "gift_catalog", "gift_icons", "minecraft", "overlay", "permissions", "plugin_control_url", "public_overlay_worker_url"):
            if key in raw:
                current[key] = raw[key]
        current["updated_at"] = int(time.time())
        if raw.get("icon_data_url"):
            self._save_icon(folder, raw["icon_data_url"])
        if raw.get("map_data_url"):
            self._save_upload(folder / "customer-map.mcworld", raw["map_data_url"], 100_000_000)
            current.setdefault("minecraft", {})["map_file"] = "customer-map.mcworld"
        if raw.get("remove_map"):
            (folder / "customer-map.mcworld").unlink(missing_ok=True)
            current.setdefault("minecraft", {})["map_file"] = ""
        (folder / "application.json").write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        self.build_customer_source(app_id)
        return self.get_app(app_id)

    @staticmethod
    def _save_upload(path: Path, data_url: str, max_bytes: int):
        match = re.fullmatch(r"data:application/zip;base64,([A-Za-z0-9+/=]+)", data_url)
        if not match:
            raise ValueError("File map harus berupa file ZIP .mcworld.")
        data = base64.b64decode(match.group(1), validate=True)
        if len(data) > max_bytes:
            raise ValueError("Ukuran map maksimal 100 MB.")
        if not data.startswith(b"PK\x03\x04"):
            raise ValueError("File .mcworld tidak terlihat seperti arsip ZIP yang valid.")
        path.write_bytes(data)

    def delete_app(self, app_id: str):
        folder = self._folder(app_id)
        shutil.rmtree(folder)
        (self.exports_dir / f"{app_id}-customer-source.zip").unlink(missing_ok=True)

    def build_customer_source(self, app_id: str) -> Path:
        folder = self._folder(app_id)
        cfg = json.loads((folder / "application.json").read_text(encoding="utf-8"))
        stage = self.exports_dir / f"{app_id}-build"
        if stage.exists():
            shutil.rmtree(stage)
        stage.mkdir(parents=True)
        copy_items = ["app", "build.gradle.kts", "settings.gradle.kts", "gradle.properties", "gradle", "gradlew", "gradlew.bat"]
        for item in copy_items:
            src = self.source_root / item
            if src.is_dir():
                shutil.copytree(src, stage / item, ignore=shutil.ignore_patterns("build", ".gradle", "__pycache__"))
            elif src.is_file():
                shutil.copy2(src, stage / item)
        props = {
            "applicationId": cfg["application_id"],
            "applicationName": cfg["application_name"],
            "versionName": cfg["version_name"],
            "versionCode": cfg["version_code"],
        }
        (stage / "customer.properties.json").write_text(json.dumps(props, ensure_ascii=False, indent=2), encoding="utf-8")
        # Gradle reads this file using UTF-8 Reader, preserving Indonesian/non-ASCII app names.
        def prop(value):
            return str(value).replace("\\", "\\\\").replace("=", "\\=").replace(":", "\\:").replace("\n", " ").replace("\r", " ")
        (stage / "customer.properties").write_text(
            "\n".join(f"{k}={prop(v)}" for k, v in props.items()) + "\n", encoding="utf-8"
        )
        asset_dir = stage / "app" / "src" / "main" / "assets"
        asset_dir.mkdir(parents=True, exist_ok=True)
        factory = dict(cfg)
        studio_settings = self.read_settings()
        factory["plugin_control_url"] = studio_settings.get("plugin_control_url", "")
        factory["factory_mode"] = True
        factory["customer_can_edit"] = False
        factory["icon_file"] = "customer-icon"
        factory["map_file"] = "customer-map.mcworld" if (folder / "customer-map.mcworld").is_file() else ""
        (asset_dir / "factory-config.json").write_text(json.dumps(factory, ensure_ascii=False, indent=2), encoding="utf-8")
        icon_ext_path = folder / "icon.ext"
        if (folder / "icon.bin").is_file():
            extension = icon_ext_path.read_text(encoding="ascii") if icon_ext_path.exists() else ".png"
            icon_dir = stage / "app" / "src" / "main" / "res" / "drawable-nodpi"
            icon_dir.mkdir(parents=True, exist_ok=True)
            (icon_dir / f"ic_customer{extension}").write_bytes((folder / "icon.bin").read_bytes())
            # Keep generated customer icon as the application icon.
            manifest = stage / "app" / "src" / "main" / "AndroidManifest.xml"
            text = manifest.read_text(encoding="utf-8")
            text = text.replace('@drawable/ic_voxellive', '@drawable/ic_customer')
            manifest.write_text(text, encoding="utf-8")
        map_path = folder / "customer-map.mcworld"
        if map_path.is_file():
            map_dest = asset_dir / "customer-map.mcworld"
            shutil.copy2(map_path, map_dest)
        # The map is packaged as an app asset. Runtime import into a Bedrock world is a separate feature and is not claimed here.
        # Include manual GitHub Create File instructions because hidden .github directories are often missed by browser uploads.
        (stage / "CUSTOMER-PACKAGE-README.md").write_text(_customer_readme(cfg), encoding="utf-8")
        (stage / "CUSTOMER-GITHUB-CREATE-FILE.md").write_text(_customer_github_create_file(), encoding="utf-8")
        zip_path = self.exports_dir / f"{app_id}-customer-source.zip"
        zip_path.unlink(missing_ok=True)
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in sorted(stage.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(stage).as_posix())
        shutil.rmtree(stage)
        return zip_path

    def get_export_path(self, app_id: str) -> Path:
        self._folder(app_id)
        path = self.exports_dir / f"{app_id}-customer-source.zip"
        if not path.is_file():
            path = self.build_customer_source(app_id)
        return path

    def proxy_permissions(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        settings = self.read_settings()
        base = settings.get("plugin_control_url", "").rstrip("/")
        key = settings.get("admin_api_key", "")
        if not base or not key:
            return 400, {"ok": False, "message": "Atur Plugin Control URL dan Admin API Key di menu Settings terlebih dahulu."}
        url = base + path
        data = json.dumps(body or {}).encode("utf-8") if method != "GET" else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Admin-Key": key,
            "User-Agent": "VoxelLive-Plugin-Studio/0.3.1",
        })
        try:
            with urllib.request.urlopen(req, timeout=12) as response:
                return response.status, json.loads(response.read(1_000_000).decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try: result = json.loads(exc.read(4000).decode("utf-8"))
            except Exception: result = {"ok": False, "message": f"Plugin Control HTTP {exc.code}"}
            return exc.code, result
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return 502, {"ok": False, "message": f"Plugin Control tidak dapat dihubungi: {type(exc).__name__}"}


def _xml_escape(value: str) -> str:
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;").replace("'", "&apos;")


def _customer_readme(cfg: dict) -> str:
    return f'''# {cfg['application_name']} — Android Customer Source\n\nThis is a factory-configured Android project generated by VoxelLive Plugin Studio.\n\n- Android application ID: `{cfg['application_id']}`\n- Version: `{cfg['version_name']}` (code {cfg['version_code']})\n- Customer configuration: `app/src/main/assets/factory-config.json`\n- Factory mode: customer editing is disabled in the manifest/config package.\n- Minecraft Bedrock WebSocket starts automatically when the customer opens the app; each phone runs its own local listener on port `6464`.\n- The customer dashboard displays the current private LAN WebSocket link and copy buttons for both the link and `/connect ws://...` command. The address refreshes when the network changes.\n- Public Overlay ownership scope: VoxelLive customer login account (not one URL per plugin).\n\n## Build APK on GitHub\n\n1. Create a GitHub repository and upload the extracted project contents to its root.\n2. Use GitHub **Add file → Create new file** and create `.github/workflows/build-customer-apk.yml`.\n3. Copy the workflow content from `GITHUB-CREATE-FILES.md` included in the source template or from the main Plugin Studio repository.\n4. Open **Actions → Build customer APK → Run workflow**.\n\nThis archive is Android source, not an APK. The final APK exists only after the Android workflow completes successfully.\n'''


def _customer_github_create_file() -> str:
    return r'''# GitHub Create File — Customer APK workflow

In the GitHub repository containing this extracted customer source, choose **Add file → Create new file**.

**File name:** `.github/workflows/build-customer-apk.yml`

Paste this complete workflow:

```yaml
name: Build VoxelLive Customer APK

on:
  workflow_dispatch:
  push:
    branches: [main, master]
    paths:
      - 'app/**'
      - '*.gradle.kts'
      - 'customer.properties'
      - '.github/workflows/build-customer-apk.yml'

permissions:
  contents: read

jobs:
  android-apk:
    runs-on: ubuntu-24.04
    timeout-minutes: 75
    steps:
      - name: Checkout
        uses: actions/checkout@v4
      - name: Verify project
        run: |
          test -f settings.gradle.kts
          test -f build.gradle.kts
          test -f app/build.gradle.kts
          test -f customer.properties
          test -f app/src/main/assets/factory-config.json
          test -f app/src/main/assets/voxel_payload/app.imy
      - name: Set up Java 17
        uses: actions/setup-java@v4
        with:
          distribution: temurin
          java-version: '17'
      - name: Set up Python 3.14 for Chaquopy
        uses: actions/setup-python@v5
        with:
          python-version: '3.14'
      - name: Set up Android SDK
        uses: android-actions/setup-android@v4
      - name: Install Android SDK 34
        run: sdkmanager --install "platform-tools" "platforms;android-34" "build-tools;34.0.0"
      - name: Set up Gradle 8.7
        uses: gradle/actions/setup-gradle@v4
        with:
          gradle-version: '8.7'
      - name: Build APK
        run: gradle --no-daemon :app:assembleDebug --stacktrace
      - name: Verify APK
        run: test -s app/build/outputs/apk/debug/app-debug.apk
      - name: Upload APK
        uses: actions/upload-artifact@v4
        with:
          name: VoxelLive-Customer-APK
          path: app/build/outputs/apk/debug/app-debug.apk
          if-no-files-found: error
          retention-days: 14
```

Then click **Commit changes** and run the workflow from **Actions**. The APK will appear as an artifact only if the build succeeds.'''


class Handler(BaseHTTPRequestHandler):
    store: StudioStore | None = None
    web_root: Path | None = None

    def log_message(self, fmt, *args):
        print("[Studio] " + (fmt % args), flush=True)

    def _send(self, status: int, body: bytes, content_type: str, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1:8767")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,PUT,DELETE,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        for key, value in (extra or {}).items(): self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, value: dict):
        self._send(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length < 0 or length > 120_000_000:
            raise ValueError("Ukuran request terlalu besar.")
        raw = self.rfile.read(length) if length else b"{}"
        value = json.loads(raw.decode("utf-8"))
        if not isinstance(value, dict): raise ValueError("JSON harus berupa object.")
        return value

    def do_OPTIONS(self):
        self._send(204, b"", "text/plain")

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path == "/api/health":
                return self._json(200, {"ok": True, "service": "VoxelLive Plugin Studio", "version": APP_VERSION})
            if path == "/api/apps":
                return self._json(200, {"ok": True, "applications": self.store.list_apps()})
            if path.startswith("/api/apps/") and path.endswith("/icon"):
                app_id = path.split("/")[3]
                folder = self.store._folder(app_id)
                data_path = folder / "icon.bin"
                if not data_path.is_file(): return self._json(404, {"ok": False, "message": "Icon belum tersedia."})
                ext = (folder / "icon.ext").read_text(encoding="ascii") if (folder / "icon.ext").is_file() else ".png"
                kind = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}.get(ext, "application/octet-stream")
                return self._send(200, data_path.read_bytes(), kind)
            if path.startswith("/api/apps/") and path.endswith("/download"):
                app_id = path.split("/")[3]
                export = self.store.get_export_path(app_id)
                return self._send(200, export.read_bytes(), "application/zip", {"Content-Disposition": f'attachment; filename="{export.name}"'})
            if path.startswith("/api/apps/"):
                app_id = path.split("/")[3]
                return self._json(200, {"ok": True, "application": self.store.get_app(app_id)})
            if path == "/api/settings":
                current = self.store.read_settings()
                return self._json(200, {"ok": True, "settings": {
                    "plugin_control_url": current.get("plugin_control_url", ""),
                    "admin_key_configured": bool(current.get("admin_api_key")),
                }})
            if path == "/api/permissions":
                status, payload = self.store.proxy_permissions("GET", "/v1/admin/requests")
                return self._json(status, payload)
            if path == "/": path = "/index.html"
            if self.web_root:
                rel = unquote(path.lstrip("/"))
                target = (self.web_root / rel).resolve()
                if self.web_root.resolve() in target.parents and target.is_file():
                    mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                    return self._send(200, target.read_bytes(), mime)
            return self._json(404, {"ok": False, "message": "Rute tidak ditemukan."})
        except FileNotFoundError as exc:
            return self._json(404, {"ok": False, "message": str(exc)})
        except Exception as exc:
            return self._json(400, {"ok": False, "message": str(exc)[:240]})

    def do_POST(self):
        self._dispatch_write()

    def do_PUT(self):
        self._dispatch_write()

    def do_DELETE(self):
        self._dispatch_write()

    def _dispatch_write(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/apps" and self.command == "POST":
                app = self.store.create_app(self._body())
                return self._json(201, {"ok": True, "application": app, "download_url": f"/api/apps/{app['id']}/download", "message": "Project Android pelanggan berhasil dibuat. APK dibangun lewat GitHub Actions."})
            if path.startswith("/api/apps/"):
                app_id = path.split("/")[3]
                if self.command == "PUT":
                    app = self.store.update_app(app_id, self._body())
                    return self._json(200, {"ok": True, "application": app, "download_url": f"/api/apps/{app_id}/download"})
                if self.command == "DELETE":
                    self.store.delete_app(app_id)
                    return self._json(200, {"ok": True})
            if path == "/api/settings" and self.command == "POST":
                return self._json(200, {"ok": True, "settings": self.store.save_settings(self._body())})
            if path.startswith("/api/permissions/") and self.command == "POST":
                tail = path[len("/api/permissions/"):]
                account_id, _, action = tail.partition("/")
                if action not in ("approve", "block"):
                    raise ValueError("Aksi izin tidak dikenal.")
                status, payload = self.store.proxy_permissions("POST", f"/v1/admin/requests/{account_id}/{action}", {})
                return self._json(status, payload)
            return self._json(404, {"ok": False, "message": "Endpoint tidak ditemukan."})
        except FileNotFoundError as exc:
            return self._json(404, {"ok": False, "message": str(exc)})
        except Exception as exc:
            return self._json(400, {"ok": False, "message": str(exc)[:240]})


def app_data_root() -> Path:
    if os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "VoxelLive Plugin Studio"
    return Path.home() / ".voxellive-plugin-studio"


def start_server(source_root: Path, web_root: Path) -> ThreadingHTTPServer:
    store = StudioStore(app_data_root(), source_root)
    Handler.store = store
    Handler.web_root = web_root
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, name="VoxelLiveStudioAPI", daemon=True)
    thread.start()
    return server
