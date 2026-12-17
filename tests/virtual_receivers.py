#!/usr/bin/env python3
"""Three virtual receivers (Denon/Marantz, Yamaha, Onkyo/Pioneer) browse the whole menu tree.

Every receiver logs in, then follows each directory link of the menu - exactly like a real
device that only knows the vTuner host name - and checks every page it gets.
The request shapes (host names, login path, paging parameters) follow what YCast documents
for these vendors; no real device traces are available.

Usage: virtual_receivers.py --base http://127.0.0.1:80 [--online]
"""
import argparse
import concurrent.futures
import http.client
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

PAGE = 8  # items per request, like a receiver with a small display

PROFILES = {
    "denon": {"host": "denon.vtuner.com", "login": "/setupapp/denon/asp/browsexml/loginXML.asp",
              "paging": lambda start, n: "startitems=%d&enditems=%d" % (start, start + n - 1)},
    "yamaha": {"host": "radioyamaha.vtuner.com", "login": "/setupapp/Yamaha/asp/BrowseXML/loginXML.asp",
               "paging": lambda start, n: "start=%d&howmany=%d" % (start, n)},
    "onkyo": {"host": "onkyo.vtuner.com", "login": "/setupapp/onkyo/asp/BrowseXML/loginXML.asp",
              "paging": lambda start, n: "startItems=%d&endItems=%d" % (start, start + n - 1)},
}
DEVICE = "mac=0011223344AA&dlang=eng&fver=1.2"


class Receiver:
    def __init__(self, name, profile, base, online):
        self.name, self.p, self.base, self.online = name, profile, base.rstrip("/"), online
        self.errors, self.warnings, self.pages, self.favourite_urls = [], [], 0, []
        self.dirs = self.stations = 0

    def error(self, where, message):
        self.errors.append("[%s] %s: %s" % (self.name, where, message))

    def warn(self, where, message):
        self.warnings.append("[%s] %s: %s" % (self.name, where, message))

    def get(self, path_and_query):
        req = urllib.request.Request(self.base + path_and_query, headers={"Host": self.p["host"]})
        try:
            with OPENER.open(req, timeout=40) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as err:
            return err.code, b""
        except (OSError, http.client.HTTPException):
            return 0, b""  # no answer (timeout, connection problem)

    def page(self, link, start=None):
        """Fetch one page (relative or absolute link on the vTuner host)."""
        parsed = urllib.parse.urlparse(link)
        if parsed.netloc and parsed.netloc != self.p["host"]:
            self.error(link, "link points to a foreign host %s" % parsed.netloc)
            return None, -1
        path = parsed.path + ("?" + parsed.query if parsed.query else "")
        sep = "&" if "?" in path else "?"
        path += sep + DEVICE
        if start is not None:
            path += "&" + self.p["paging"](start, PAGE)
        status, content = self.get(path)
        self.pages += 1
        if status != 200:
            if "/ycast/radiobrowser" in link and (status == 0 or status >= 500):
                # Radio-Browser is a live service on the internet and sometimes slow or down:
                # that is worth a warning, but it must not fail a build
                self.warn(link, "Radio-Browser did not answer (%s)" % ("no answer" if status == 0 else "HTTP %s" % status))
            else:
                self.error(link, "HTTP %s" % status if status else "no answer")
            return None, -1
        try:
            root = ET.fromstring(content)
        except ET.ParseError as err:
            self.error(link, "invalid XML (%s)" % err)
            return None, -1
        if root.tag != "ListOfItems":
            self.error(link, "unexpected root <%s>" % root.tag)
            return None, -1
        try:
            count = int(root.findtext("ItemCount", "-1"))
        except ValueError:
            self.error(link, "ItemCount is not a number")
            return None, -1
        return root.findall("Item"), count

    def collect(self, link, first_page_only=False):
        collected, start = [], 1
        for _ in range(500):
            batch, count = self.page(link, start)
            if batch is None:
                return collected
            collected += batch
            if first_page_only or count < 0 or len(collected) >= count or not batch:
                break
            start += PAGE
        if not first_page_only and count >= 0 and len(collected) != count:
            self.error(link, "ItemCount %d but %d items received over all pages" % (count, len(collected)))
        return collected

    def check_items(self, link, found):
        ids, titles = set(), set()
        host_prefix = "http://%s/" % self.p["host"]
        for item in found:
            kind = item.findtext("ItemType")
            if kind == "Dir":
                title = item.findtext("Title")
                if not title:
                    self.error(link, "directory without title")
                if title in titles:
                    self.error(link, "directory '%s' listed twice" % title)
                titles.add(title)
                for tag in ("UrlDir", "UrlDirBackUp"):
                    if not (item.findtext(tag) or "").startswith(host_prefix):
                        self.error(link, "%s of '%s' does not stay on %s: %s" % (tag, title, self.p["host"], item.findtext(tag)))
            elif kind == "Station":
                self.stations += 1
                uid, name, url = item.findtext("StationId"), item.findtext("StationName"), item.findtext("StationUrl")
                if not uid or not name:
                    self.error(link, "station without id or name")
                if uid in ids:
                    self.error(link, "station id %s listed twice" % uid)
                ids.add(uid)
                if not (url or "").startswith("http://"):
                    self.error(link, "station '%s' has a non-http URL: %s" % (name, url))
                logo = item.findtext("Logo") or ""
                if logo and not logo.startswith(host_prefix):
                    self.error(link, "logo of '%s' does not stay on %s: %s" % (name, self.p["host"], logo))
            elif kind != "Display":
                self.error(link, "unknown ItemType %r" % kind)

    def visit(self, link, depth, in_radiobrowser):
        found = self.collect(link, first_page_only=in_radiobrowser)
        self.check_items(link, found)
        if "/ycast/my_stations/" in link and "/my_stations/?" not in link:
            self.favourite_urls += [i.findtext("StationUrl") for i in found if i.findtext("ItemType") == "Station"]
        dirs = [i for i in found if i.findtext("ItemType") == "Dir"]
        self.dirs += len(dirs)
        rb_landing = urllib.parse.urlparse(link).path.rstrip("/").endswith("/ycast/radiobrowser")
        for directory in dirs:
            target = directory.findtext("UrlDir") or ""
            is_rb = "/ycast/radiobrowser" in target
            if is_rb and (not self.online or depth >= 4):
                continue
            self.visit(target, depth + 1, is_rb)
            if in_radiobrowser and not rb_landing:
                break  # Radio-Browser lists are huge and live: follow only the first entry per level

    def run(self):
        status, content = self.get(self.p["login"] + "?token=0&" + DEVICE)
        if status != 200 or b"<EncryptedToken>" not in content:
            self.error("login", "no token (HTTP %s)" % status)
            return
        token = content.decode().split("<EncryptedToken>")[1].split("<")[0]
        menu_link = "http://%s%s?token=%s" % (self.p["host"], self.p["login"], token)
        self.visit(menu_link, 0, False)
        titles_ok = bool(self.pages)
        if not titles_ok:
            self.error("login", "no pages loaded")


def probe_stream(url):
    """Fetch the start of a favourite the way a receiver would. Returns (url, problem or None)."""
    req = urllib.request.Request(url, headers={"User-Agent": "vtuner-receiver-check", "Icy-MetaData": "0"})
    try:
        with OPENER.open(req, timeout=8) as resp:
            ctype = (resp.headers.get("Content-Type") or "").split(";")[0]
            resp.read(2048)
            return url, None if ctype.startswith("audio/") or ctype == "application/ogg" else "content type %s" % ctype
    except Exception as err:  # noqa: BLE001
        text = str(getattr(err, "reason", err))
        return url, None if "ICY 200" in text else text


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:80")
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()

    failed = False
    favourites = set()
    for name, profile in PROFILES.items():
        receiver = Receiver(name, profile, args.base, args.online)
        receiver.run()
        print("%-7s pages=%-3d directories=%-3d stations=%-4d errors=%d warnings=%d" %
              (name, receiver.pages, receiver.dirs, receiver.stations, len(receiver.errors), len(receiver.warnings)))
        for message in receiver.warnings[:5]:
            print("    warning:", message)
        for message in receiver.errors[:20]:
            print("   ", message)
        failed |= bool(receiver.errors)
        favourites |= set(receiver.favourite_urls)

    if args.online and favourites:
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(probe_stream, sorted(favourites)))
        dead = [(u, p) for u, p in results if p]
        print("favourite streams: %d reachable, %d not (report only - stations come and go)" %
              (len(results) - len(dead), len(dead)))
        for url, problem in dead:
            print("    not playable:", url, "-", problem)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
