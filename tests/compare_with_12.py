#!/usr/bin/env python3
"""Golden-master test: the old 1.2 image and the new image must answer receiver requests byte-for-byte alike.

Both servers must use tests/fixtures/stations.yml. Radio-Browser answers (live data) and logos are not compared.
Usage: compare_with_12.py --old http://127.0.0.1:8082 --new http://127.0.0.1:8083
"""
import argparse
import difflib
import http.client
import time
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow redirects: a test must not wander off to the real vtuner.com."""

    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(NoRedirect)

PROFILES = {
    "denon": ("denon.vtuner.com", "/setupapp/denon/asp/browsexml/loginXML.asp"),
    "yamaha": ("radioyamaha.vtuner.com", "/setupapp/Yamaha/asp/BrowseXML/loginXML.asp"),
    "onkyo": ("onkyo.vtuner.com", "/setupapp/onkyo/asp/BrowseXML/loginXML.asp"),
}
PAGINGS = ["", "startitems=1&enditems=5", "startitems=6&enditems=10", "start=3&howmany=4",
           "startItems=2&endItems=6", "start=9&howmany=8"]
DEVICE = "mac=0011223344AA&dlang=eng&fver=1.2"


def fetch(base, host, path):
    """GET with retries: the old image runs under QEMU emulation and can be slow or hiccup."""
    req = urllib.request.Request(base.rstrip("/") + path, headers={"Host": host})
    last = None
    for attempt in range(4):
        try:
            with OPENER.open(req, timeout=90) as resp:
                return resp.status, resp.headers.get("Content-Type"), resp.read()
        except urllib.error.HTTPError as err:
            body = err.read()
            if 300 <= err.code < 400:
                # the text of a redirect page is Werkzeug boilerplate that differs between versions and that
                # no receiver reads - what counts is status and target
                body = ("REDIRECT to %s" % err.headers.get("Location")).encode()
            return err.code, err.headers.get("Content-Type"), body
        except (urllib.error.URLError, OSError, http.client.HTTPException) as err:
            last = err
            time.sleep(2 * (attempt + 1))
    raise SystemExit("request failed after 4 attempts: %s %s (%s)" % (base, path, last))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--old", required=True)
    parser.add_argument("--new", required=True)
    args = parser.parse_args()

    compared, problems = 0, 0

    def compare(host, path, label):
        nonlocal compared, problems
        old, new = fetch(args.old, host, path), fetch(args.new, host, path)
        compared += 1
        if old != new:
            problems += 1
            print("DIFFERENT: %s  %s" % (label, path))
            print("  status/content-type old=%s/%s new=%s/%s" % (old[0], old[1], new[0], new[1]))
            diff = difflib.unified_diff(old[2].decode("utf-8", "replace").replace("><", ">\n<").splitlines(),
                                        new[2].decode("utf-8", "replace").replace("><", ">\n<").splitlines(),
                                        "old", "new", lineterm="", n=1)
            print("\n".join(list(diff)[:40]))

    for name, (host, login) in PROFILES.items():
        compare(host, login + "?token=0&" + DEVICE, name)
        for path in (login + "?" + DEVICE, "/", "/ycast/", "/ycast/my_stations/?vtuner=true"):
            for paging in PAGINGS:
                sep = "&" if "?" in path else "?"
                compare(host, path + (sep + paging if paging else ""), name)
        _status, _ctype, content = fetch(args.old, host, "/ycast/my_stations/?vtuner=true")
        categories = [i.findtext("UrlDir") for i in ET.fromstring(content).findall("Item")]
        if not categories:
            print("ERROR: old server returned no favourite categories - is the fixture mounted?")
            sys.exit(2)
        for link in categories:
            parsed = urllib.parse.urlparse(link)
            base = parsed.path + "?" + parsed.query
            for paging in PAGINGS:
                compare(host, base + ("&" + paging if paging else ""), name)
    print("%d requests compared, %d different" % (compared, problems))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
