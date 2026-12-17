#!/bin/sh
# Healthy = YCast answers and (if enabled) the DNS server is running.
wget -q -O /dev/null "http://127.0.0.1:${PORT:-80}/ycast/" || exit 1
if [ "${DNS:-off}" = "on" ]; then
    pidof dnsmasq >/dev/null || exit 1
fi
