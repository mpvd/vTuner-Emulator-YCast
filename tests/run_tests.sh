#!/usr/bin/env bash
# Build the image, start it in several variants and run all tests inside its network namespace.
# Usage: tests/run_tests.sh [--online]     (SKIP_BUILD=1 reuses an existing $IMAGE)
set -euo pipefail
cd "$(dirname "$0")/.."

ONLINE=""
[[ "${1:-}" == "--online" ]] && ONLINE="--online"
IMAGE="${IMAGE:-vey:test}"
NAME="vey-test"
VOLUME="vey-test-data"
FAILED=0

cleanup() {
    docker rm -f "$NAME" >/dev/null 2>&1 || true
    docker volume rm -f "$VOLUME" >/dev/null 2>&1 || true
}
trap cleanup EXIT
cleanup

if [[ "${SKIP_BUILD:-0}" != "1" ]]; then
    echo "== Building $IMAGE"
    docker build -q -t "$IMAGE" . >/dev/null
fi

wait_healthy() {
    for _ in $(seq 1 45); do
        status="$(docker inspect --format '{{.State.Health.Status}}' "$NAME" 2>/dev/null || echo none)"
        [[ "$status" == "healthy" ]] && return 0
        sleep 2
    done
    echo "Container did not become healthy (status: $status)"
    docker logs "$NAME" 2>&1 | tail -30
    return 1
}

# run_case <title> <smoke-test args...> -- <docker run env args...>
run_case() {
    local title="$1"; shift
    local smoke=() env=() seen=0
    for arg in "$@"; do
        if [[ "$arg" == "--" ]]; then seen=1; continue; fi
        if [[ $seen -eq 0 ]]; then smoke+=("$arg"); else env+=("$arg"); fi
    done
    echo
    echo "== $title"
    cleanup
    docker volume create "$VOLUME" >/dev/null
    if [[ -n "${SEED:-}" ]]; then
        docker run --rm -v "$VOLUME":/d -v "$PWD/tests/fixtures":/f:ro --entrypoint cp "$IMAGE" "/f/$SEED" /d/stations.yml
    fi
    local mount="${MOUNT:-/data}"
    docker run -d --name "$NAME" -v "$VOLUME":"$mount" "${env[@]}" "$IMAGE" >/dev/null
    wait_healthy || { FAILED=1; return; }
    local ip
    ip="$(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$NAME")"
    local common=(docker run --rm --network "container:$NAME" -v "$PWD/tests":/tests:ro -v "$VOLUME":"$mount":ro --entrypoint python3 "$IMAGE")
    "${common[@]}" /tests/smoke_test.py --base http://127.0.0.1:80 --data-dir "$mount" "${smoke[@]//__IP__/$ip}" || FAILED=1
    "${common[@]}" /tests/virtual_receivers.py --base http://127.0.0.1:80 $ONLINE || FAILED=1
    if [[ "$mount" != /data ]] && docker exec "$NAME" test -e /data/stations.yml; then
        echo "FAIL: favourites were created in /data although $mount is mounted"; FAILED=1
    fi
}

echo
echo "== Search error handling (fake Radio-Browser)"
docker run --rm --entrypoint python3 -v "$PWD/tests":/tests:ro "$IMAGE" /tests/test_search.py || FAILED=1
echo
echo "== YCast patches: timeouts and logo conversion (takes ~15 s)"
docker run --rm --entrypoint python3 -v "$PWD/tests":/tests:ro "$IMAGE" /tests/test_ycast_patches.py || FAILED=1

run_case "Fresh volume, DNS on" --fresh --dns-ip __IP__ $ONLINE -- -e DNS=on
run_case "Fresh volume, password" --fresh --password 'p4ss word' -- -e ADMIN_PASSWORD='p4ss word'
SEED=stations.yml run_case "Existing favourites must not be overwritten" --seeded -- -e DEBUG=on
SEED=stations.yml MOUNT=/srv/ycast/ycast/stations run_case "Old 1.x docker run command (favourites in the old folder)" --seeded --

echo
if [[ $FAILED -eq 0 ]]; then echo "ALL TESTS PASSED"; else echo "TESTS FAILED"; fi
exit $FAILED
