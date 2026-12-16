# vTuner-Emulator-YCast – vTuner replacement for old AV receivers
# Multi-arch image: linux/amd64, arm64, arm/v7, arm/v6

FROM alpine:latest

# YCast upstream (https://github.com/milaq/YCast) is no longer maintained, so the
# exact commit is pinned. It is the last upstream commit (Dec 2020), one line after
# the 1.1.0 release (Radio-Browser API fix).
ARG YCAST_COMMIT=f349a2686c336420b8e2dc4c9a2a9fc12dd4e358

LABEL org.opencontainers.image.title="vTuner-Emulator-YCast" \
      org.opencontainers.image.description="vTuner replacement (YCast) with web editor and built-in DNS for old AV receivers" \
      org.opencontainers.image.source="https://github.com/mpvd/vTuner-Emulator-YCast" \
      org.opencontainers.image.licenses="GPL-3.0-or-later"

COPY docker/patch_ycast.py /tmp/patch_ycast.py

# Alpine ships ready-made packages for every architecture, so no compiler is needed.
RUN set -eux; \
    apk add --no-cache python3 py3-flask py3-requests py3-yaml py3-pillow dnsmasq tini; \
    mkdir -p /app /data; \
    wget -q -O /tmp/ycast.tar.gz "https://github.com/milaq/YCast/archive/${YCAST_COMMIT}.tar.gz"; \
    tar -xzf /tmp/ycast.tar.gz -C /tmp; \
    cp -r "/tmp/YCast-${YCAST_COMMIT}/ycast" /app/ycast; \
    echo "${YCAST_COMMIT}" > /app/YCAST_COMMIT; \
    python3 /tmp/patch_ycast.py /app/ycast; \
    rm -rf /tmp/ycast.tar.gz "/tmp/YCast-${YCAST_COMMIT}" /tmp/patch_ycast.py

COPY VERSION /app/VERSION
COPY stations.example.yml /app/stations.example.yml
COPY vey/ /app/vey/
COPY docker/entrypoint.sh docker/healthcheck.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/entrypoint.sh /usr/local/bin/healthcheck.sh

# CONFIG   favourites file (inside the /data volume)
# PORT     port of YCast and the web editor
# DNS      on = built-in DNS server answering *.vtuner.com with this container's IP
# VEY_IP   IP announced by the DNS server (default: detected)
# DNS_UPSTREAM  DNS server for all other names (default: the one Docker gives the container)
# ADMIN_PASSWORD  protects /admin (user "admin"); empty = open
# DEBUG    on = verbose logging
ENV CONFIG=/data/stations.yml \
    PORT=80 \
    DNS=off \
    DNS_UPSTREAM= \
    VEY_IP= \
    ADMIN_PASSWORD= \
    DEBUG=off \
    PYTHONPATH=/app \
    PYTHONUNBUFFERED=1

WORKDIR /app
VOLUME /data
EXPOSE 80/tcp 53/udp 53/tcp

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD ["healthcheck.sh"]

ENTRYPOINT ["/sbin/tini", "--", "entrypoint.sh"]
