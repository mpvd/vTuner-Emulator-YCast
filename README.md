# vTuner-Emulator-YCast

[![CI](https://github.com/mpvd/vTuner-Emulator-YCast/actions/workflows/ci.yml/badge.svg)](https://github.com/mpvd/vTuner-Emulator-YCast/actions/workflows/ci.yml)

Bring the internet radio of your old AV receiver back – with **your own favourites**, a **web editor** and **no changes on your router**.

Image: `ghcr.io/mpvd/vtuner-emulator-ycast` (amd64, arm64, armv7, armv6 – from a Raspberry Pi to a NAS or PC)

## What is this?

Many AV receivers (Denon, Marantz, Yamaha, Onkyo, Pioneer, …) get their internet-radio list from the **vTuner** service. That
service was shut down for older devices, so the "Internet Radio" menu stays empty. This container pretends to be vTuner:

* it serves **your own favourites** (categories and stations you choose) and the huge, free
  [Radio-Browser](https://www.radio-browser.info) directory,
* it comes with a **web editor** for the favourites,
* and – optionally – a tiny **DNS server** that sends only `*.vtuner.com` to the container, so you do not have to touch your router.

The heavy lifting is done by [YCast](https://github.com/milaq/YCast) (see [Credits](#credits-and-license)).

## Features

* **Web editor** (`http://<container-ip>/admin`): reorder stations and categories with drag & drop, listen to a station in the
  browser, search Radio-Browser and add stations with one click, undo, export/import your list, optional password. Works on a phone, light and dark mode.
* **Compatibility check**: tests every address the way your *receiver* would fetch it (receivers cannot do `https://`, and many
  cannot play playlists) – so you notice a station that plays in your browser but would stay silent on the device. The last result is remembered with its age.
* **Built-in DNS server**: answers `*.vtuner.com` with the container's address and forwards everything else to your router.
* **Own IP address** in your home network (macvlan/ipvlan) – no clash with Pi-hole or any other web server on port 80.
* **`install.sh`** does the network part for you – no networking knowledge needed.
* Healthcheck, small image (about 70 MB), runs on 32-bit Raspberry Pis too.

![The web editor](docs/admin.png)

## Quick start

You need a Linux computer that is always on (Raspberry Pi, NAS, mini PC, home server) with
[Docker and the Compose plugin](https://docs.docker.com/engine/install/).

**1. Run the installer**

```bash
curl -fsSL https://raw.githubusercontent.com/mpvd/vTuner-Emulator-YCast/master/install.sh -o install.sh
bash install.sh
```

It asks a few questions (the suggested answers are fine) and then:

* detects your network (interface, address range, router),
* suggests a **free IP address** for the container (it checks that nobody uses it) – reserve it in your router if you can,
* creates a Docker network (macvlan, or ipvlan on Wi-Fi) or reuses a matching one,
* writes `docker-compose.yml` and `.env` into the folder `./vtuner-ycast` and starts the container.

You can look at everything first with `bash install.sh --dry-run`. Nothing on your router has to be changed.

**2. Set the DNS on your receiver** – see [next section](#set-up-your-receiver).

**3. Open the web editor** at `http://<container-ip>/admin` **from your phone or another computer** (the computer that runs the
container cannot reach it – a property of macvlan, see [Troubleshooting](#troubleshooting)) and edit your favourites.

## Set up your receiver

The receiver only has to learn that `vtuner.com` lives at the container. With the built-in DNS server that is one setting:

1. Open the **network settings** of the receiver (often *Setup → Network → IP address / Connection*).
2. Switch the address setting from *automatic (DHCP)* to *manual*. **Copy the values it showed before** (IP address, subnet
   mask, gateway) – the info page of the receiver shows them.
3. **DNS server 1 = the container IP**, DNS server 2 = your router's IP (so the radio still works when the container is off).
4. Save, then open *Internet Radio* (or *vTuner*). Your favourites appear under **My Stations**, the Radio-Browser directory under
   **Radiobrowser**.

**Prefer to configure your router or Pi-hole instead?** Turn the built-in DNS off (`DNS=off`) and point these names to the
container IP (or simply `*.vtuner.com` and `*.vtuner.net`):

| Receiver | Names |
| --- | --- |
| Yamaha | `radioyamaha.vtuner.com`, `radioyamaha2.vtuner.com` |
| Onkyo / Pioneer | `onkyo.vtuner.com`, `onkyo2.vtuner.com` |
| Denon / Marantz | `denon.vtuner.com`, `denon2.vtuner.com` |
| all | `logo.vtuner.net` |

With Pi-hole the wildcard is a one-liner in `/etc/dnsmasq.d/99-vtuner.conf`: `address=/vtuner.com/192.168.1.250`.

## Edit your favourites

Open `http://<container-ip>/admin`.

* Drag the **⠿** handles to reorder stations, move them between categories, or reorder categories. The order you see is the order on
  the receiver. Nothing counts until you press **Save**; the receiver shows the new list right away.
* **▶** plays a station in your browser. **Compatibility check** tests it the way the receiver would fetch it (✓ audio, ⚠ playlist or https only, ✗ error). The last result is remembered and shown at the station with its age (kept in `stations/checks.json`, faded after 30 days). A station is checked automatically when you add it or change its address; otherwise nothing runs in the background – you decide when to check again. A station that works
  in the browser but is marked *“works only via https”* will stay silent on the device – look for an `http://` address.
* **Add from Radio-Browser** searches the directory (best voted first) and adds a station to the category you select.
* **Export / Import** the list as `stations.yml`; every save keeps the previous version as `stations.yml.bak`.
* **Undo** (button or Ctrl+Z) steps back through your changes; **Discard all** throws away everything you did since the last save.
* **Password:** until you set one, everyone in your network can edit the list (the editor tells you so). Click **🔒 Password**
  in the editor to set, change or remove it – no restart, no file editing. The login user is `admin`. The password is stored as a
  hash in `stations/admin.json`; the receiver is never affected. Plain HTTP is used, so it is a latch against kids and guests, not
  protection against someone who can sniff your network.
  *Forgot it?* Delete `stations/admin.json` – the editor is open again right away.
  Alternatively fix the password in the `.env` file (`ADMIN_PASSWORD='your-password'`, then `docker compose up -d`); that value wins
  over the one from the editor and is then read-only in the editor.

The favourites are an ordinary file, `stations/stations.yml`, which you can also edit by hand:

```yaml
Jazz:
  SomaFM Sonic Universe: http://ice1.somafm.com/sonicuniverse-192-mp3
  Jazz Radio Electro Swing: http://jazz-wr04.ice.infomaniak.ch/jazz-wr04-128.mp3
Classic:
  Radio Swiss Classic: http://stream.srg-ssr.ch/m/rsc_de/mp3_128
```

The first start creates this file from a short example list.

## Manual setup

Use this for Synology, Portainer, Arcane and similar, or if you want to understand what `install.sh` does.

1. Create a Docker network that gives containers an address in your home network (adjust interface and addresses):

   ```bash
   docker network create -d macvlan --subnet=192.168.1.0/24 --gateway=192.168.1.1 -o parent=eth0 vtuner-lan
   # on Wi-Fi use:  -d ipvlan -o ipvlan_mode=l2 -o parent=wlan0
   ```

2. Get `docker-compose.yml` and `.env.example` from this repository, copy `.env.example` to `.env`, set `VEY_NETWORK`,
   `VEY_IP` (a free address **outside** the range your router hands out by DHCP) and the other values.
3. `docker compose up -d`

Without your own IP address you can map ports instead, if ports 80 and 53 are free on the host
(Ubuntu's `systemd-resolved` often occupies 53):

```bash
docker run -d --name vtuner-ycast --restart unless-stopped -v "$PWD/stations":/data \
  -p 80:80 -p 53:53/udp -p 53:53/tcp -e DNS=on -e VEY_IP=<LAN address of this computer> \
  ghcr.io/mpvd/vtuner-emulator-ycast:latest
```

## Configuration

Settings are environment variables (`.env` for Compose).

| Variable | Default | Meaning |
| --- | --- | --- |
| `VEY_IMAGE` | `ghcr.io/mpvd/vtuner-emulator-ycast:latest` | image to run (Compose only) |
| `VEY_NETWORK` | – | name of the macvlan/ipvlan network (Compose only) |
| `VEY_IP` | – | the container's address; also the address the DNS server hands out |
| `DNS` | `off` (`install.sh` suggests `on`) | `on` starts the DNS server for `*.vtuner.com` / `*.vtuner.net` |
| `DNS_UPSTREAM` | detected, else `1.1.1.1` | where all other DNS questions go (`install.sh` uses your router) |
| `ADMIN_PASSWORD` | empty | fixed password for `/admin` (user `admin`); wins over a password set in the editor |
| `PORT` | `80` | port of YCast and the web editor |
| `CONFIG` | `/data/stations.yml` | favourites file inside the `/data` volume |
| `DEBUG` | `off` | `on` = verbose log, including every DNS query |

## Troubleshooting

* **The computer running Docker cannot open the web editor.** That is how macvlan/ipvlan works: a host cannot talk to its own
  containers on that network. Use another device (phone, laptop). Everything else in your network can reach it.
* **Wi-Fi:** most access points drop the extra MAC addresses macvlan creates. `install.sh` picks **ipvlan** on Wi-Fi
  automatically; with a manual setup use `-d ipvlan`. A wired connection is more reliable for a 24/7 service anyway.
* **IP address conflict / the address stops working.** Pick an address your router does not hand out by DHCP, or reserve it
  there. `install.sh` suggests addresses at the top of your range (`.250` downwards).
* **The receiver is silent after the container was switched off.** Without DNS server 2 (the router) the receiver cannot resolve
  any name while the container is down. Enter your router as DNS server 2.
* **A station plays in the browser but not on the receiver.** Receivers do not speak `https://`. Use the **Compatibility check**
  and look for an `http://` address of the same station. Playlist files (`.m3u`, `.pls`) and HLS (`.m3u8`) do not work either.
* **Check the log:** `docker compose logs -f` (or `docker logs vtuner-ycast`). Set `DEBUG=on` to see every request.
* **`exec format error`** (old images only supported one CPU type) is gone: the image now exists for amd64, arm64, armv7 and armv6.

## Upgrading from 1.2 / Docker Hub

The old image `mpvd/vtuner-emulator-ycast` on Docker Hub (last updated 2020, ARM only) is no longer maintained. To move over:

1. Stop and remove the old container.
2. Run `install.sh`, then copy your old list (`/home/vtuner/stations.yml`) to `./vtuner-ycast/stations/stations.yml` (or use
   **Import** in the web editor).
3. The favourites folder inside the container is now `/data` (was `/srv/ycast/ycast/stations`). The old `build.sh` and `run.sh`
   are gone – `docker compose` replaces them.

## How this was tested

* **Real hardware:** a Denon receiver (up to version 1.2, with real use). I no longer own a receiver, so 2.0 could not be tried on a
  device.
* **Same answers as 1.2:** the receiver-facing code is the same YCast as in 1.2 (checked file by file: only the Radio-Browser fix,
  a debug `print` and a few small patches differ). In CI the **old 1.2 image runs next to the new one** (under QEMU) with the
  same favourites, and every receiver request has to be answered byte for byte alike.
* **Virtual receivers:** three simulated devices (Denon/Marantz, Yamaha, Onkyo/Pioneer) log in and walk the whole menu tree with the
  paging style of their vendor. They check that every page is valid XML, that all links stay on the vTuner host name, that
  paging is complete and that the order of your favourites is kept. Real Yamaha or Onkyo traces were not available – the request
  patterns come from YCast's documentation. **If you own one of these receivers, please tell me whether it works
  ([open an issue](https://github.com/mpvd/vTuner-Emulator-YCast/issues)).**
* The installer is tested in CI against a dummy network interface (macvlan and ipvlan), and on a real home network.

## Development

```bash
docker build -t vey:test .
tests/run_tests.sh --online     # builds, starts the container in three variants and runs all tests (needs Docker only)
bash install.sh --print-compose # must equal docker-compose.yml (checked in CI)
```

CI (`.github/workflows/ci.yml`) runs shellcheck, all tests, the installer test and the 1.2 comparison for every push. Pushes to
`master` publish the image to GHCR (`latest` and the number in `VERSION`) for all four architectures.

Releases: push a tag like `v2.1` – the CI creates the GitHub release from `.github/release-notes/2.1.md` (no API token needed).
CI logs can only be read when logged in to GitHub, so a failing test run also prints its failing lines as an annotation on the job.

Layout: `Dockerfile`, `docker/` (entrypoint, healthcheck, YCast patches), `vey/` (starter and web editor), `install.sh`, `tests/`.

## Credits and license

* **[YCast](https://github.com/milaq/YCast)** by Micha LaQua (GPLv3) does the vTuner emulation. The image contains the upstream commit
  `f349a26` (Dec 2020; upstream is no longer maintained, so it is pinned) with small patches (`docker/patch_ycast.py`): timeouts for Radio-Browser and station-logo requests (upstream waits forever when such a server hangs), Pillow
  10+ compatibility for station logos and a regular-expression warning.
* **License:** GPL-3.0-or-later, like YCast (see [LICENSE](LICENSE)).
* Inspired by [netraams/ycast-docker](https://hub.docker.com/r/netraams/ycast-docker).
* Web editor drag & drop: [SortableJS](https://github.com/SortableJS/Sortable) (MIT), DNS: [dnsmasq](https://thekelleys.org.uk/dnsmasq/doc.html) (GPL),
  station directory: [Radio-Browser](https://www.radio-browser.info).
* This code is distributed in the hope that it will be useful, but without any warranty. Use it at your own risk.

## Release notes

* **2.0** – a new major version, because the way you install and run it changed: image on GHCR instead of Docker Hub, favourites in `/data`,
  `install.sh` and `docker compose` instead of `build.sh`/`run.sh` (see [Upgrading](#upgrading-from-12--docker-hub)). New: web editor with drag & drop, station preview, Radio-Browser search and compatibility check · built-in DNS server for
  `*.vtuner.com` · `install.sh` sets up an own LAN address (macvlan/ipvlan) · multi-arch image (amd64, arm64, armv7, armv6) on GHCR ·
  reproducible build (YCast pinned, no more missing `ycast/` folder) · fixes: Radio-Browser logos with current Pillow, station lookup by id ·
  example list cleaned of dead streams · automated tests incl. comparison with 1.2
* 1.2 – Included new API for Radio Browser based on YCast 1.1.0 and small optimizations
* 1.1 – Reduced size, healthcheck implemented, optimized folder structure, VERSION file integrated
* 1.0 – Initial build, YCast 1.0.0
