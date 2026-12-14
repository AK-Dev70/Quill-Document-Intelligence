"""Prepare the Windows virtual environment and open a local browser."""

import hashlib
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
WIN = os.name == "nt"
PY = ENV / ("Scripts/python.exe" if WIN else "bin/python")
QWEN = "--qwen" in sys.argv
PORT = int(os.getenv("QUILL_PORT", "8765"))
URL = f"http://127.0.0.1:{PORT}"


def execute(*args):
    subprocess.run([str(PY), *args], check=True, cwd=ROOT)


def prepare():
    if sys.version_info[:2] != (3, 12) or sys.maxsize <= 2**32:
        raise SystemExit("Use 64-bit Python 3.12 for the launcher.")
    if not PY.is_file():
        print("Creating a private Python environment...", flush=True)
        venv.create(ENV, with_pip=True)
    files = ["requirements.txt"]
    if QWEN and WIN:
        files.append("requirements-qwen-windows.txt")
    stamp = ENV / ("qwen.ready" if QWEN else "base.ready")
    signature = hashlib.sha256(
        b"".join((ROOT / f).read_bytes() for f in files)
    ).hexdigest()
    if not stamp.is_file() or stamp.read_text() != signature:
        args = [arg for f in files for arg in ["-r", f]]
        if QWEN and not WIN:
            args.append("llama-cpp-python==0.3.16")
        execute("-m", "pip", "install", "--disable-pip-version-check", *args)
        execute("-m", "pip", "check")
        stamp.write_text(signature)
    execute("-m", "app.models")
    if QWEN:
        execute("-m", "app.local")


def browse():
    for _ in range(120):
        try:
            with urllib.request.urlopen(URL + "/health", timeout=1) as res:
                if res.status == 200:
                    webbrowser.open(URL)
                    return
        except OSError:
            time.sleep(0.5)


if __name__ == "__main__":
    os.chdir(ROOT)
    if "--serve" not in sys.argv:
        prepare()
        if "--install-only" not in sys.argv:
            try:
                execute("launch.py", "--serve", *(["--qwen"] if QWEN else []))
            except KeyboardInterrupt:
                pass
    else:
        if QWEN:
            os.environ["QUILL_LOCAL_QWEN"] = "1"
        import uvicorn

        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", PORT))
            except OSError:
                raise SystemExit(
                    f"Port {PORT} is busy. Close the earlier instance or set QUILL_PORT."
                )
        print(
            f"Open {URL} and keep this window open. Press Ctrl+C to stop.", flush=True
        )
        if not os.getenv("QUILL_NO_BROWSER"):
            threading.Thread(target=browse, daemon=True).start()
        uvicorn.run("app.main:app", host="127.0.0.1", port=PORT, access_log=False)
