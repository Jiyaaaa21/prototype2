"""
Start the whole CostTwin interface with one command: the API and the React app.

Usage:  python scripts/dev.py        (API on http://127.0.0.1:8000, web app on http://localhost:5173)
Press Ctrl+C once to stop both. Needs Node 18 or newer; the first run also runs `npm install` in web/.
"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"


def commands(python: str = sys.executable, npm: str | None = None) -> dict[str, dict]:
    """What to run, where, for each part. Kept as data so it can be checked without starting anything."""
    npm = npm or ("npm.cmd" if os.name == "nt" else "npm")
    return {
        "api": {"cmd": [python, str(ROOT / "scripts" / "run_api.py")], "cwd": ROOT},
        "install": {"cmd": [npm, "install"], "cwd": WEB},
        "web": {"cmd": [npm, "run", "dev"], "cwd": WEB},
    }


def stop(proc: subprocess.Popen) -> None:
    """Stop a process and what it started (on Windows, npm starts the dev server as a child)."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    else:                                   # each part runs in its own process group, so its children stop with it
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except ProcessLookupError:
            pass


def main() -> int:
    if shutil.which("node") is None or (shutil.which("npm") is None and shutil.which("npm.cmd") is None):
        print("Node.js 18 or newer is needed for the web app. Install it from https://nodejs.org and run this again.")
        return 1
    plan = commands()
    if not (WEB / "node_modules").exists():
        print("First run: installing the web app's packages (a minute or two)...")
        if subprocess.call(plan["install"]["cmd"], cwd=plan["install"]["cwd"]) != 0:
            print("npm install failed; see the messages above.")
            return 1
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))     # stop cleanly when asked to quit
    procs = [subprocess.Popen(plan[k]["cmd"], cwd=plan[k]["cwd"], start_new_session=(os.name != "nt")) for k in ("api", "web")]
    print("\nAPI:      http://127.0.0.1:8000   (the first start prepares the data; the page says when it is ready)")
    print("Web app:  http://localhost:5173\nPress Ctrl+C to stop both.\n")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
        print("One of the two stopped; stopping the other.")
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        for p in procs:
            if p.poll() is None:
                stop(p)
        for p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
