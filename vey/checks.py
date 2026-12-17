"""Remember the last compatibility-check result of every station (checks.json next to the favourites).

Stored per stream URL - not inside stations.yml, whose format YCast dictates. A failing write never breaks a check:
the result is then simply not remembered.
"""
import json
import logging
import os
import threading
import time

from vey import store

MAX_ENTRIES = 1000
_lock = threading.Lock()


def _path():
    return os.path.join(os.path.dirname(store.config_path()) or ".", "checks.json")


def _load():
    try:
        with open(_path(), "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data):
    path = _path()
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        try:
            os.replace(tmp, path)
        except OSError:  # e.g. the data folder is a single-file bind mount
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
            os.unlink(tmp)
    except OSError as err:
        logging.warning("Cannot remember check results: %s", err)


def record(url, result):
    with _lock:
        data = _load()
        data[url] = {"status": result["status"], "detail": result["detail"], "at": int(time.time())}
        if len(data) > MAX_ENTRIES:  # forget the oldest
            for old in sorted(data, key=lambda u: data[u].get("at", 0))[:len(data) - MAX_ENTRIES]:
                del data[old]
        _save(data)


def snapshot(urls):
    """Remembered results for these URLs, with their age in seconds."""
    now = time.time()
    with _lock:
        data = _load()
    return {url: {"status": data[url]["status"], "detail": data[url]["detail"],
                  "age": max(0, int(now - data[url].get("at", now)))}
            for url in urls if url in data and "status" in data[url]}


def prune(urls):
    """Forget results of streams that are no longer in the favourites."""
    keep = set(urls)
    with _lock:
        data = _load()
        kept = {u: v for u, v in data.items() if u in keep}
        if kept != data:
            _save(kept)
