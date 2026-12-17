#!/usr/bin/env python3
"""The Radio-Browser search of the web editor must say what went wrong - tested against a local fake server.

Runs inside the image (needs flask/requests): docker run --rm --entrypoint python3 -v tests:/tests:ro IMAGE /tests/test_search.py
"""
import http.server
import json
import os
import sys
import tempfile
import threading
import time
import urllib.parse

os.environ["CONFIG"] = os.path.join(tempfile.mkdtemp(), "stations.yml")
os.environ.pop("ADMIN_PASSWORD", None)

from flask import Flask  # noqa: E402

from vey import admin  # noqa: E402

CALLS = {}


class FakeRadioBrowser(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body, ctype="application/json"):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        name = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("name", [""])[0]
        CALLS[name] = CALLS.get(name, 0) + 1
        if name == "empty":
            self.reply(200, "[]")
        elif name == "found":
            self.reply(200, json.dumps([
                {"name": " Jazz FM ", "url": "http://a/x", "url_resolved": "http://a/resolved", "countrycode": "DE",
                 "codec": "MP3", "bitrate": 128},
                {"name": "No URL", "url": "", "url_resolved": ""},
            ]))
        elif name == "boom":
            self.reply(503, "down", "text/plain")
        elif name == "flaky":
            self.reply(503, "down", "text/plain") if CALLS[name] == 1 else self.reply(200, "[]")
        elif name == "denied":
            self.reply(403, "no", "text/plain")
        elif name == "garbage":
            self.reply(200, "<html>not json</html>", "text/html")
        elif name == "slow":
            time.sleep(3)
            self.reply(200, "[]")
        else:
            self.reply(404, "?", "text/plain")


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeRadioBrowser)
threading.Thread(target=server.serve_forever, daemon=True).start()
admin.RADIO_BROWSER = "http://127.0.0.1:%d/json/stations/search" % server.server_address[1]
admin.SEARCH_TIMEOUT = (1, 1)

app = Flask(__name__)
app.register_blueprint(admin.bp)
client = app.test_client()
HEADERS = {"X-Requested-With": "vey"}
failures = 0


def case(label, term, status, contains=None, results=None):
    global failures
    response = client.get("/admin/api/search", query_string={"q": term}, headers=HEADERS)
    data = response.get_json()
    ok = response.status_code == status
    if contains:
        ok = ok and contains in (data.get("errors") or [""])[0]
    if results is not None:
        ok = ok and len(data.get("results", [])) == results
    print("%s  %s -> HTTP %s %s" % ("PASS" if ok else "FAIL", label, response.status_code,
                                    json.dumps(data)[:110] if not ok else ""))
    failures += 0 if ok else 1
    return data


case("no hits is not an error", "empty", 200, results=0)
data = case("hits are returned, entries without URL skipped", "found", 200, results=1)
assert data["results"][0]["url"] == "http://a/resolved" and data["results"][0]["name"] == "Jazz FM", data
case("server error -> says so, with the code", "boom", 502, contains="error (HTTP 503)")
assert CALLS["boom"] == admin.SEARCH_ATTEMPTS, "no retry on server error"
case("one hiccup is retried", "flaky", 200, results=0)
case("refused -> says so", "denied", 502, contains="refused the search (HTTP 403)")
case("unreadable answer", "garbage", 502, contains="cannot be read")
case("timeout is called a timeout", "slow", 504, contains="did not answer in time")
case("too short term", "a", 400, contains="at least 2")
admin.RADIO_BROWSER = "http://127.0.0.1:9/json/stations/search"  # nothing listens there
case("no connection -> internet hint", "found", 502, contains="Cannot reach Radio-Browser")

print("\n%s" % ("ALL SEARCH TESTS PASSED" if not failures else "%d SEARCH TESTS FAILED" % failures))
sys.exit(1 if failures else 0)
