"""vTuner-Emulator-YCast: starter and web editor around the pinned YCast sources."""
import pathlib


def get_version():
    for path in (pathlib.Path("/app/VERSION"), pathlib.Path(__file__).resolve().parent.parent / "VERSION"):
        try:
            return path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
    return "dev"


__version__ = get_version()
