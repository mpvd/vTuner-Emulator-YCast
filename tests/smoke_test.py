#!/usr/bin/env python3
"""Smoke test for vTuner-Emulator-YCast - standard library only.

Usage: smoke_test.py --base http://127.0.0.1:80 [--password PW] [--dns-ip IP]
                     [--data-dir DIR] [--fresh] [--online]
Run it inside the network namespace of the container under test.
"""
import argparse
import base64
import http.server
import json
import os
import random
import socket
import struct
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow redirects: a test must not wander off to the real vtuner.com."""

    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(NoRedirect)

HOSTS = ["denon.vtuner.com", "radioyamaha.vtuner.com", "onkyo.vtuner.com"]
LOGIN_PATH = "/setupapp/denon/asp/browsexml/loginXML.asp"

FIXTURE = [
    {"name": "Jazz", "stations": [
        {"name": "Alpha FM", "url": "http://stream.example.com/alpha"},
        {"name": "Müller & Söhne Radio", "url": "https://stream.example.com/mueller?x=1&y=2"},
        {"name": "Café “Ünï” 24/7", "url": "http://stream.example.com/cafe"},
    ]},
    {"name": "Rock & Pop", "stations": [
        {"name": "Rock Antenne", "url": "http://stream.example.com/rock"},
        {"name": "Zett", "url": "http://stream.example.com/zett"},
    ]},
    {"name": "Klänge", "stations": [{"name": "Stille", "url": "http://stream.example.com/stille"}]},
    {"name": "Hits '80 (Best+Of)=Fun, @home!", "stations": [{"name": "Disco Fever", "url": "http://stream.example.com/disco"}]},
    {"name": "Empty", "stations": []},
]


class Client:
    def __init__(self, base, password=None):
        self.base = base.rstrip("/")
        self.password = password

    def request(self, method, path, headers=None, body=None, auth=True, password=None):
        headers = dict(headers or {})
        pw = self.password if password is None else password
        if auth and pw:
            headers["Authorization"] = "Basic " + base64.b64encode(("admin:" + pw).encode()).decode()
        req = urllib.request.Request(self.base + path, data=body, method=method, headers=headers)
        try:
            with OPENER.open(req, timeout=30) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as err:
            return err.code, err.headers, err.read()

    def api(self, method, path, data=None, raw=None, headers=None, **kw):
        hdrs = {"X-Requested-With": "vey"}
        hdrs.update(headers or {})
        body = raw
        if data is not None:
            body = json.dumps(data).encode()
            hdrs["Content-Type"] = "application/json"
        status, _h, content = self.request(method, "/admin/api/" + path, hdrs, body, **kw)
        try:
            parsed = json.loads(content)
        except ValueError:
            parsed = content
        return status, parsed

    def vtuner(self, host, path):
        status, _h, content = self.request("GET", path, {"Host": host}, auth=False)
        return status, content


def items(content):
    root = ET.fromstring(content)
    assert root.tag == "ListOfItems", "root element is %s" % root.tag
    return root, root.findall("Item")


def follow(client, host, link):
    parsed = urllib.parse.urlparse(link)
    assert parsed.netloc == host, "link %s does not point to %s" % (link, host)
    path = parsed.path + ("?" + parsed.query if parsed.query else "")
    status, content = client.vtuner(host, path)
    assert status == 200, "%s -> HTTP %s" % (link, status)
    return items(content)[1]


def expected_url(url):
    return "http://" + url[len("https://"):] if url.startswith("https://") else url


# ---------------------------------------------------------------- DNS (stdlib)
def _skip_name(data, pos):
    while True:
        length = data[pos]
        if length == 0:
            return pos + 1
        if length & 0xC0 == 0xC0:
            return pos + 2
        pos += 1 + length


def dns_query(server, name, timeout=5):
    tid = random.randint(0, 65535)
    question = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\0" + struct.pack(">HH", 1, 1)
    packet = struct.pack(">HHHHHH", tid, 0x0100, 1, 0, 0, 0) + question
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        sock.sendto(packet, (server, 53))
        data, _ = sock.recvfrom(4096)
    assert struct.unpack(">H", data[:2])[0] == tid, "DNS transaction id mismatch"
    answers = struct.unpack(">H", data[6:8])[0]
    pos = _skip_name(data, 12) + 4
    addresses = []
    for _ in range(answers):
        pos = _skip_name(data, pos)
        rtype, _cls, _ttl, rdlen = struct.unpack(">HHIH", data[pos:pos + 10])
        pos += 10
        if rtype == 1 and rdlen == 4:
            addresses.append(socket.inet_ntoa(data[pos:pos + 4]))
        pos += rdlen
    return addresses


# ---------------------------------------------------------------- local stream server
class StreamHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/ok":
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.end_headers()
            self.wfile.write(b"\xff\xfb" * 3000)
        elif self.path == "/playlist":
            self.send_response(200)
            self.send_header("Content-Type", "audio/x-mpegurl")
            self.end_headers()
            self.wfile.write(b"#EXTM3U\nhttp://x/\n")
        elif self.path == "/html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html></html>")
        else:
            self.send_error(404)


def run_icy_server():
    """Old Shoutcast servers answer 'ICY 200 OK' instead of 'HTTP/1.0 200 OK'."""
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)

    def serve():
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            with conn:
                conn.recv(2048)
                conn.sendall(b"ICY 200 OK\r\nicy-name: test\r\nicy-br: 128\r\n\r\n" + b"\0" * 2000)
    threading.Thread(target=serve, daemon=True).start()
    return srv, srv.getsockname()[1]


# ---------------------------------------------------------------- tests
class Skip(Exception):
    """Test not applicable (e.g. an external service is down)."""


def radiobrowser_reachable():
    for _ in range(3):
        try:
            with urllib.request.urlopen("http://all.api.radio-browser.info/json/stats", timeout=10) as resp:
                if resp.status == 200:
                    return True
        except (OSError, ValueError):
            time.sleep(3)
    return False


class Suite:
    def __init__(self, args):
        self.args = args
        self.c = Client(args.base, args.password)
        self.initial = None
        self.results = []

    def run(self, func):
        name = func.__name__.replace("test_", "").replace("_", " ")
        try:
            func()
            self.results.append((name, None))
            print("PASS  %s" % name)
        except Skip as why:
            self.results.append((name, None))
            print("SKIP  %s: %s" % (name, why))
        except Exception as err:  # noqa: BLE001 - report every failure
            self.results.append((name, err))
            print("FAIL  %s: %s" % (name, err))
            if not isinstance(err, AssertionError):
                traceback.print_exc()

    # -- receiver side
    def test_login_token(self):
        for host in HOSTS:
            status, content = self.c.vtuner(host, LOGIN_PATH + "?token=0")
            assert status == 200 and b"<EncryptedToken>" in content, "%s: %s %r" % (host, status, content[:80])

    def test_main_menu_hosts_and_paths(self):
        for host in HOSTS:
            status, _headers, _body = self.c.request("GET", "/", {"Host": host}, auth=False)
            assert status in (200, 301, 302, 307, 308), "%s/ -> %s" % (host, status)  # old and new redirect "/" to /ycast/
            for path in (LOGIN_PATH, "/ycast/"):
                status, content = self.c.vtuner(host, path)
                assert status == 200, "%s%s -> %s" % (host, path, status)
                titles = [i.findtext("Title") for i in items(content)[1]]
                assert "My Stations" in titles and "Radiobrowser" in titles, "%s%s: %s" % (host, path, titles)

    def test_example_favourites_created(self):
        if not self.args.fresh:
            return
        status, data = self.c.api("GET", "stations")
        assert status == 200 and len(data["categories"]) >= 2, "example list missing: %s" % data

    def put_and_verify(self, categories):
        status, data = self.c.api("PUT", "stations", {"categories": categories})
        assert status == 200, "PUT -> %s %s" % (status, data)
        assert data["categories"] == categories, "server changed the data"
        for host in HOSTS:
            menu = follow(self.c, host, "http://%s/ycast/my_stations/?vtuner=true" % host)
            assert [i.findtext("Title") for i in menu] == [c["name"] for c in categories], \
                "category order on receiver differs"
            for item, cat in zip(menu, categories):
                # same link as the old Flask 1.1 / Werkzeug 1.0 stack of image 1.2 produced
                legacy = "http://%s/ycast/my_stations/%s?vtuner=true" % (host, urllib.parse.quote(cat["name"], safe="/:"))
                assert item.findtext("UrlDir") == legacy, "%s != %s" % (item.findtext("UrlDir"), legacy)
                stations = follow(self.c, host, item.findtext("UrlDir"))
                got = [(s.findtext("StationName"), s.findtext("StationUrl"))
                       for s in stations if s.findtext("ItemType") == "Station"]
                want = [(s["name"], expected_url(s["url"])) for s in cat["stations"]]
                assert got == want, "%s/%s: %s != %s" % (host, cat["name"], got, want)

    def test_favourites_order_and_encoding(self):
        self.put_and_verify(FIXTURE)

    def test_reorder_takes_effect_immediately(self):
        reordered = [dict(c, stations=list(reversed(c["stations"]))) for c in reversed(FIXTURE)]
        self.put_and_verify(reordered)

    def test_move_station_between_categories(self):
        moved = json.loads(json.dumps(FIXTURE))
        station = moved[0]["stations"].pop(1)
        moved[2]["stations"].insert(0, station)
        self.put_and_verify(moved)
        if self.args.data_dir:
            assert (Path(self.args.data_dir) / "stations.yml.bak").exists(), "no stations.yml.bak"

    def test_invalid_data_is_rejected_and_file_unchanged(self):
        self.c.api("PUT", "stations", {"categories": FIXTURE})
        bad = {
            "duplicate category": [{"name": "A", "stations": []}, {"name": "a", "stations": []}],
            "duplicate station": [{"name": "A", "stations": [{"name": "x", "url": "http://a"}, {"name": "X", "url": "http://b"}]}],
            "url without http": [{"name": "A", "stations": [{"name": "x", "url": "ftp://a"}]}],
            "slash in category": [{"name": "A/B", "stations": []}],
            "empty category name": [{"name": "  ", "stations": []}],
            "empty station name": [{"name": "A", "stations": [{"name": "", "url": "http://a"}]}],
            "wrong structure": [{"name": "A"}],
        }
        for label, categories in bad.items():
            status, data = self.c.api("PUT", "stations", {"categories": categories})
            assert status == 400 and data.get("errors"), "%s: HTTP %s %s" % (label, status, data)
        status, data = self.c.api("PUT", "stations", raw=b"not json", headers={"Content-Type": "application/json"})
        assert status == 400, "garbage body -> %s" % status
        status, data = self.c.api("GET", "stations")
        assert data["categories"] == FIXTURE, "file changed by rejected requests"

    def test_csrf_header_and_password(self):
        body = json.dumps({"categories": FIXTURE}).encode()
        status, _h, _c = self.c.request("PUT", "/admin/api/stations", {"Content-Type": "application/json"}, body)
        assert status == 403, "PUT without X-Requested-With -> %s" % status
        status, _h, _c = self.c.request("GET", "/admin/api/stations", {}, None)
        assert status == 403, "GET api without X-Requested-With -> %s" % status
        if self.args.password:
            for label, kw in (("no login", {"auth": False}), ("wrong password", {"password": "wrong"})):
                status, _h, _c = self.c.request("GET", "/admin/", {}, None, **kw)
                assert status == 401, "%s -> %s" % (label, status)
                status, _h, _c = self.c.request("GET", "/admin/api/stations", {"X-Requested-With": "vey"}, None, **kw)
                assert status == 401, "api %s -> %s" % (label, status)
            status, _h, _c = self.c.request("GET", "/admin/", {}, None)
            assert status == 200, "correct password -> %s" % status
        else:
            status, _h, content = self.c.request("GET", "/admin/", {}, None)
            assert status == 200 and b"<title>vTuner Favourites</title>" in content, "admin page -> %s" % status
            status, _h, _c = self.c.request("GET", "/admin/static/Sortable.min.js", {}, None)
            assert status == 200, "static file -> %s" % status
        # YCast itself must stay open (the receiver cannot log in)
        status, _content = self.c.vtuner("denon.vtuner.com", "/ycast/")
        assert status == 200, "receiver endpoint -> %s" % status

    def test_password_management(self):
        base = self.args.base
        if self.args.password:  # fixed by ADMIN_PASSWORD: read-only in the editor
            status, data = self.c.api("GET", "stations")
            assert data["password_source"] == "env" and data["open"] is False, data
            status, data = self.c.api("POST", "password", {"new": "another1"})
            assert status == 400 and "ADMIN_PASSWORD" in data["errors"][0], "%s %s" % (status, data)
            status, data = self.c.api("POST", "password", {"remove": True, "current": self.args.password})
            assert status == 400, "removing an env password -> %s" % status
            return

        def user(password=None):
            return Client(base, password)

        status, data = user().api("GET", "stations")
        assert status == 200 and data["password_source"] == "none" and data["open"] is True, data
        try:
            status, data = user().api("POST", "password", {"new": "abc"})
            assert status == 400, "too short password accepted (%s)" % status
            status, data = user().api("POST", "password", {"new": "secret1"})
            assert status == 200 and data["password_source"] == "file", "%s %s" % (status, data)

            assert user().api("GET", "stations")[0] == 401, "editor still open after setting a password"
            assert user("wrong").api("GET", "stations")[0] == 401, "wrong password accepted"
            status, data = user("secret1").api("GET", "stations")
            assert status == 200 and data["password_source"] == "file" and data["open"] is False, data
            status, _content = self.c.vtuner("denon.vtuner.com", "/ycast/")
            assert status == 200, "receiver endpoint is locked now (%s)" % status

            mine = user("secret1")
            assert mine.api("POST", "password", {"new": "secret2"})[0] == 403, "changed without current password"
            assert mine.api("POST", "password", {"new": "secret2", "current": "nope"})[0] == 403, "wrong current accepted"
            status, data = mine.api("POST", "password", {"new": "secret2", "current": "secret1"})
            assert status == 200, "%s %s" % (status, data)
            assert user("secret1").api("GET", "stations")[0] == 401, "old password still works"
            assert user("secret2").api("GET", "stations")[0] == 200, "new password does not work"

            if self.args.data_dir:
                path = Path(self.args.data_dir) / "admin.json"
                assert path.exists(), "admin.json not written"
                assert oct(os.stat(path).st_mode & 0o777) == "0o600", "admin.json mode %s" % oct(os.stat(path).st_mode)
                assert "secret2" not in path.read_text(), "password stored in plain text"

            mine = user("secret2")
            assert mine.api("POST", "password", {"remove": True, "current": "bad"})[0] == 403
            status, data = mine.api("POST", "password", {"remove": True, "current": "secret2"})
            assert status == 200 and data["password_source"] == "none", "%s %s" % (status, data)
            status, data = user().api("GET", "stations")
            assert status == 200 and data["open"] is True, "editor not open after removing the password"
        finally:  # never leave the editor locked for the following tests
            for password in ("secret2", "secret1"):
                user(password).api("POST", "password", {"remove": True, "current": password})

    def test_export_import_roundtrip(self):
        self.c.api("PUT", "stations", {"categories": FIXTURE})
        status, _h, text = self.c.request("GET", "/admin/api/export")
        assert status == 200 and "Müller & Söhne Radio" in text.decode("utf-8"), "export -> %s" % status
        status, data = self.c.api("POST", "import", raw=text, headers={"Content-Type": "text/yaml"})
        assert status == 200 and data["categories"] == FIXTURE, "import changed data: %s" % data
        status, data = self.c.api("POST", "import", raw=b"a: [unclosed", headers={"Content-Type": "text/yaml"})
        assert status == 400, "invalid yaml -> %s" % status
        status, data = self.c.api("GET", "stations")
        assert data["categories"] == FIXTURE

    def test_compatibility_check(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), StreamHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        icy, icy_port = run_icy_server()
        base = "http://127.0.0.1:%d" % server.server_address[1]
        try:
            cases = {
                base + "/ok": "ok", base + "/playlist": "warn", base + "/html": "error",
                base + "/missing": "error", "http://127.0.0.1:%d/" % icy_port: "ok",
                "ftp://example.com/x": "error", "http://127.0.0.1:9/closed": "error",
            }
            for url, want in cases.items():
                status, data = self.c.api("GET", "check?url=" + urllib.parse.quote(url, safe=""))
                assert status == 200 and data["status"] == want, "%s -> %s %s (want %s)" % (url, status, data, want)
            status, data = self.c.api("POST", "check_many", {"urls": list(cases)})
            assert [r["status"] for r in data["results"]] == list(cases.values()), "check_many: %s" % data

            # the last result is remembered per URL, with its age, for stations that are in the favourites
            ok_url, missing_url, closed_url = base + "/ok", base + "/missing", "http://127.0.0.1:9/closed"
            listed = [{"name": "Remembered", "stations": [{"name": "Fine", "url": ok_url}, {"name": "Gone", "url": missing_url},
                                                          {"name": "Unchecked", "url": "http://stream.example.com/never-checked"}]}]
            assert self.c.api("PUT", "stations", {"categories": listed})[0] == 200
            self.c.api("GET", "check?url=" + urllib.parse.quote(ok_url, safe=""))
            self.c.api("GET", "check?url=" + urllib.parse.quote(missing_url, safe=""))
            status, data = self.c.api("GET", "stations")
            remembered = data["checks"]
            assert remembered[ok_url]["status"] == "ok" and remembered[missing_url]["status"] == "error", remembered
            assert isinstance(remembered[ok_url]["age"], int) and 0 <= remembered[ok_url]["age"] < 60, remembered
            assert "http://stream.example.com/never-checked" not in remembered, "result invented for an unchecked station"
            assert closed_url not in remembered, "result kept for a URL that is not in the favourites"
            if self.args.data_dir:
                assert (Path(self.args.data_dir) / "checks.json").exists(), "checks.json not written"
            # a new check replaces the old result; removing the station forgets it
            self.c.api("GET", "check?url=" + urllib.parse.quote(missing_url, safe=""))
            listed[0]["stations"].pop(1)
            assert self.c.api("PUT", "stations", {"categories": listed})[0] == 200
            status, data = self.c.api("GET", "stations")
            assert missing_url not in data["checks"] and ok_url in data["checks"], data["checks"]
        finally:
            server.shutdown()
            icy.close()

    def test_dns(self):
        ip = self.args.dns_ip
        for name in ("radioyamaha.vtuner.com", "denon.vtuner.com", "onkyo.vtuner.com", "logo.vtuner.net",
                     "something.else.vtuner.com"):
            got = dns_query(ip, name)
            assert got == [ip], "%s -> %s (want %s)" % (name, got, ip)

    # -- online
    def test_online_radiobrowser_and_logos(self):
        if not radiobrowser_reachable():
            raise Skip("Radio-Browser is not reachable right now (external service)")
        host = HOSTS[0]
        menu = follow(self.c, host, "http://%s/ycast/radiobrowser/popular/?vtuner=true" % host)
        stations = [i for i in menu if i.findtext("ItemType") == "Station"]
        assert stations, "Radio-Browser returned no stations"
        ok_logos = 0
        for station in stations[:6]:
            logo = urllib.parse.urlparse(station.findtext("Logo"))
            try:
                status, headers, content = self.c.request("GET", logo.path + "?" + logo.query, {"Host": host}, auth=False)
            except OSError:
                continue  # a logo host of some station is slow or gone - not our problem
            if status == 200 and headers.get_content_type().startswith("image/") and content:
                ok_logos += 1
        # logo conversion itself is tested without internet (tests/test_ycast_patches.py)
        print("      %d of %d logos delivered" % (ok_logos, len(stations[:6])))
        status, data = self.c.api("GET", "search?q=jazz")
        if status in (502, 504):
            raise Skip("Radio-Browser search: %s" % data["errors"][0])
        assert status == 200 and data["results"], "admin search found nothing: %s" % data
        assert all(r["url"].startswith("http") for r in data["results"])

    def test_online_dns_forwarding(self):
        got = dns_query(self.args.dns_ip, "example.com")
        assert got and self.args.dns_ip not in got, "example.com -> %s" % got

    def restore(self):
        if self.initial is not None:
            self.c.api("PUT", "stations", {"categories": self.initial})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:80")
    parser.add_argument("--password", default=None)
    parser.add_argument("--dns-ip", default=None)
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--fresh", action="store_true", help="the container started with an empty data volume")
    parser.add_argument("--seeded", action="store_true",
                        help="the volume held tests/fixtures/stations.yml at start (must not be replaced)")
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()

    suite = Suite(args)
    status, data = suite.c.api("GET", "stations")
    assert status == 200, "cannot read favourites (HTTP %s): %s" % (status, data)
    suite.initial = data["categories"]
    if args.seeded:
        names = [c["name"] for c in suite.initial]
        if names != ["Jazz", "Rock & Pop", "Klassik", "Paging", "Hits '80 (Best+Of)=Fun, @home!"]:
            print("FAIL  existing favourites were replaced: %s" % names)
            sys.exit(1)
        print("PASS  existing favourites kept")

    for func in (suite.test_login_token, suite.test_main_menu_hosts_and_paths, suite.test_example_favourites_created,
                 suite.test_favourites_order_and_encoding, suite.test_reorder_takes_effect_immediately,
                 suite.test_move_station_between_categories,
                 suite.test_invalid_data_is_rejected_and_file_unchanged, suite.test_csrf_header_and_password,
                 suite.test_password_management, suite.test_export_import_roundtrip,
                 suite.test_compatibility_check):
        suite.run(func)
    if args.dns_ip:
        suite.run(suite.test_dns)
    if args.online:
        suite.run(suite.test_online_radiobrowser_and_logos)
        if args.dns_ip:
            suite.run(suite.test_online_dns_forwarding)
    suite.restore()
    failed = [name for name, err in suite.results if err]
    print("\n%d tests, %d failed" % (len(suite.results), len(failed)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
