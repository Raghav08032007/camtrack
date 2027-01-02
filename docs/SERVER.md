# Running CamTrack on a public server

Shops connect to CamTrack over the internet, so it needs one server with a web address and https. This kit sets that up
with one command on a rented server, keeps it running, and updates it safely.

## What to get

| What | Details |
| :--- | :--- |
| A server (VPS) | Ubuntu 24.04 or 22.04, or Debian 12. 2 GB of memory at least, 4 GB is better. 40 GB of disk or more. Use it only for CamTrack. |
| A web address | For example `app.yourname.in`. At your domain company add an **A record** from it to the server's IP address. Add an AAAA record only if the server's IPv6 works. |
| Open ports | 80 and 443, in the firewall page of the server company. |

Choose the server's country with your lawyer: it will hold pictures of people (`docs/PRIVACY.md`).

## Install

Sign in to the server and run:

```bash
sudo apt-get update && sudo apt-get install -y git
sudo git clone https://github.com/Raghav08032007/camtrack.git /opt/camtrack-server
sudo /opt/camtrack-server/deploy/camtrack.sh install
```

It asks for the web address, installs Docker, makes all passwords and keys itself, gets the https certificate and starts
CamTrack. If something is missing it says what; fix that and run the same command again.

It follows the branch you cloned (`main`). For another one add `-b NAME` to `git clone`.

Then do these three things:

1. **Save the key.** `sudo camtrack key` shows it. Put it in a password manager. Without it no backup can be restored.
2. **Offer the Windows setup.** On your Windows PC build it with the server's address inside, then copy it over:
   ```powershell
   .\.venv\Scripts\python.exe scripts\build_agent_exe.py --setup --server https://app.yourname.in
   scp dist-agent\CamTrackSetup.exe root@app.yourname.in:/root/
   ```
   On the server: `sudo camtrack installer /root/CamTrackSetup.exe`. The Add cameras page now has a download button.
3. **Watch it from outside.** The server cannot tell you that it is down itself. Let a free uptime service open
   `https://app.yourname.in/api/health` every few minutes and message you when it fails.

Settings are in `/etc/camtrack-server/app.env`. After a change: `sudo camtrack restart`.

## Email

Set this up before you give the address to customers. Without it anyone can sign up with an address that is not theirs,
and a person who forgets their password needs you.

1. Get a sending account from an email service. It gives you a host, a port, a user name and a password. Follow its steps
   for your domain (SPF and DKIM records), or the emails land in spam.
2. Fill in `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD` and `SMTP_FROM` in `app.env`. For port 465 also add
   `SMTP_SECURITY=ssl`.
3. `sudo camtrack restart`, then `sudo camtrack test-email you@example.com`. It says what is wrong if it does not work.

From then on:

- A new owner types a 6-digit code from an email before they can use anything. Owners who signed up while email was off are
  asked for it too, the next time they open CamTrack. Accounts from before this version, and team logins, are not asked.
- "Forgot password?" sends a link that works once, for 30 minutes. The new password signs out every device.

If someone cannot get email: `sudo camtrack reset-password their@address` prints such a link. Make sure you are talking to
the right person, and give it only to them.

## Searching in alert photos

Optional. Owners can then search their alert photos for what they show (“man with a red bag”) or for words written in them. It
runs on this server and sends nothing to another company. It needs 4 GB of memory and 420 MB of disk.

```bash
sudo camtrack pictures
```

It downloads the models and checks them. Each owner then turns it on for their own shop: on Alerts & Clips, search for
something and press **Turn on searching in photos**. A new photo takes a few seconds of processor time, so on a server with
two processor cores a busy day of alerts is searchable with some delay. `PICTURE_THREADS` in `app.env` sets how many cores it may use.

## Every day

| Command | What it does |
| :--- | :--- |
| `sudo camtrack status` | Shows whether everything works, the certificate, free disk and the last backup |
| `sudo camtrack update` | Installs the newest version |
| `sudo camtrack update --rebuild` | Same version, with the newest security fixes of what it is built on. Run it monthly |
| `sudo camtrack backup` | Makes a backup now (one is made every day anyway) |
| `sudo camtrack backup drill` | Restores the newest backup into a throwaway database and compares every row. Run it monthly |
| `sudo camtrack pictures` | Adds searching in alert photos (see above) |
| `sudo camtrack test-email ADDRESS` | Sends a test email |
| `sudo camtrack reset-password EMAIL` | Prints a link for someone who forgot their password and cannot get email |
| `sudo camtrack logs backend` | Recent messages of the server, for finding a problem |
| `sudo camtrack stop` / `start` | Stops it (it stays stopped after a restart of the server) / starts it |

**What happens by itself:** CamTrack starts again after a crash, after a restart of the server, and when it runs but has
not answered for about 2½ minutes. The certificate renews itself.

**How an update works:** the new version is built while CamTrack stays online. Then it stops for a short time, makes a full
backup, changes the database and tries the new version before letting anyone in. If any step fails, the earlier version
and its data come back by themselves. Shop PCs keep their alerts meanwhile and send them afterwards.

## Backups outside the server

Backups are in `/var/backups/camtrack`, on the server's own disk. Copy them somewhere else regularly, for example to a
Windows PC (the whole folder: photos and clips are in `media`):

```powershell
scp -r root@app.yourname.in:/var/backups/camtrack D:\camtrack-backups
```

They are encrypted with the key from step 1, so a stolen copy is useless without it.

## Going back to a backup

`sudo camtrack restore /var/backups/camtrack/camtrack-DATE-TIME.zip`

The backup is read into a new database and checked first. The present data stays on the server beside it, and the command
says where. Anything that happened after the backup is not in it.

## Moving to a new server

1. Install CamTrack on the new server.
2. Copy the whole backup folder to it, for example to `/root/old`.
3. `sudo camtrack restore /root/old/camtrack-DATE-TIME.zip --other-key`, and paste the old server's key.
4. Point the web address at the new server. Shop PCs find it by the address and do not need pairing again.

## Not covered

- One server only. If the server company has a fault, CamTrack is away until it is over; shop PCs keep recording alerts.
- Anyone who finds the address can sign up (at most 10 new accounts an hour from one connection when email is set up).
- No outside security test has been done (`docs/LAUNCH_CHECKLIST.md`).
- Keep the server itself updated: Ubuntu installs security fixes by itself, but restart it when it asks for it.
