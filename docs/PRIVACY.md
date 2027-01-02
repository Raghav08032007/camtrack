# Privacy in CamTrack — DRAFT, needs a lawyer's review

> **Draft.** This describes what the software does. It is not legal advice and not a privacy policy. India's Digital
> Personal Data Protection Act and its Rules were not checked here: the official sites could not be read when this
> was written. A lawyer must review this before it is used as a notice, a policy or a claim of compliance.

## What CamTrack keeps, and where

| Data | Where | How long |
| --- | --- | --- |
| Continuous recordings | Only on the shop's own PC | The shop's retention setting (days and a disk cap), then deleted on that PC |
| Alert photos and clips | The CamTrack server, encrypted at rest when the box sends them encrypted | The same retention setting; a sweep deletes older files every hour |
| Footage pulled for viewing | The CamTrack server | A few hours, then deleted |
| Alerts, counts, reports, rules | The CamTrack server | Until the owner closes the account |
| What alert photos show (only if the owner turns on searching in photos) | The CamTrack server: numbers that describe each photo, and the text that could be read in it | Deleted with the photo, or at once when the owner turns it off. Not part of backups |
| Logins | The CamTrack server | Passwords stored only as hashes; MFA secrets encrypted |
| Email codes and password links | The CamTrack server, only as keyed hashes | They work for 30 minutes; the hashes are removed when the next one is made after a day, or when the account is closed |
| Audit log | The CamTrack server | Until the owner closes the account |

**Face blur** is on by default. It blurs faces before pictures leave the shop PC: alert photos, alert clips, live view
and exported footage. It is best effort: OpenCV's face detector can miss faces that are turned away, small or dark.
Its accuracy on real faces has not been measured yet, because no footage with consenting people was available. If
blurring an exported recording fails, that recording is not sent. Recordings kept on the shop PC are not blurred.

**Searching in photos** (“man with a red bag”, or words written in a photo) is off until the owner turns it on, and only the
owner and managers can use it. It describes clothes and things, not who someone is: there is no face recognition. All of it runs
on the CamTrack server. Text that looks like an Indian number plate is dropped unless plate reading is on; plates from other
countries, and plates that were read badly, can stay.

**What CamTrack does not do:** recognise faces or identify people, score individual staff, or send video frames off
the premises to an AI service unless the owner turns that on (it is audit-logged).

## What the owner can do (Settings → Privacy and records)

- **See** what is stored and for how long.
- **Download a copy** of every record kept for the shop (one JSON file, without passwords, keys or secrets).
- **Delete footage on request** for a time window and, optionally, one camera. The alerts stay so counts remain
  right; their photos and clips are deleted. The deletion is audit-logged.
- **Read the audit log**: who changed what, and when.
- **Close the account**: deletes the shop, every login, every record and every stored file on the server; every
  signed-in session stops working at once. Encrypted server backups keep a copy for up to 14 more days
  (`BACKUP_KEEP_DAYS`), then it is gone from there too; the same goes for footage deleted on request. Recordings on the shop PC are removed by uninstalling CamTrack there.
- **Print signage and a staff notice** (Settings → Signage and staff notice). The wording says only what CamTrack does.

## Security measures (Phase 12)

- One role policy for every endpoint (installer < manager < owner), closed by default.
- Camera addresses are checked before the server opens them, so it never connects to itself, to cloud metadata
  services, or (on a cloud server) to private networks. Camera redirects are not followed.
- Two-step sign-in (authenticator codes), sign-in lockout after repeated wrong passwords, and a per-address limit.
- New owners confirm their email address, and a forgotten password is replaced through a one-time link that signs out
  every device (when the server can send email). The email company that delivers these sees the address and the message.
- Encryption keys can be rotated (`scripts/rotate_fernet_key.py`; see docs/DECISIONS.md).

## For the lawyer to confirm

- Whether searching photos by how people look (clothes, bags, age group) needs its own notice or consent.

The notice wording, consent for staff records (Phase 9), the retention period, how people's requests are handled,
breach notification duties and timelines, cross-border transfer if the server is outside India, and whether the
shop or CamTrack is the data fiduciary for each kind of data.
