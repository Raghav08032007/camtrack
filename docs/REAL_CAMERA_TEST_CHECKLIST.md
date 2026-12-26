# Real-camera test checklist (Phase 1 gate)

Phase 1 is done only when a real camera passes these tests. A test relay or fake server does not count.
Never write a camera password in this repo, a chat, a ticket or a screenshot. The person who owns the
camera types it into the CamTrack wizard (or the agent's password prompt) themselves.

## 1. What to collect before the visit

| Item | Where to find it | Needed for |
| :--- | :--- | :--- |
| Permission from the camera/network owner | Ask the owner or IT | Everything |
| Camera or DVR/NVR brand and model | Label on the box, or Hikvision SADP / CamTrack "Scan network" | Picking the stream path |
| Local IP address | Camera app (e.g. Tapo: camera ⚙ → Device Info), DVR menu, router client list, or CamTrack scan | Adding the camera |
| Login for CamTrack (username + password) | A **separate live-view-only user** created by the owner (Hikvision: DVR web page → Configuration → System → User Management → Add, usually). The owner types the password; nobody sends it | Connecting |
| Which DVR channels have a camera | DVR live view / Hik-Connect | Probing the right channels |
| A PC on the same network as the camera, plugged in, lid open | On site | Agent |

Brand-specific switches:
- **Tapo:** create a Camera Account (camera ⚙ → Advanced Settings → Camera Account). If ports 554/2020 stay
  closed, TP-Link community staff suggest Tapo app → Me → Tapo Lab → Third-Party Compatibility → On
  (not in TP-Link's official FAQ; may not exist in every app version).
- **Hikvision DVR/NVR:** RTSP port is 554 unless changed (Configuration → Network → Basic Settings → Port).
  Hikvision locks an account after repeated wrong passwords; CamTrack stops after the first wrong one.

Do not change ports or settings on a site's VMS (e.g. HikCentral) for CamTrack. Connect to the camera or recorder directly.

## 2. Tests to run and record (measured values only)

| # | Test | Pass when | Record |
| :--- | :--- | :--- | :--- |
| 1 | Owner connects the camera with the wizard, starting from "Show pairing code" | Live preview shown, camera added | Minutes from start to preview (goal: under 10) |
| 2 | Wrong password once | Wizard shows the wrong-password fix after 1 attempt; device not locked | Attempts sent, seconds |
| 3 | Wrong stream path (custom path) | "Unknown stream path" fix, not "wrong password" | Result code |
| 4 | Unplug the camera for 2 minutes, plug back | Status goes offline, owner alert sent, back online by itself | Seconds to offline alert, seconds to recover |
| 5 | Restart the router | Agent and camera come back by themselves | Seconds to recover; new IP picked up if it changed |
| 6 | Cover the lens, point it away | "Blocked" / "Moved" health alert after the confirmation checks | Seconds to alert, false alerts seen |
| 7 | 2-hour stream on the real camera (`scripts/phase1/stream_soak.py --source-note "<model>"`) | `valid: true`, frames dropped and reconnects recorded | dropped %, reconnects, stalls, CPU, RAM |
| 8 | Test alert from the last wizard step | Message arrives on the owner's channel | Seconds to arrive |

Brands or recorders not tested on real hardware stay **UNTESTED** in the report.
