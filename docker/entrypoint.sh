#!/bin/sh
# Container start: prepare favourites, optionally start the DNS server, then run YCast + web editor.
set -eu

: "${CONFIG:=/data/stations.yml}"
: "${PORT:=80}"
: "${DNS:=off}"
: "${DEBUG:=off}"

echo "vTuner-Emulator-YCast $(cat /app/VERSION) (YCast commit $(cut -c1-7 /app/YCAST_COMMIT))"

mkdir -p "$(dirname "$CONFIG")"
if [ ! -s "$CONFIG" ]; then
    cp /app/stations.example.yml "$CONFIG"
    echo "No favourites found - created $CONFIG from the example list."
fi

IP="${VEY_IP:-}"
if [ -z "$IP" ]; then
    IP="$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -n 1)"
fi

if [ "$DNS" = "on" ]; then
    if [ -z "$IP" ]; then
        echo "ERROR: DNS=on but the container IP could not be detected - set VEY_IP." >&2
        exit 1
    fi
    UP="${DNS_UPSTREAM:-}"
    if [ -z "$UP" ]; then
        UP="$(sed -n 's/^nameserver[[:space:]]*\([0-9.]*\).*/\1/p' /etc/resolv.conf | grep -v '^127\.' | head -n 1 || true)"
    fi
    UP="${UP:-1.1.1.1}"
    set -- dnsmasq --keep-in-foreground --no-resolv --no-hosts --cache-size=500 \
        --server="$UP" --address="/vtuner.com/$IP" --address="/vtuner.net/$IP" --log-facility=-
    if [ "$DEBUG" = "on" ]; then
        set -- "$@" --log-queries
    fi
    "$@" &
    echo "DNS server on: *.vtuner.com and *.vtuner.net -> $IP, everything else -> $UP"
else
    echo "DNS server off (set DNS=on to answer *.vtuner.com with this container's IP)."
fi

if [ -n "$IP" ]; then
    echo "Web editor: http://$IP$([ "$PORT" = 80 ] || echo ":$PORT")/admin"
fi

exec python3 -m vey
