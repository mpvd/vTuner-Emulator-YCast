# vTuner-Emulator-YCast

**The "Internet Radio" menu of your Denon, Marantz, Yamaha, Onkyo or Pioneer receiver went empty when vTuner shut down?
This container brings it back – with your own favourites.** Based on [YCast](https://github.com/milaq/YCast).

* 🎛️ **Web editor for your favourites** – drag & drop, listen in the browser, add stations from
  [Radio-Browser](https://www.radio-browser.info), check if your receiver can play a station.
* 🚀 **Installed with one command** – `install.sh` finds your network, picks a free IP address and starts the container.
* 🧭 **Built-in DNS server – no changes on your router.** The only setting on the receiver:
  **enter the container IP as its DNS server.**
* 📦 amd64, arm64, armv7, armv6 – Raspberry Pi, NAS or PC. Same image as `ghcr.io/mpvd/vtuner-emulator-ycast`.

![The web editor](https://raw.githubusercontent.com/mpvd/vTuner-Emulator-YCast/master/docs/editor.png)

## Quick start

```bash
curl -fsSL https://raw.githubusercontent.com/mpvd/vTuner-Emulator-YCast/master/install.sh -o install.sh
bash install.sh
```

Then set **DNS server 1 = the container IP** (DNS server 2 = your router) in the network settings of the receiver, and
edit your favourites at `http://<container-ip>/admin`.

## Updating from 1.x

Your old `docker run` command keeps working – the favourites in `/srv/ycast/ycast/stations` are found, and you get the
web editor at `http://<docker-host>/admin`:

```bash
docker pull mpvd/vtuner-emulator-ycast:latest
docker rm -f vtuner-ycast
docker run -d --name vtuner-ycast -v /home/vtuner/:/srv/ycast/ycast/stations/ -p 80:80 --restart unless-stopped mpvd/vtuner-emulator-ycast:latest
```

**Full documentation, manual setup and troubleshooting:** https://github.com/mpvd/vTuner-Emulator-YCast
· Issues and feedback (especially from Yamaha, Onkyo and Pioneer owners): https://github.com/mpvd/vTuner-Emulator-YCast/issues
