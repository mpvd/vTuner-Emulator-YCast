# vTuner-Emulator-YCast

[![CI](https://github.com/mpvd/vTuner-Emulator-YCast/actions/workflows/ci.yml/badge.svg)](https://github.com/mpvd/vTuner-Emulator-YCast/actions/workflows/ci.yml)

**The "Internet Radio" menu of your Denon, Marantz, Yamaha, Onkyo or Pioneer receiver went empty when vTuner shut down?
This container brings it back – with your own favourites.** It pretends to be vTuner and is based on
[YCast](https://github.com/milaq/YCast).

* 🎛️ **Web editor for your favourites** – drag & drop, listen in the browser, add stations from the free
  [Radio-Browser](https://www.radio-browser.info) directory, check if your receiver can play a station. Works on a phone.
* 🚀 **Installed with one command** – `install.sh` finds your network, picks a free IP address and starts the container.
* 🧭 **Built-in DNS server – no changes on your router.** The only setting on the receiver:
  **enter the container IP as its DNS server.**
* 📦 Runs on a Raspberry Pi, NAS or PC (amd64, arm64, armv7, armv6). Image: `ghcr.io/mpvd/vtuner-emulator-ycast`
  or `mpvd/vtuner-emulator-ycast` on Docker Hub

![The web editor in dark mode, showing the result of the compatibility check](docs/editor.png)

## Quick start

You need a Linux computer that is always on (Raspberry Pi, NAS, mini PC) with
[Docker and the Compose plugin](https://docs.docker.com/engine/install/).

**1. Install** – the suggested answers are fine; `--dry-run` shows everything first.

```bash
curl -fsSL https://raw.githubusercontent.com/mpvd/vTuner-Emulator-YCast/master/install.sh -o install.sh
bash install.sh
```

At the end it shows the **container IP** (e.g. `192.168.1.250`) – you need it in the next two steps.
Reserve this address in your router if you can.

**2. Set the DNS server on your receiver** – this is the one setting that makes it work:

1. Open the **network settings** of the receiver (often *Setup → Network → IP address / Connection*).
2. Switch from *automatic (DHCP)* to *manual*. **Copy the values it showed before** (IP address, subnet mask, gateway).
3. **DNS server 1 = the container IP**, DNS server 2 = your router (so the receiver still works when the container is off).
4. Save, open *Internet Radio*: your favourites are under **My Stations**, the Radio-Browser directory under **Radiobrowser**.

**3. Edit your favourites** at `http://<container-ip>/admin` – from your phone or another computer, *not* from the computer
running the container (see [Troubleshooting](#troubleshooting)).

<details>
<summary>Prefer to use your router or Pi-hole instead of the built-in DNS server?</summary>

Set `DNS=off` in `.env` and point these names to the container IP (or simply `*.vtuner.com` and `*.vtuner.net`):

| Receiver | Names |
| --- | --- |
| Yamaha | `radioyamaha.vtuner.com`, `radioyamaha2.vtuner.com` |
| Onkyo / Pioneer | `onkyo.vtuner.com`, `onkyo2.vtuner.com` |
| Denon / Marantz | `denon.vtuner.com`, `denon2.vtuner.com` |
| all | `logo.vtuner.net` |

With Pi-hole this is one line in `/etc/dnsmasq.d/99-vtuner.conf`: `address=/vtuner.com/192.168.1.250`.
</details>

## The web editor

<p>
<img src="docs/search.png" alt="Searching the Radio-Browser directory" width="70%">
<img src="docs/phone.png" alt="The web editor on a phone" width="25%">
</p>

* **Drag the ⠿ handles** to reorder stations and categories – that is the order on the receiver. **Save** makes it live.
* **▶** plays a station in your browser. **Add from Radio-Browser** searches the directory (best voted first).
* **Compatibility check** fetches a station the way your *receiver* would: ✓ plays, ⚠ playlist or https only, ✗ error.
  Receivers cannot play `https://` or playlists (`.m3u`, `.pls`, `.m3u8`) – a station that plays in the browser may stay
  silent on the device. New or changed stations are checked automatically; the result is remembered.
* **Undo** (Ctrl+Z), **Discard all**, **Export / Import** of the list; each save keeps the previous version as `stations.yml.bak`.
* **🔒 Password:** until you set one, everyone in your network can edit the list. Set, change or remove it right in the
  editor (user `admin`). Forgot it? Delete `stations/admin.json`. Plain HTTP – it keeps out kids and guests, not attackers.
  A password in `.env` (`ADMIN_PASSWORD`) wins over the one from the editor.

The favourites are a plain file, `stations/stations.yml`, which you can also edit by hand:

```yaml
Jazz:
  SomaFM Sonic Universe: http://ice1.somafm.com/sonicuniverse-192-mp3
Classic:
  Radio Swiss Classic: http://stream.srg-ssr.ch/m/rsc_de/mp3_128
```

## Manual setup and configuration

<details>
<summary>Without <code>install.sh</code> (Synology, Portainer, Arcane …)</summary>

1. Create a Docker network that gives containers their own address in your home network:

   ```bash
   docker network create -d macvlan --subnet=192.168.1.0/24 --gateway=192.168.1.1 -o parent=eth0 vtuner-lan
   # on Wi-Fi:  -d ipvlan -o ipvlan_mode=l2 -o parent=wlan0
   ```

2. Get `docker-compose.yml` and `.env.example`, copy `.env.example` to `.env`, set `VEY_NETWORK` and `VEY_IP`
   (a free address **outside** your router's DHCP range).
3. `docker compose up -d`

Without an own IP address you can map the ports, if 80 and 53 are free on the host (`systemd-resolved` often uses 53):

```bash
docker run -d --name vtuner-ycast --restart unless-stopped -v "$PWD/stations":/data \
  -p 80:80 -p 53:53/udp -p 53:53/tcp -e DNS=on -e VEY_IP=<LAN address of this computer> \
  ghcr.io/mpvd/vtuner-emulator-ycast:latest
```
</details>

Settings are environment variables (`.env` for Compose):

| Variable | Default | Meaning |
| --- | --- | --- |
| `VEY_IP` | – | the container's address; also the answer of the DNS server |
| `VEY_NETWORK` | – | name of the macvlan/ipvlan network (Compose only) |
| `VEY_IMAGE` | `ghcr.io/mpvd/vtuner-emulator-ycast:latest` | image to run (Compose only) |
| `DNS` | `off` (`install.sh`: `on`) | `on` = DNS server for `*.vtuner.com` / `*.vtuner.net` |
| `DNS_UPSTREAM` | detected, else `1.1.1.1` | where all other DNS questions go (`install.sh`: your router) |
| `ADMIN_PASSWORD` | empty | fixed password for `/admin` (user `admin`) |
| `PORT` | `80` | port of YCast and the web editor |
| `CONFIG` | `/data/stations.yml` | favourites file inside the `/data` volume |
| `DEBUG` | `off` | `on` = verbose log, including every DNS query |

## Troubleshooting

* **The computer running Docker cannot open the editor** – normal for macvlan/ipvlan: a host cannot reach its own
  containers there. Use your phone or another computer.
* **Wi-Fi:** access points drop the extra MAC addresses of macvlan, so `install.sh` uses ipvlan there. Cable is more reliable.
* **The address stops working** – it collides with your router's DHCP. Reserve it or pick one outside the DHCP range.
* **The receiver is silent when the container is off** – enter your router as DNS server 2.
* **A station plays in the browser but not on the receiver** – run the **Compatibility check** and look for an `http://`
  address of that station.
* **Log:** `docker compose logs -f`; `DEBUG=on` shows every request.

## Upgrading from 1.2 / Docker Hub

**Your old `docker run` command keeps working.** Since 2.0.1 the image finds your favourites in the old folder
(`/srv/ycast/ycast/stations`), so pulling the new image and re-creating the container is enough – and you get the web
editor at `http://<docker-host>/admin`:

```bash
docker pull mpvd/vtuner-emulator-ycast:latest
docker rm -f vtuner-ycast
# then start it with your old command, e.g.
docker run -d --name vtuner-ycast -v /home/vtuner/:/srv/ycast/ycast/stations/ -p 80:80 --restart unless-stopped mpvd/vtuner-emulator-ycast:latest
```

The image is the same on Docker Hub (`mpvd/vtuner-emulator-ycast`) and GHCR (`ghcr.io/mpvd/vtuner-emulator-ycast`).
For the built-in DNS server and an own IP address, switch to `install.sh` and copy your `/home/vtuner/stations.yml` to
`./vtuner-ycast/stations/stations.yml` (or use **Import** in the editor). `build.sh` and `run.sh` are gone.

## How it was tested

Version 1.2 ran for years on a real Denon receiver. I no longer own one, so 2.0 is tested automatically: the receiver side is
the same YCast as in 1.2, and in CI **the old 1.2 image must answer every receiver request byte for byte like the new one**.
Simulated Denon/Marantz, Yamaha and Onkyo/Pioneer receivers walk the whole menu, and the installer is tested on macvlan and
ipvlan. **Do you own a Yamaha, Onkyo or Pioneer? Please tell me whether it works
([open an issue](https://github.com/mpvd/vTuner-Emulator-YCast/issues)).**

<details>
<summary>Development</summary>

```bash
docker build -t vey:test .
tests/run_tests.sh --online      # builds, starts the container in three variants, runs all tests
bash install.sh --print-compose  # must equal docker-compose.yml
```

CI runs shellcheck, all tests, the installer test and the 1.2 comparison on every push; pushes to `master` publish the image
to GHCR (`latest` and the number in `VERSION`). Docker Hub gets a copy of each release (description: `docs/dockerhub.md`):
`docker buildx imagetools create -t mpvd/vtuner-emulator-ycast:<version> -t mpvd/vtuner-emulator-ycast:latest ghcr.io/mpvd/vtuner-emulator-ycast:<version>`.
A tag like `v2.1` creates the GitHub release from
`.github/release-notes/2.1.md`. Failing test lines also show up as an annotation, readable without logging in.

Layout: `Dockerfile`, `docker/` (entrypoint, healthcheck, YCast patches), `vey/` (starter and web editor), `install.sh`, `tests/`.
</details>

## Credits and license

* [YCast](https://github.com/milaq/YCast) by Micha LaQua does the vTuner emulation – pinned to commit `f349a26` (upstream is
  no longer maintained) with small patches in `docker/patch_ycast.py` (timeouts, current Pillow).
* [SortableJS](https://github.com/SortableJS/Sortable) (MIT), [dnsmasq](https://thekelleys.org.uk/dnsmasq/doc.html) (GPL),
  station directory [Radio-Browser](https://www.radio-browser.info). Inspired by
  [netraams/ycast-docker](https://hub.docker.com/r/netraams/ycast-docker).
* **License:** GPL-3.0-or-later, like YCast ([LICENSE](LICENSE)). No warranty – use at your own risk.

## Release notes

* **[2.0.1](https://github.com/mpvd/vTuner-Emulator-YCast/releases/tag/v2.0.1)** – old 1.x `docker run` commands keep
  working (favourites in the old folder are found); image on Docker Hub again; readable links in dark mode.
* **[2.0](https://github.com/mpvd/vTuner-Emulator-YCast/releases/tag/v2.0)** – web editor, compatibility check, built-in
  DNS server, `install.sh`, multi-arch image on GHCR, automated tests. New way to install (see
  [Upgrading](#upgrading-from-12--docker-hub)).
* 1.2 – new Radio-Browser API (YCast 1.1.0) · 1.1 – smaller image, healthcheck · 1.0 – first build, YCast 1.0.0
