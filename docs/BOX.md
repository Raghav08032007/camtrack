# CamTrack Box

For whoever prepares a box for a shop (CamTrack staff or an installer), and for the shop owner who pairs it.
Status: **EXPERIMENTAL** (Phase 11). The software is tested; no physical box has been tested yet (section 6).

A CamTrack Box is a small Linux computer at the shop: a mini PC, or a Raspberry Pi 5 running 64-bit Raspberry Pi OS
or Debian/Ubuntu. It runs the CamTrack edge agent, which reads the shop's cameras on the local network, finds events
and sends them to the CamTrack server. Footage and clips stay on the box, in `/var/lib/camtrack`.

## 1. Prepare a box (installer, once per box)

On the box, from a copy of this repository:

```bash
sudo bash box/install.sh --server https://<your-camtrack-server>
```

| Option | Default | Meaning |
|---|---|---|
| `--server` | (required) | The CamTrack server the box connects to. Must be `https://` |
| `--hostname` | `camtrack-box` | Network name, so the box page is at `http://camtrack-box.local:8090` |
| `--no-systemd` | off | Install files only; do not create or start the service |
| `--skip-packages` | off | Do not run `apt-get` (the packages are already installed) |

The script:

1. Installs `python3`, `python3-venv`, `python3-pip`, `ffmpeg`, `avahi-daemon` and `ca-certificates`.
2. Creates a `camtrack` system user (in the `video` group, for USB cameras).
3. Copies the edge agent to `/opt/camtrack`, leaving out any development `config.yaml` or queue database, and
   installs its Python packages in a virtual environment.
4. Writes an 8-digit **setup PIN** to `/etc/camtrack/box-pin` (owner root, readable by the service only) and
   **prints it once**. Write it on the box label. Running the script again keeps the same PIN and does not print it.
5. Writes the agent's settings to `/var/lib/camtrack/config.yaml`.
6. Installs and starts the `camtrack-box` systemd service (runs as `camtrack`, restarts if it stops).

The script does not ask for or store any camera password, and never tries default passwords.

## 2. Pair the box (shop owner, about 2 minutes)

1. Plug the box into the shop router with a cable and power it on.
2. In the CamTrack app, go to **Cameras & Sites → Add camera** and press **Show pairing code**. The code works once
   and expires in 15 minutes.
3. On a phone on the shop Wi-Fi, open **`http://camtrack-box.local:8090`**. If the phone cannot find that name,
   use the box's IP address from the router's device list, port 8090.
4. Type the **setup PIN** from the box label and the **pairing code**, then press **Pair this box**.
5. The page says **Paired.** The box starts the agent, and it shows as online in the app within a few seconds.
6. Add the cameras in the app as usual. The owner types each camera's password in the app. It is stored encrypted
   on the server and sent only to the box.

Safety on the box page:

- Five wrong PINs lock the form for 10 minutes.
- Without a PIN file, or with a PIN shorter than 6 digits, the box refuses to pair.
- The page never shows the PIN or the box's agent key. Form contents are never written to the log.
- The page uses plain http on the local network only. It must not be exposed to the internet: do not forward
  port 8090 on the router.

## 3. Day to day

- The service restarts the agent if it stops: after 5 seconds, then waiting longer each time up to 60 seconds. The
  wait resets once the agent has run steadily for 2 minutes.
- `http://camtrack-box.local:8090/status.json` shows whether the box is paired, whether the agent is running, how
  many times it has started and its last exit code. It never shows keys.
- Logs: `journalctl -u camtrack-box -f`.

## 4. Move or reset a box

To give a box to another shop, or to pair it again:

1. In the CamTrack app, disconnect the box (**Settings → Shop PC keys → Disconnect** next to the box's name).
2. On the box: `sudo systemctl stop camtrack-box`, then delete `/var/lib/camtrack/config.yaml` (the installer keeps an existing one) and
   `/var/lib/camtrack/edge_queue.db`. Delete stored clips in `/var/lib/camtrack` too if the box leaves the shop.
3. Run `sudo bash box/install.sh --server https://<server>` again. It rewrites the config and starts the service.
   To issue a new PIN, delete `/etc/camtrack/box-pin` first and update the label.

## 5. Choosing hardware

The hardware budget and model are the owner's decision; this guide does not recommend a model or a price. What
matters:

- 64-bit Linux with systemd (Debian 12+, Ubuntu 22.04+, Raspberry Pi OS 64-bit).
- A wired network port on the same network as the cameras or the DVR/NVR.
- Enough processing for the detector on the number of cameras the shop has. Measure on the actual box before
  promising a camera count (section 6).
- Storage for clips, if recording is turned on.

## 6. What has and has not been tested

Tested (`tests/test_phase11_box.py`, `frontend/e2e/phase11-box.spec.js`, and a container run of `install.sh`):

- Pairing through the box page in a phone-sized browser: a wrong PIN is refused, the right PIN and code pair.
  The page never shows the PIN or the key.
- On the development PC with the test camera relay, the box went from first start to a camera online in
  12.1 to 12.8 seconds over 3 runs (machine time only; a person adds the time to type the PIN and code).
- The installer on Debian 13 in a container (packages skipped, no systemd): file owners and permissions, no
  development config shipped, the service user can read the PIN and other users cannot, and a second run does not
  print the PIN again.
- The supervisor restarts the agent when it stops.

Not tested yet:

- Any physical mini PC or Raspberry Pi, and the systemd service on real hardware (containers have no systemd).
- `camtrack-box.local` name lookup on real phones and routers.
- How many cameras a given box can analyse.
- A real shop network, and the "connects cameras in under 10 minutes" target with a person doing every step.
