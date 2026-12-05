# Secure Remote Access Guide (Tailscale / WireGuard)

Do **not** expose RTSP ports (`554`, `8554`) or Flask (`5000`/`5050`) directly to the public internet. Use a zero-trust mesh VPN between the on-site Edge Box and your admin/cloud dashboard.

## Option A: Tailscale (Recommended for SMBs)
1. Install Tailscale on the on-site Edge PC (`curl -fsSL https://tailscale.com/install.sh | sh` or Windows installer).
2. Run `tailscale up --advertise-routes=192.168.1.0/24` to reach local IP cameras without port-forwarding.
3. Access the CamTrack UI and MediaMTX streams over the Tailscale `100.x.y.z` MagicDNS address with HTTPS (`tailscale cert`).

## Option B: WireGuard Site-to-Site
1. Generate server/peer keys (`wg genkey | tee privatekey | wg pubkey > publickey`).
2. Bind `mediamtx.yml` and `docker-compose.yml` ports to `127.0.0.1` or the `wg0` interface only.
3. Restrict `/api/edge/*` traffic to the WireGuard subnet (`10.8.0.0/24`).
