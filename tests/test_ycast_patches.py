#!/usr/bin/env python3
"""The patches of the pinned YCast sources, tested without internet:

* Radio-Browser requests and logo downloads must give up when a server hangs (upstream waits forever),
* logos must still be converted with the installed Pillow (Image.ANTIALIAS no longer exists).

Runs inside the image: docker run --rm --entrypoint python3 -v tests:/tests:ro IMAGE /tests/test_ycast_patches.py
"""
import http.server
import io
import logging
import sys
import threading
import time

from PIL import Image


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/hang":
            time.sleep(90)
        elif self.path == "/logo.png":
            buffer = io.BytesIO()
            Image.new("RGBA", (600, 400), (200, 30, 30, 255)).save(buffer, format="PNG")
            data = buffer.getvalue()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_error(404)


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = "http://127.0.0.1:%d" % server.server_address[1]

import ycast.generic as generic  # noqa: E402
import ycast.radiobrowser as radiobrowser  # noqa: E402
import ycast.station_icons as station_icons  # noqa: E402

logging.disable(logging.CRITICAL)
failures = 0
results = {}


def report(label, ok, detail):
    global failures
    failures += 0 if ok else 1
    print("%s  %s: %s" % ("PASS" if ok else "FAIL", label, detail))


class Station:
    def __init__(self, uid, icon):
        self.id, self.icon = uid, icon


def hanging_radiobrowser():
    radiobrowser.API_ENDPOINT = base + "/hang?"
    started = time.time()
    results["radiobrowser"] = (radiobrowser.request("stations/topvote"), time.time() - started)


def hanging_logo():
    started = time.time()
    results["logo"] = (station_icons.get_icon(Station("TEST_HANG_%d" % started, base + "/hang")), time.time() - started)


threads = [threading.Thread(target=f) for f in (hanging_radiobrowser, hanging_logo)]
for thread in threads:
    thread.start()

# conversion with the installed Pillow (runs while the other two wait for their timeouts)
converted = station_icons.get_icon(Station("TEST_CONVERT_%d" % time.time(), base + "/logo.png"))
ok = converted is not None and converted[:2] == b"\xff\xd8" and max(Image.open(io.BytesIO(converted)).size) == 290
report("logo conversion with current Pillow", ok, "%s" % (("JPEG, %s px" % (Image.open(io.BytesIO(converted)).size,)) if converted else "failed"))
none_icon = station_icons.get_icon(Station("TEST_NONE_%d" % time.time(), ""))
report("station without logo URL", none_icon is None, "returns %r" % (none_icon,))

for thread in threads:
    thread.join()
value, seconds = results["radiobrowser"]
report("hanging Radio-Browser", value == {} and seconds < 25, "%r after %.1f s (must be {} within 25 s)" % (value, seconds))
value, seconds = results["logo"]
report("hanging logo server", value is None and seconds < 20, "%r after %.1f s (must be None within 20 s)" % (value, seconds))
sys.exit(1 if failures else 0)
