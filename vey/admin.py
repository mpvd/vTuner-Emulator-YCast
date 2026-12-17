"""Web editor for the favourites: page + JSON API under /admin."""
import hmac
import http.client
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import requests
from flask import Blueprint, Response, abort, jsonify, request, send_from_directory

from vey import __version__, auth, checks, store

bp = Blueprint("vey_admin", __name__, url_prefix="/admin", static_folder="static", static_url_path="/static")

CHECK_TIMEOUT = 8
CHECK_READ_BYTES = 4096
PLAYLIST_TYPES = ("audio/x-mpegurl", "audio/mpegurl", "application/vnd.apple.mpegurl",
                  "application/x-mpegurl", "audio/x-scpls", "application/pls+xml")
RADIO_BROWSER = "http://all.api.radio-browser.info/json/stations/search"
USER_AGENT = "vTuner-Emulator-YCast/" + __version__


@bp.before_request
def guard():
    if auth.is_protected():
        creds = request.authorization
        ok = creds is not None and hmac.compare_digest((creds.username or "").encode(), auth.USERNAME.encode()) \
            and auth.verify(creds.password or "")
        if not ok:
            if creds is not None:
                time.sleep(0.3)  # slows down guessing
            return Response("Login required (user: %s). Forgot the password? Delete admin.json in the data folder "
                            "(or set ADMIN_PASSWORD in the .env file)." % auth.USERNAME,
                            401, {"WWW-Authenticate": 'Basic realm="vTuner-Emulator-YCast"'})
    # CSRF protection: every API call (except the plain download) must carry a custom header,
    # which a foreign web page cannot send without our consent.
    if request.path.startswith("/admin/api/") and request.path != "/admin/api/export" \
            and request.headers.get("X-Requested-With") != "vey":
        abort(403)


@bp.route("/")
def index():
    return send_from_directory(bp.static_folder, "admin.html")


def _error(errors, status=400):
    return jsonify({"errors": errors}), status


def _urls(categories):
    return [s["url"] for c in categories for s in c["stations"]]


@bp.route("/api/stations", methods=["GET"])
def get_stations():
    try:
        categories = store.load()
        return jsonify({"categories": categories, "version": __version__, "open": not auth.is_protected(),
                        "password_source": auth.source(), "checks": checks.snapshot(_urls(categories))})
    except store.StoreError as err:
        return _error(err.errors, 500)


@bp.route("/api/stations", methods=["PUT"])
def put_stations():
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or "categories" not in body:
        return _error(["Expected JSON like {\"categories\": [...]}"])
    try:
        saved = store.save(body["categories"])
        checks.prune(_urls(saved))
        return jsonify({"categories": saved})
    except store.StoreError as err:
        return _error(err.errors)


@bp.route("/api/password", methods=["POST"])
def change_password():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _error(["Expected JSON like {\"new\": \"...\", \"current\": \"...\"}"])
    try:
        if body.get("remove"):
            auth.clear_password(body.get("current"))
        else:
            auth.set_password(body.get("new"), body.get("current"))
    except auth.AuthError as err:
        return _error(err.errors, err.status)
    return jsonify({"password_source": auth.source()})


@bp.route("/api/export", methods=["GET"])
def export():
    try:
        text = store.dump(store.load())
    except store.StoreError as err:
        return _error(err.errors, 500)
    return Response(text, mimetype="text/yaml",
                    headers={"Content-Disposition": 'attachment; filename="stations.yml"'})


@bp.route("/api/import", methods=["POST"])
def import_stations():
    try:
        saved = store.save(store.parse(request.get_data(as_text=True)))
        checks.prune(_urls(saved))
        return jsonify({"categories": saved})
    except store.StoreError as err:
        return _error(err.errors)


SEARCH_TIMEOUT = (5, 20)  # connect, read - Radio-Browser is sometimes slow
SEARCH_ATTEMPTS = 2


def _ask_radio_browser(params):
    """Returns (data, None) or (None, (message, http_status)). Retries once on a hiccup."""
    problem = None
    for _ in range(SEARCH_ATTEMPTS):
        try:
            response = requests.get(RADIO_BROWSER, params=params, headers={"User-Agent": USER_AGENT},
                                    timeout=SEARCH_TIMEOUT)
        except requests.Timeout:
            problem = ("Radio-Browser did not answer in time (it is sometimes slow). Please try again in a moment.", 504)
            continue
        except requests.ConnectionError:
            problem = ("Cannot reach Radio-Browser - does this computer have internet access?", 502)
            continue
        except requests.RequestException as err:
            logging.warning("Radio-Browser search failed: %s", err)
            return None, ("The search failed: %s" % err.__class__.__name__, 502)
        if response.status_code >= 500:
            problem = ("Radio-Browser answered with an error (HTTP %d). Please try again later." % response.status_code, 502)
            continue
        if response.status_code != 200:
            return None, ("Radio-Browser refused the search (HTTP %d)." % response.status_code, 502)
        try:
            return response.json(), None
        except ValueError:
            return None, ("Radio-Browser sent an answer that cannot be read.", 502)
    logging.warning("Radio-Browser search failed (%s): %s", params.get("name"), problem[0])
    return None, problem


@bp.route("/api/search", methods=["GET"])
def search():
    term = request.args.get("q", "").strip()
    if len(term) < 2:
        return _error(["Enter at least 2 characters"])
    params = {"name": term, "limit": 30, "order": "votes", "reverse": "true", "hidebroken": "true"}
    data, problem = _ask_radio_browser(params)
    if problem:
        return _error([problem[0]], problem[1])
    results = []
    for item in data[:30]:
        url = item.get("url_resolved") or item.get("url")
        if url:
            results.append({"name": item.get("name", "").strip(), "url": url,
                            "country": item.get("countrycode", ""), "codec": item.get("codec", ""),
                            "bitrate": item.get("bitrate", 0)})
    return jsonify({"results": results})


class _LimitedRedirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 3


def _probe(url):
    """Fetch the start of a stream. Returns (ok, kind, detail) with kind in audio|playlist|other."""
    opener = urllib.request.build_opener(_LimitedRedirects)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Icy-MetaData": "0"})
    try:
        with opener.open(req, timeout=CHECK_TIMEOUT) as response:
            ctype = (response.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            icy = any(key.lower().startswith("icy-") for key in response.headers.keys())
            response.read(CHECK_READ_BYTES)
    except urllib.error.HTTPError as err:
        return False, "other", "HTTP %d" % err.code
    except http.client.BadStatusLine as err:
        if "ICY 200" in str(err):  # old Shoutcast servers answer "ICY 200 OK"
            return True, "audio", "Shoutcast stream"
        return False, "other", "invalid answer"
    except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError) as err:
        reason = getattr(err, "reason", err)
        return False, "other", str(reason)[:120] or "connection failed"
    if ctype in PLAYLIST_TYPES:
        return True, "playlist", ctype
    if ctype.startswith("audio/") or ctype in ("application/ogg", "application/octet-stream") or icy:
        return True, "audio", ctype or "stream"
    return False, "other", "not audio (%s)" % (ctype or "no content type")


def check_url(url):
    """Check a URL the way the receiver gets it (https rewritten to http by YCast)."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return {"status": "error", "detail": "URL must start with http:// or https://"}
    receiver_url = "http://" + url[len("https://"):] if parsed.scheme == "https" else url
    ok, kind, detail = _probe(receiver_url)
    if ok:
        if kind == "playlist":
            return {"status": "warn", "detail": "playlist/HLS (%s) - many receivers cannot play this" % detail}
        return {"status": "ok", "detail": detail}
    if parsed.scheme == "https":
        ok2, kind2, detail2 = _probe(url)
        if ok2:
            return {"status": "warn", "detail": "works only via https - the receiver gets http:// and will not play it"}
    return {"status": "error", "detail": detail}


def check_and_remember(url):
    result = check_url(url)
    if urllib.parse.urlparse(url).scheme in ("http", "https"):
        checks.record(url, result)  # the last result is shown (with its age) next time
    return result


@bp.route("/api/check", methods=["GET"])
def check():
    return jsonify(check_and_remember(request.args.get("url", "").strip()))


@bp.route("/api/check_many", methods=["POST"])
def check_many():
    body = request.get_json(silent=True)
    urls = body.get("urls") if isinstance(body, dict) else None
    if not isinstance(urls, list) or len(urls) > store.MAX_STATIONS or not all(isinstance(u, str) for u in urls):
        return _error(["Expected {\"urls\": [...]}"])
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda u: check_and_remember(u.strip()), urls))
    return jsonify({"results": results})


@bp.errorhandler(413)
def too_large(_err):
    return _error(["Request too large"], 413)
