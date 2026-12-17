#!/usr/bin/env python3
"""Upstream YCast waits forever when Radio-Browser hangs; the patched version must give up (and answer with an empty list).

Runs inside the image: docker run --rm --entrypoint python3 -v tests:/tests:ro IMAGE /tests/test_ycast_timeout.py
"""
import http.server
import logging
import sys
import threading
import time


class Hanging(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        time.sleep(60)


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hanging)
threading.Thread(target=server.serve_forever, daemon=True).start()

import ycast.radiobrowser as radiobrowser  # noqa: E402

logging.disable(logging.CRITICAL)
radiobrowser.API_ENDPOINT = "http://127.0.0.1:%d" % server.server_address[1]
started = time.time()
result = radiobrowser.request("stations/topvote")
elapsed = time.time() - started
ok = result == {} and elapsed < 25
print("%s  hanging Radio-Browser: %r after %.1f s (must be {} within 25 s)" % ("PASS" if ok else "FAIL", result, elapsed))
sys.exit(0 if ok else 1)
