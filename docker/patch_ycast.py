#!/usr/bin/env python3
"""Apply the small patches to the pinned YCast sources.

Fails loudly if a patch does not apply, so a changed upstream cannot go unnoticed.
Usage: patch_ycast.py <path to the ycast package>
"""
import pathlib
import sys

PATCHES = [
    # Pillow >= 10 removed Image.ANTIALIAS - without this every Radio-Browser logo fails.
    ("station_icons.py", "Image.ANTIALIAS", "Image.LANCZOS"),
    # Invalid escape sequence warning (SyntaxWarning on current Python).
    ("server.py",
     're.search("^[A-Za-z0-9]+\\.vtuner\\.com$"',
     're.search(r"^[A-Za-z0-9]+\\.vtuner\\.com$"'),
    # YCast asks Radio-Browser and the station logo hosts without any timeout: if one of them hangs, the request
    # hangs forever (the receiver waits). Give up after a while and answer with an empty list / no logo instead.
    ("station_icons.py",
     "response = requests.get(station.icon, headers=headers)",
     "response = requests.get(station.icon, headers=headers, timeout=(5, 10))"),
    ("station_icons.py",
     "except requests.exceptions.ConnectionError as err:",
     "except requests.exceptions.RequestException as err:"),
    ("radiobrowser.py",
     "response = requests.get(API_ENDPOINT + '/json/' + url, headers=headers)",
     "response = requests.get(API_ENDPOINT + '/json/' + url, headers=headers, timeout=(5, 15))"),
    ("radiobrowser.py",
     "except requests.exceptions.ConnectionError as err:",
     "except requests.exceptions.RequestException as err:"),
]

root = pathlib.Path(sys.argv[1])
for filename, old, new in PATCHES:
    path = root / filename
    text = path.read_text(encoding="utf-8")
    if old not in text:
        sys.exit("patch failed: %r not found in %s" % (old, filename))
    path.write_text(text.replace(old, new), encoding="utf-8")
    print("patched", filename)
