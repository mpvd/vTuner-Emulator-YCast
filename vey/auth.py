"""Password for the web editor: fixed by ADMIN_PASSWORD, or set in the editor itself.

The password set in the editor is stored as a scrypt hash in admin.json next to the favourites file.
ADMIN_PASSWORD from the environment always wins; the editor then shows it as read-only.
Delete admin.json (or set ADMIN_PASSWORD) to get back in after a forgotten password.
"""
import hashlib
import hmac
import json
import os
import secrets
import threading

from vey import store

USERNAME = "admin"
MIN_LENGTH = 4
MAX_LENGTH = 200
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}

_lock = threading.Lock()


class AuthError(Exception):
    def __init__(self, errors, status=400):
        super().__init__("; ".join(errors))
        self.errors = errors
        self.status = status


def env_password():
    return os.environ.get("ADMIN_PASSWORD", "")


def auth_file():
    return os.path.join(os.path.dirname(store.config_path()) or ".", "admin.json")


def _read():
    """None = no password file; {} = file exists but is unusable (stays locked, never open)."""
    try:
        with open(auth_file(), "r", encoding="utf-8") as handle:
            data = json.load(handle)
        bytes.fromhex(data["salt"])
        bytes.fromhex(data["hash"])
        return data
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def source():
    """'env' (fixed in .env), 'file' (set in the editor) or 'none' (open)."""
    if env_password():
        return "env"
    return "none" if _read() is None else "file"


def is_protected():
    return source() != "none"


def _hash(password, salt):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, **SCRYPT)


def verify(password):
    """True if the password is right (or if there is no password at all)."""
    fixed = env_password()
    if fixed:
        return hmac.compare_digest(password.encode("utf-8"), fixed.encode("utf-8"))
    data = _read()
    if data is None:
        return True
    if not data:
        return False
    return hmac.compare_digest(_hash(password, bytes.fromhex(data["salt"])), bytes.fromhex(data["hash"]))


def _require_editable(current):
    if env_password():
        raise AuthError(["The password is fixed by ADMIN_PASSWORD in the .env file - change it there and run "
                         "'docker compose up -d'."])
    if _read() is not None and not (isinstance(current, str) and verify(current)):
        raise AuthError(["The current password is wrong."], 403)


def set_password(new, current=None):
    if not isinstance(new, str) or not MIN_LENGTH <= len(new) <= MAX_LENGTH:
        raise AuthError(["The password needs %d to %d characters." % (MIN_LENGTH, MAX_LENGTH)])
    with _lock:
        _require_editable(current)
        salt = secrets.token_bytes(16)
        data = {"salt": salt.hex(), "hash": _hash(new, salt).hex(), "scrypt": SCRYPT}
        path = auth_file()
        tmp = path + ".tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
            os.replace(tmp, path)
        except OSError as err:
            raise AuthError(["Cannot store the password: %s" % err], 500)


def clear_password(current):
    with _lock:
        _require_editable(current)
        try:
            os.remove(auth_file())
        except FileNotFoundError:
            pass
        except OSError as err:
            raise AuthError(["Cannot remove the password: %s" % err], 500)
