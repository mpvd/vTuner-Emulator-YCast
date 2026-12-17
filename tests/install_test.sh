#!/usr/bin/env bash
# Installer test for CI: runs install.sh for real against a dummy network interface (macvlan, then ipvlan)
# and tests the running container from inside its network namespace.
# Needs: interface dummy0 with 10.99.0.1/24 (created by the caller) and the image vey:test.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
IMAGE="${IMAGE:-vey:test}"

for driver in macvlan ipvlan; do
    ip="10.99.0.5$([[ $driver == macvlan ]] && echo 0 || echo 1)"
    dir="$(mktemp -d)"
    echo "== install.sh with $driver, container IP $ip"
    bash install.sh --yes --parent dummy0 --driver "$driver" --ip "$ip" --image "$IMAGE" --dns on --dir "$dir"

    actual="$(docker network inspect vtuner-lan -f '{{.Driver}}')"
    [[ "$actual" == "$driver" ]] || { echo "Network driver is $actual, expected $driver"; exit 1; }

    run=(docker run --rm --network container:vtuner-ycast -v "$ROOT/tests":/tests:ro -v "$dir/stations":/data:ro --entrypoint python3 "$IMAGE")
    "${run[@]}" /tests/smoke_test.py --base http://127.0.0.1:80 --dns-ip "$ip" --data-dir /data --fresh
    "${run[@]}" /tests/virtual_receivers.py --base http://127.0.0.1:80

    # a second run must not clobber the running setup (the IP is taken, and an existing .env is never overwritten with --yes)
    if bash install.sh --yes --parent dummy0 --ip "$ip" --image "$IMAGE" --dir "$dir" >/dev/null 2>&1; then
        echo "install.sh overwrote an existing .env in --yes mode"; exit 1
    fi

    (cd "$dir" && docker compose down)
    docker network rm vtuner-lan >/dev/null
    rm -rf "$dir"
done
echo "INSTALLER TESTS PASSED"
