"""VoxelLive Plugin Studio Windows desktop shell.

The app opens a native-feeling desktop WebView window and runs the local Studio
API in a background thread. It does not start a TikTok listener or Minecraft
server on the administrator's Windows PC.
"""
from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

APP_TITLE = "VoxelLive Plugin Studio"
APP_VERSION = "0.3.1"


def bundle_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parents[1]


def show_error(message: str):
    try:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(f"{APP_TITLE} tidak dapat dijalankan", message)
        root.destroy()
    except Exception:
        print(message, file=sys.stderr)


def main() -> int:
    server = None
    try:
        root = bundle_root()
        web_root = root / "windows" / "studio_web"
        if not web_root.is_dir():
            web_root = root / "studio-web"
        if not (web_root / "index.html").is_file():
            raise FileNotFoundError("Folder windows/studio_web tidak ditemukan.")

        if getattr(sys, "frozen", False):
            source_root = root / "source-template"
        else:
            source_root = root
        required = (source_root / "app" / "build.gradle.kts", source_root / "settings.gradle.kts")
        missing = [str(path) for path in required if not path.is_file()]
        if missing:
            raise FileNotFoundError("Template Android tidak lengkap: " + ", ".join(missing))

        from studio_backend import start_server
        server = start_server(source_root, web_root)

        import webview
        webview.create_window(
            title=f"{APP_TITLE} {APP_VERSION}",
            url="http://127.0.0.1:8767/",
            width=1440,
            height=940,
            min_size=(1120, 720),
            resizable=True,
            text_select=True,
            zoomable=True,
            background_color="#f5f6fb",
        )
        webview.start(gui="edgechromium", debug=False)
        return 0
    except Exception as exc:
        show_error(f"{type(exc).__name__}: {exc}\n\nPastikan Microsoft Edge WebView2 Runtime tersedia.")
        return 1
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    raise SystemExit(main())
