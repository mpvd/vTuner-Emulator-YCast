"""Make the current Flask/Werkzeug answer exactly like the old stack of image 1.2 (Flask 1.1 / Werkzeug 1.0).

A receiver that worked with 1.2 must see the very same URLs, so one behaviour of newer Werkzeug is switched back:
in generated links the characters ! $ & ' ( ) * + , ; = @ are percent-encoded again
(newer Werkzeug leaves them as they are, e.g. "Rock & Pop" -> "Rock%20&amp;%20Pop" instead of "Rock%20%26%20Pop").

The golden-master test (tests/compare_with_12.py) checks this against the real 1.2 image.
"""
import flask
from ycast import server

_LEGACY_QUOTING = str.maketrans({
    "!": "%21", "$": "%24", "&": "%26", "'": "%27", "(": "%28", ")": "%29",
    "*": "%2A", "+": "%2B", ",": "%2C", ";": "%3B", "=": "%3D", "@": "%40",
})


def legacy_url_for(*args, **kwargs):
    # YCast only builds external links without a query string, so the whole URL can be translated
    return flask.url_for(*args, **kwargs).translate(_LEGACY_QUOTING)


def apply():
    server.url_for = legacy_url_for
