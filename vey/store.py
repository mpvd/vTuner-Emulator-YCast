"""Read, validate and atomically write the favourites file (stations.yml).

API data model (order = order in the file = order on the receiver):
    [{"name": "Jazz", "stations": [{"name": "Some FM", "url": "http://..."}]}]
"""
import os
import shutil
import threading

import yaml

MAX_CATEGORIES = 100
MAX_STATIONS = 500
MAX_NAME = 100
MAX_URL = 2000

_lock = threading.Lock()


class StoreError(Exception):
    """The favourites file is unreadable or the submitted data is invalid."""

    def __init__(self, errors):
        super().__init__("; ".join(errors))
        self.errors = errors


def config_path():
    return os.environ.get("CONFIG", "/data/stations.yml")


def parse(text):
    """YAML text -> list of categories. Raises StoreError."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as err:
        raise StoreError(["Not valid YAML: %s" % str(err).replace("\n", " ")])
    if data is None:
        return []
    if not isinstance(data, dict):
        raise StoreError(["The file must be a mapping of categories to stations"])
    categories = []
    for cat_name, stations in data.items():
        if stations is None:
            stations = {}
        if not isinstance(stations, dict):
            raise StoreError(["Category '%s' must contain 'station name: url' pairs" % cat_name])
        categories.append({
            "name": str(cat_name),
            "stations": [{"name": str(n), "url": "" if u is None else str(u)} for n, u in stations.items()],
        })
    return categories


def load():
    try:
        with open(config_path(), "r", encoding="utf-8") as handle:
            return parse(handle.read())
    except FileNotFoundError:
        return []
    except OSError as err:
        raise StoreError(["Cannot read favourites file: %s" % err])


def validate(categories):
    """Returns a list of error strings (empty = valid)."""
    errors = []
    if not isinstance(categories, list):
        return ["Expected a list of categories"]
    if len(categories) > MAX_CATEGORIES:
        errors.append("Too many categories (max %d)" % MAX_CATEGORIES)
    total = 0
    seen_categories = set()
    for ci, cat in enumerate(categories):
        if not isinstance(cat, dict) or not isinstance(cat.get("name"), str) \
                or not isinstance(cat.get("stations"), list):
            errors.append("Category #%d has an invalid structure" % (ci + 1))
            continue
        name = cat["name"].strip()
        label = "Category '%s'" % name if name else "Category #%d" % (ci + 1)
        if not name:
            errors.append("%s: name is empty" % label)
        elif len(name) > MAX_NAME:
            errors.append("%s: name is longer than %d characters" % (label, MAX_NAME))
        elif "/" in name:
            errors.append("%s: name must not contain '/'" % label)
        if name.lower() in seen_categories:
            errors.append("%s: name is used twice" % label)
        seen_categories.add(name.lower())
        seen_stations = set()
        for si, station in enumerate(cat["stations"]):
            total += 1
            if not isinstance(station, dict) or not isinstance(station.get("name"), str) \
                    or not isinstance(station.get("url"), str):
                errors.append("%s, station #%d has an invalid structure" % (label, si + 1))
                continue
            sname = station["name"].strip()
            url = station["url"].strip()
            slabel = "%s, station '%s'" % (label, sname) if sname else "%s, station #%d" % (label, si + 1)
            if not sname:
                errors.append("%s: name is empty" % slabel)
            elif len(sname) > MAX_NAME:
                errors.append("%s: name is longer than %d characters" % (slabel, MAX_NAME))
            if sname.lower() in seen_stations:
                errors.append("%s: name is used twice in this category" % slabel)
            seen_stations.add(sname.lower())
            if not (url.startswith("http://") or url.startswith("https://")):
                errors.append("%s: URL must start with http:// or https://" % slabel)
            elif len(url) > MAX_URL:
                errors.append("%s: URL is longer than %d characters" % (slabel, MAX_URL))
    if total > MAX_STATIONS:
        errors.append("Too many stations (max %d)" % MAX_STATIONS)
    return errors


def normalize(categories):
    return [{"name": c["name"].strip(),
             "stations": [{"name": s["name"].strip(), "url": s["url"].strip()} for s in c["stations"]]}
            for c in categories]


def dump(categories):
    data = {c["name"]: {s["name"]: s["url"] for s in c["stations"]} for c in categories}
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=False, width=4096)


def save(categories):
    """Validate and write atomically (keeps one backup). Raises StoreError."""
    errors = validate(categories)
    if errors:
        raise StoreError(errors)
    categories = normalize(categories)
    text = dump(categories)
    path = config_path()
    with _lock:
        try:
            if os.path.exists(path):
                shutil.copy2(path, path + ".bak")
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.replace(tmp, path)
            except OSError:
                # e.g. the file itself is a bind mount - write in place instead
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(text)
                os.unlink(tmp)
        except OSError as err:
            raise StoreError(["Cannot write favourites file: %s" % err])
    # YCast decides once at start whether "My Stations" exists - switch it on after the first save
    try:
        import ycast.server as server
        server.my_stations_enabled = True
    except ImportError:
        pass
    return categories
