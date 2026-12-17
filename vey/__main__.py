"""Start YCast (unchanged upstream server) together with the web editor."""
import logging
import os

from ycast import server

from vey import __version__, auth, compat
from vey.admin import bp as admin_bp

logging.basicConfig(format="%(asctime)s %(levelname)s: %(message)s", datefmt="%Y-%m-%d %H:%M:%S",
                    level=logging.DEBUG if os.environ.get("DEBUG", "off") == "on" else logging.INFO)
if os.environ.get("DEBUG", "off") != "on":
    logging.getLogger("werkzeug").setLevel(logging.WARNING)


def main():
    config = os.environ.get("CONFIG", "/data/stations.yml")
    port = int(os.environ.get("PORT", "80"))
    server.app.config["MAX_CONTENT_LENGTH"] = 256 * 1024
    compat.apply()
    server.app.register_blueprint(admin_bp)
    server.check_my_stations_feature(config)
    logging.info("vTuner-Emulator-YCast %s, favourites: %s", __version__, config)
    if not auth.is_protected():
        logging.warning("The web editor (/admin) is not password protected - set a password in the editor "
                        "(or ADMIN_PASSWORD in the .env file)")
    server.app.run(host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
