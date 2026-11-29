"""Direct launcher for DStretch x ImageJ Studio (auto-port, health wait, browser launch)."""

from __future__ import annotations

import argparse
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
APP_PATH = ROOT / "src" / "app.py"


def find_free_port(preferred: int = 8501, span: int = 20) -> int:
    """Return preferred port if free, otherwise first free port in range."""
    for port in range(preferred, preferred + span):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if sock.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError(f"No free port found in range {preferred}-{preferred + span - 1}")


def wait_for_health(url: str, timeout_sec: float = 25.0) -> bool:
    """Poll Streamlit health endpoint until it responds HTTP 200."""
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.35)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Launch DStretch x ImageJ Studio")
    parser.add_argument("--port", type=int, default=0, help="Explicit port (0 = auto-select starting at 8501)")
    parser.add_argument("--no-browser", action="store_true", help="Do not open web browser automatically")
    args = parser.parse_args()

    port = args.port if args.port > 0 else find_free_port(8501)
    url = f"http://127.0.0.1:{port}"
    health_url = f"{url}/_stcore/health"

    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(APP_PATH),
        "--server.port",
        str(port),
        "--server.address",
        "127.0.0.1",
        "--server.headless",
        "true",
    ]
    print(f"Starting DStretch x ImageJ Studio on {url} ...")
    proc = subprocess.Popen(cmd, cwd=str(ROOT))

    try:
        if wait_for_health(health_url, timeout_sec=25.0):
            print(f"Studio is ready at {url}")
            if not args.no_browser:
                webbrowser.open(url)
        else:
            print("Warning: Server did not report healthy within 25s; check console output.")
        return proc.wait()
    except KeyboardInterrupt:
        print("\nShutting down DStretch x ImageJ Studio...")
        proc.terminate()
        proc.wait(timeout=5)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
