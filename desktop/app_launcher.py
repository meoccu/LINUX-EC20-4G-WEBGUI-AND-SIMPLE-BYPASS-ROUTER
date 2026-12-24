"""Native desktop GUI launcher for DJI 4G Assistant (Windows & Linux)."""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402
from desktop.server import app  # noqa: E402


def _pick_port(preferred: int = 17406) -> int:
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    return preferred


def _open_native_window(url: str) -> None:
    # 1. Try pywebview for true embedded native window (WebView2 on Windows, WebKitGTK on Linux)
    try:
        import webview  # type: ignore

        webview.create_window("DJI 4G 助手", url, width=1060, height=740, min_size=(380, 620))
        webview.start()
        return
    except Exception:
        pass

    # 2. Fallback: standalone Chromium / Edge / Chrome app window (no address bar)
    candidates = (
        ["msedge", "chrome", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
        if os.name == "nt"
        else ["chromium", "chromium-browser", "google-chrome"]
    )
    for exe in candidates:
        found = exe if (os.path.isabs(exe) and os.path.exists(exe)) else shutil.which(exe)
        if found:
            subprocess.Popen([found, f"--app={url}", "--window-size=1060,740"])
            break
    else:
        webbrowser.open(url)

    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass


def main() -> None:
    port = int(os.getenv("DJI_PORT", str(_pick_port(17406))))
    url = f"http://127.0.0.1:{port}"
    server_thread = threading.Thread(
        target=lambda: uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning"),
        daemon=True,
    )
    server_thread.start()
    time.sleep(0.8)
    _open_native_window(url)


if __name__ == "__main__":
    main()
