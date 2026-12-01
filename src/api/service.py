"""
Overview service: computes the payload in the background at start-up, caches it on disk and
reports its state, so the API answers immediately ("preparing") instead of blocking.

The cache is keyed by the sizes and modification times of the data files plus the code
versions. That is fast, but it is not a content hash: replacing a file with different
content of the same size and timestamp would not invalidate it.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from src.data_governance import schema as sc

log = logging.getLogger("biztwin.api")


class NotReady(Exception):
    def __init__(self, state: str, detail: str | None = None):
        super().__init__(state)
        self.state, self.detail = state, detail


def dataset_fingerprint(data_dir: Path, versions: dict[str, str]) -> str:
    """Raises FileNotFoundError naming the first missing Olist file."""
    h = hashlib.sha256()
    for key in sorted(versions):
        h.update(f"{key}={versions[key]};".encode())
    for name, fname in sorted(sc.FILES.items()):
        path = Path(data_dir) / fname
        if not path.exists():
            raise FileNotFoundError(f"Olist file not found: {path}. See the README for where to place the data.")
        st = path.stat()
        h.update(f"{fname}:{st.st_size}:{st.st_mtime_ns};".encode())
    return h.hexdigest()[:16]


class OverviewService:
    def __init__(self, build: Callable[[str], dict], fingerprint: Callable[[], str], cache_path: Path | None = None) -> None:
        self._build, self._fingerprint, self._cache_path = build, fingerprint, cache_path
        self._lock = threading.Lock()
        self._state, self._detail, self._payload = "preparing", None, None
        self._thread: threading.Thread | None = None
        self._done = threading.Event()
        self.computed = 0                       # how many times the payload was actually built (not loaded from cache)

    # ---- state
    def start(self) -> None:
        with self._lock:
            if self._thread is not None:
                return
            self._thread = threading.Thread(target=self._run, name="overview-builder", daemon=True)
            self._thread.start()

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    def status(self) -> dict:
        with self._lock:
            gen = self._payload["meta"]["generated_at"] if self._payload else None
            return {"state": self._state, "detail": self._detail, "generated_at": gen}

    def overview(self) -> dict:
        with self._lock:
            if self._state != "ready":
                raise NotReady(self._state, self._detail)
            return self._payload

    # ---- work
    def _run(self) -> None:
        try:
            fp = self._fingerprint()
            payload = self._load_cache(fp)
            if payload is None:
                log.info("Building the overview (no valid cache)")
                payload = self._build(fp)
                self.computed += 1
                self._save_cache(fp, payload)
            with self._lock:
                self._payload, self._state, self._detail = payload, "ready", None
        except Exception as exc:                # noqa: BLE001 - reported to the client, not hidden
            log.exception("Overview build failed")
            with self._lock:
                self._state, self._detail = "failed", f"{type(exc).__name__}: {exc}"
        finally:
            self._done.set()

    def _load_cache(self, fp: str) -> dict | None:
        if self._cache_path is None or not Path(self._cache_path).exists():
            return None
        try:
            blob = json.loads(Path(self._cache_path).read_text(encoding="utf-8"))
            return blob["payload"] if blob.get("fingerprint") == fp else None
        except Exception:                       # noqa: BLE001 - a corrupt cache is rebuilt, never fatal
            log.warning("Ignoring unreadable cache file %s", self._cache_path)
            return None

    def _save_cache(self, fp: str, payload: dict) -> None:
        if self._cache_path is None:
            return
        try:
            path = Path(self._cache_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"fingerprint": fp, "payload": payload}), encoding="utf-8")
            os.replace(tmp, path)
        except OSError:
            log.warning("Could not write the cache file %s", self._cache_path)
