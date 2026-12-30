"""VoxelLive Plugin Studio Windows desktop shell.

The app opens a desktop WebView window and runs the local Studio API.
The Android source template is bundled inside the executable under
source-template/ and is resolved defensively for PyInstaller one-file builds.
"""
from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

APP_TITLE = "VoxelLive Plugin Studio"
APP_VERSION = "0.3.3"


def bundle_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS")).resolve()
    return Path(__file__).resolve().parents[1]


def _is_android_template(path: Path) -> bool:
    return (
        (path / "app" / "build.gradle.kts").is_file()
        and (path / "settings.gradle.kts").is_file()
    )


def resolve_android_template(root: Path) -> Path:
    """Find the bundled Android template in both PyInstaller and source layouts."""
    executable_dir = Path(sys.executable).resolve().parent
    candidates = [
        root / "source-template",
        root,
        executable_dir / "source-template",
        executable_dir,
    ]
    checked = []
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in checked:
            continue
        checked.append(candidate)
        if _is_android_template(candidate):
            return candidate

    details = "\\n".join(
        f"- {candidate}: app/build.gradle.kts={((candidate / 'app' / 'build.gradle.kts').is_file())}, "
        f"settings.gradle.kts={(candidate / 'settings.gradle.kts').is_file()}"
        for candidate in checked
    )
    raise FileNotFoundError(
        "Template Android tidak lengkap. File template wajib belum ditemukan. "
        "Lokasi yang diperiksa:\\n" + details
    )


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
            raise FileNotFoundError(
                "Folder dashboard Windows tidak ditemukan di dalam paket aplikasi."
            )

        source_root = resolve_android_template(root)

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
        show_error(
            f"{type(exc).__name__}: {exc}\\n\\n"
            "Pastikan Microsoft Edge WebView2 Runtime tersedia."
        )
        return 1
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    raise SystemExit(main())
