#!/usr/bin/env bash
# install.sh - set up vTuner-Emulator-YCast in Docker with its own IP address in your home network.
#
#   curl -fsSL https://raw.githubusercontent.com/mpvd/vTuner-Emulator-YCast/master/install.sh -o install.sh
#   bash install.sh
#
# What it does: finds your network, picks a free IP address for the container, creates a macvlan
# (or, on Wi-Fi, ipvlan) Docker network, writes docker-compose.yml + .env and starts the container.
# Needs: Docker with the Compose plugin (v2), the "ip" and "ping" commands. Linux only.
set -euo pipefail

DEFAULT_IMAGE="ghcr.io/mpvd/vtuner-emulator-ycast:latest"
CONTAINER="vtuner-ycast"

DIR="./vtuner-ycast"
IMAGE="$DEFAULT_IMAGE"
IP=""
PARENT=""
DRIVER=""
NETWORK=""
DNS=""
PASSWORD=""
PASSWORD_SET=0
ASSUME_YES=0
DRY_RUN=0
PRINT_COMPOSE=0

usage() {
    cat <<'EOF'
Usage: bash install.sh [options]

  --dir DIR            where to put docker-compose.yml, .env and the favourites (default: ./vtuner-ycast)
  --ip IP              IP address for the container (default: a free one is suggested)
  --parent IFACE       network interface to attach to (default: the one with your default route)
  --driver macvlan|ipvlan   Docker network driver (default: macvlan, ipvlan on Wi-Fi)
  --network NAME       name of the Docker network to use or create (default: reuse a matching one, else vtuner-lan)
  --dns on|off         built-in DNS server that points *.vtuner.com to the container (default: on)
  --password PW        password for the web editor (default: none)
  --image IMAGE        container image (default: ghcr.io/mpvd/vtuner-emulator-ycast:latest)
  --yes                do not ask questions, use detected values / the given options
  --dry-run            only show what would be done
  --print-compose      print docker-compose.yml and exit
  -h, --help           this help
EOF
}

say() { printf '%s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

compose_file() {
    cat <<'EOF'
services:
  vtuner-ycast:
    image: ${VEY_IMAGE}
    container_name: vtuner-ycast
    restart: unless-stopped
    env_file: .env
    volumes:
      - ./stations:/data
    networks:
      lan:
        ipv4_address: ${VEY_IP}

networks:
  lan:
    external: true
    name: ${VEY_NETWORK}
EOF
}

# ---------------------------------------------------------------- options
need_value() { [[ $# -ge 2 && -n "$2" ]] || die "Option $1 needs a value (see --help)"; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dir)      need_value "$@"; DIR="$2"; shift 2 ;;
        --ip)       need_value "$@"; IP="$2"; shift 2 ;;
        --parent)   need_value "$@"; PARENT="$2"; shift 2 ;;
        --driver)   need_value "$@"; DRIVER="$2"; shift 2 ;;
        --network)  need_value "$@"; NETWORK="$2"; shift 2 ;;
        --dns)      need_value "$@"; DNS="$2"; shift 2 ;;
        --password) [[ $# -ge 2 ]] || die "Option --password needs a value"; PASSWORD="$2"; PASSWORD_SET=1; shift 2 ;;
        --image)    need_value "$@"; IMAGE="$2"; shift 2 ;;
        --yes|-y)   ASSUME_YES=1; shift ;;
        --dry-run)  DRY_RUN=1; shift ;;
        --print-compose) PRINT_COMPOSE=1; shift ;;
        -h|--help)  usage; exit 0 ;;
        *)          usage >&2; die "Unknown option: $1" ;;
    esac
done

if [[ $PRINT_COMPOSE -eq 1 ]]; then
    compose_file
    exit 0
fi

case "$DRIVER" in ""|macvlan|ipvlan) ;; *) die "--driver must be macvlan or ipvlan" ;; esac
case "$DNS" in ""|on|off) ;; *) die "--dns must be on or off" ;; esac
if [[ "$PASSWORD" == *"'"* ]]; then die "The password must not contain a single quote (')"; fi
if [[ $ASSUME_YES -eq 0 && ! -t 0 ]]; then
    die "No terminal for questions. Run it in a terminal, or add --yes to accept the detected values."
fi

# ---------------------------------------------------------------- helpers
ask_yes_no() { # ask_yes_no "question" default(y|n)
    local answer default="$2" hint="[Y/n]"
    [[ "$default" == "n" ]] && hint="[y/N]"
    if [[ $ASSUME_YES -eq 1 ]]; then [[ "$default" == "y" ]]; return; fi
    read -r -p "$1 $hint " answer
    answer="${answer:-$default}"
    [[ "$answer" =~ ^[Yy] ]]
}

ip2int() {
    local a b c d
    IFS=. read -r a b c d <<<"$1"
    echo $(( (a << 24) | (b << 16) | (c << 8) | d ))
}

int2ip() {
    echo "$(( ($1 >> 24) & 255 )).$(( ($1 >> 16) & 255 )).$(( ($1 >> 8) & 255 )).$(( $1 & 255 ))"
}

valid_ip() { [[ "$1" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] && [[ ! "$1" =~ (^|\.)(25[6-9]|2[6-9][0-9]|[3-9][0-9]{2})(\.|$) ]]; }

# ---------------------------------------------------------------- pre-flight checks
command -v docker >/dev/null 2>&1 || die "Docker is not installed. See https://docs.docker.com/engine/install/"
docker compose version >/dev/null 2>&1 || die "The Docker Compose plugin (v2) is missing. See https://docs.docker.com/compose/install/"
docker info >/dev/null 2>&1 || die "Cannot talk to Docker. Try 'sudo bash install.sh' or add your user to the 'docker' group."
command -v ip >/dev/null 2>&1 || die "The 'ip' command is missing (package iproute2)."
command -v ping >/dev/null 2>&1 || die "The 'ping' command is missing (package iputils-ping)."

# ---------------------------------------------------------------- detect the network
if [[ -z "$PARENT" ]]; then
    PARENT="$(ip -4 route show default 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "dev") { print $(i + 1); exit }}')"
    [[ -n "$PARENT" ]] || die "No default route found - are you connected to a network? (or pass --parent IFACE)"
fi
[[ -e "/sys/class/net/$PARENT" ]] || die "Network interface '$PARENT' does not exist."

CIDR="$(ip -4 -o addr show dev "$PARENT" scope global 2>/dev/null | awk '{print $4; exit}')"
[[ -n "$CIDR" ]] || die "Interface '$PARENT' has no IPv4 address."
HOST_IP="${CIDR%/*}"
PREFIX="${CIDR#*/}"
if (( PREFIX < 16 || PREFIX > 29 )); then
    die "Unusual network size /$PREFIX on $PARENT - please set it up by hand (see README, 'Manual setup')."
fi
HOST_INT="$(ip2int "$HOST_IP")"
MASK=$(( (0xFFFFFFFF << (32 - PREFIX)) & 0xFFFFFFFF ))
NET_INT=$(( HOST_INT & MASK ))
BCAST_INT=$(( NET_INT | (~MASK & 0xFFFFFFFF) ))
SUBNET="$(int2ip "$NET_INT")/$PREFIX"
GATEWAY="$(ip -4 route show default dev "$PARENT" 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "via") { print $(i + 1); exit }}')"
[[ -n "$GATEWAY" ]] || GATEWAY="$(int2ip $(( NET_INT + 1 )))"

WIRELESS=0
if [[ -d "/sys/class/net/$PARENT/wireless" || -d "/sys/class/net/$PARENT/phy80211" ]]; then WIRELESS=1; fi
if [[ -z "$DRIVER" ]]; then
    if [[ $WIRELESS -eq 1 ]]; then
        DRIVER="ipvlan"
        DRIVER_WHY="$PARENT is Wi-Fi, and most Wi-Fi access points drop macvlan's extra MAC addresses"
    else
        DRIVER="macvlan"
        DRIVER_WHY="$PARENT is a wired connection"
    fi
else
    DRIVER_WHY="chosen by you"
fi

say "Detected: interface $PARENT, network $SUBNET, router $GATEWAY, this computer $HOST_IP"
say "Network driver: $DRIVER ($DRIVER_WHY)"

# ---------------------------------------------------------------- Docker network
find_network() {
    local name parent subnets
    while read -r name; do
        parent="$(docker network inspect -f '{{index .Options "parent"}}' "$name" 2>/dev/null || true)"
        subnets="$(docker network inspect -f '{{range .IPAM.Config}}{{.Subnet}} {{end}}' "$name" 2>/dev/null || true)"
        if [[ "$parent" == "$PARENT" && " $subnets" == *" $SUBNET "* ]]; then
            echo "$name"
            return 0
        fi
    done < <(docker network ls --filter driver=macvlan --filter driver=ipvlan --format '{{.Name}}')
    return 1
}

CREATE_NETWORK=0
if [[ -n "$NETWORK" ]]; then
    if docker network inspect "$NETWORK" >/dev/null 2>&1; then
        say "Using your existing Docker network '$NETWORK'."
    else
        CREATE_NETWORK=1
    fi
else
    if found="$(find_network)"; then
        NETWORK="$found"
        say "Reusing the existing Docker network '$NETWORK' (same interface and subnet)."
    else
        NETWORK="vtuner-lan"
        if docker network inspect "$NETWORK" >/dev/null 2>&1; then
            die "A Docker network named '$NETWORK' exists but does not match $PARENT / $SUBNET. Use --network NAME."
        fi
        CREATE_NETWORK=1
    fi
fi

# ---------------------------------------------------------------- choose a free IP address
DOCKER_IPS=" $(
    for id in $(docker ps -q); do
        docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' "$id"
    done | tr '\n' ' '
) "

ip_in_use() {
    local candidate="$1" neighbour
    [[ "$candidate" == "$HOST_IP" || "$candidate" == "$GATEWAY" ]] && return 0
    [[ "$DOCKER_IPS" == *" $candidate "* ]] && return 0
    ping -c 1 -W 1 "$candidate" >/dev/null 2>&1 && return 0
    neighbour="$(ip neigh show "$candidate" dev "$PARENT" 2>/dev/null || true)"
    [[ "$neighbour" == *lladdr* ]] && return 0
    return 1
}

in_subnet() {
    local n
    n="$(ip2int "$1")"
    (( (n & MASK) == NET_INT && n > NET_INT && n < BCAST_INT ))
}

suggest_ip() {
    local start=$(( BCAST_INT - 5 )) i candidate
    for (( i = 0; i < 50; i++ )); do
        (( start - i > NET_INT + 1 )) || break
        candidate="$(int2ip $(( start - i )))"
        if ! ip_in_use "$candidate"; then
            echo "$candidate"
            return 0
        fi
    done
    return 1
}

if [[ -n "$IP" ]]; then
    valid_ip "$IP" || die "'$IP' is not a valid IPv4 address."
    in_subnet "$IP" || die "$IP is not inside your network $SUBNET."
    ip_in_use "$IP" && die "$IP is already in use."
else
    SUGGESTED="$(suggest_ip)" || die "Could not find a free address near the end of $SUBNET - pass one with --ip."
    if [[ $ASSUME_YES -eq 1 ]]; then
        IP="$SUGGESTED"
    else
        say
        say "The container needs its own IP address in your network."
        say "Suggested: $SUGGESTED (nobody answered there). If your router hands out addresses by DHCP,"
        say "reserve or exclude this address in the router so it is never given to another device."
        while true; do
            read -r -p "IP address for the container [$SUGGESTED]: " IP
            IP="${IP:-$SUGGESTED}"
            if ! valid_ip "$IP" || ! in_subnet "$IP"; then
                say "  '$IP' is not a usable address inside $SUBNET."
            elif ip_in_use "$IP"; then
                say "  $IP is already in use - choose another one."
            else
                break
            fi
        done
    fi
fi
say "Container IP: $IP"

# ---------------------------------------------------------------- remaining questions
if [[ -z "$DNS" ]]; then
    if [[ $ASSUME_YES -eq 1 ]]; then
        DNS="on"
    else
        say
        say "Built-in DNS server: your receiver asks it for *.vtuner.com and gets this container's address."
        say "Then nothing has to be changed on your router - you only enter the container IP as DNS on the receiver."
        if ask_yes_no "Turn the built-in DNS server on?" y; then DNS="on"; else DNS="off"; fi
    fi
fi

if [[ $PASSWORD_SET -eq 0 && $ASSUME_YES -eq 0 ]]; then
    say
    read -r -s -p "Password for the web editor (empty = none for now; you can set one later in the editor): " PASSWORD
    echo
    if [[ "$PASSWORD" == *"'"* ]]; then die "The password must not contain a single quote (')"; fi
fi

# ---------------------------------------------------------------- summary / dry run
say
say "Summary"
say "  folder:        $DIR"
say "  image:         $IMAGE"
say "  network:       $NETWORK ($([[ $CREATE_NETWORK -eq 1 ]] && echo "will be created: $DRIVER on $PARENT, $SUBNET" || echo "existing"))"
say "  container IP:  $IP"
say "  DNS server:    $DNS (other names are forwarded to your router $GATEWAY)"
say "  password:      $([[ -n "$PASSWORD" ]] && echo "set" || echo "none")"
if [[ $DRY_RUN -eq 1 ]]; then
    say
    say "Dry run - nothing was changed."
    exit 0
fi
if [[ $ASSUME_YES -eq 0 ]]; then
    say
    ask_yes_no "Go ahead?" y || die "Aborted - nothing was changed."
fi

# ---------------------------------------------------------------- do it
if [[ $CREATE_NETWORK -eq 1 ]]; then
    net_args=(network create -d "$DRIVER" --subnet "$SUBNET" --gateway "$GATEWAY" -o "parent=$PARENT")
    [[ "$DRIVER" == "ipvlan" ]] && net_args+=(-o ipvlan_mode=l2)
    net_args+=("$NETWORK")
    docker "${net_args[@]}" >/dev/null
    say "Created Docker network '$NETWORK'."
fi

mkdir -p "$DIR/stations"
if [[ -f "$DIR/.env" ]]; then
    [[ $ASSUME_YES -eq 0 ]] || die "$DIR/.env already exists - remove it or choose another --dir."
    ask_yes_no "$DIR/.env already exists. Overwrite it?" n || die "Aborted - nothing else was changed."
fi
compose_file >"$DIR/docker-compose.yml"
{
    echo "# Written by install.sh - see the README for all settings."
    echo "VEY_IMAGE='$IMAGE'"
    echo "VEY_NETWORK='$NETWORK'"
    echo "VEY_IP='$IP'"
    echo "# on = answer *.vtuner.com with the container's IP (receiver uses the container as DNS server)"
    echo "DNS='$DNS'"
    echo "# where all other DNS questions go (your router; use your Pi-hole here if you have one)"
    echo "DNS_UPSTREAM='$GATEWAY'"
    echo "# fixed password for the web editor (user: admin); empty = none (you can set one in the editor itself)"
    echo "ADMIN_PASSWORD='$PASSWORD'"
    echo "DEBUG='off'"
} >"$DIR/.env"
chmod 600 "$DIR/.env"

cd "$DIR"
if [[ "$IMAGE" == ghcr.io/* ]]; then
    say "Downloading the image ..."
    docker compose pull --quiet
fi
docker compose up -d

say "Waiting for the container to start ..."
status="starting"
for _ in $(seq 1 30); do
    status="$(docker inspect -f '{{.State.Health.Status}}' "$CONTAINER" 2>/dev/null || echo none)"
    [[ "$status" == "healthy" ]] && break
    sleep 2
done
if [[ "$status" != "healthy" ]]; then
    docker compose logs --tail 30 || true
    die "The container did not become healthy (status: $status). See the log above."
fi

# ---------------------------------------------------------------- done
cat <<EOF

==============================================================================
 vTuner-Emulator-YCast is running.

 Container IP : $IP
 Web editor   : http://$IP/admin    (user: admin$([[ -n "$PASSWORD" ]] || echo ", no password"))
                Open it from your phone or another computer - this computer ($HOST_IP)
                cannot reach the container itself (a property of macvlan/ipvlan).

 On your receiver (network settings):
EOF
if [[ "$DNS" == "on" ]]; then
    cat <<EOF
   - switch the DNS setting from automatic to manual
   - DNS server 1 = $IP
   - DNS server 2 = $GATEWAY   (your router - so the receiver still works if the container is off)
   Keep all other values (IP, mask, gateway) as they are. Then open "Internet Radio" on the receiver.
EOF
else
    cat <<EOF
   - the built-in DNS server is off, so make these names point to $IP in your router / Pi-hole:
       radioyamaha.vtuner.com  radioyamaha2.vtuner.com  onkyo.vtuner.com  onkyo2.vtuner.com
       denon.vtuner.com  denon2.vtuner.com  logo.vtuner.net   (or simply *.vtuner.com)
EOF
fi
cat <<EOF

 Manage it  : cd $DIR && docker compose logs -f | docker compose restart | docker compose down
 Favourites : $DIR/stations/stations.yml (edit in the web editor)
EOF
if [[ $CREATE_NETWORK -eq 1 ]]; then
    echo " Uninstall  : docker compose down, then: docker network rm $NETWORK"
fi
echo "=============================================================================="
