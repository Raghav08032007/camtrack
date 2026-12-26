# CamTrack API and webhooks

For developers connecting another app (accounts, ERP, a WhatsApp gateway, a dashboard) to a shop's CamTrack.
Status: **EXPERIMENTAL** (Phase 11). Every behaviour below is covered by `tests/test_phase11_api_webhooks.py` and
`frontend/e2e/phase11-branches-api.spec.js`.

There are two ways in:

- **Read API** (`/api/v1/...`): your app asks CamTrack for events, cameras and daily counts.
- **Webhooks**: CamTrack sends each new event to your https address as it happens, signed so you can check it came
  from CamTrack.

Both are read-only. Nothing in the API can change rules, cameras or settings, and nothing returns a camera address,
a password, a photo or a video file.

## 1. API keys

The shop owner creates keys in **Settings → API and webhooks**. Only the owner can create or revoke them.

- A key looks like `ctk_1a2b3c4d_<secret>`. It is shown **once**. CamTrack keeps only a SHA-256 fingerprint and the
  `ctk_1a2b3c4d` prefix, and lists the prefix so the owner can tell keys apart.
- Each key has one or more **scopes**:

  | Scope | Allows |
  |---|---|
  | `events:read` | `GET /api/v1/events` |
  | `cameras:read` | `GET /api/v1/sites`, `GET /api/v1/cameras` |
  | `reports:read` | `GET /api/v1/reports/daily` |

- A key sees only its own organisation's data.
- Revoking a key stops it at once (the next request answers 401).
- At most 20 active keys per organisation.

Send the key as a bearer token:

```
Authorization: Bearer ctk_1a2b3c4d_<secret>
```

### Errors

| Status | `reason_code` | Meaning |
|---|---|---|
| 401 | `BAD_API_KEY` | No key, an unknown key, or a revoked key |
| 403 | `MISSING_SCOPE` | The key exists but lacks the scope this endpoint needs |
| 429 | `RATE_LIMITED` | Too many requests. Wait the number of seconds in the `Retry-After` header |
| 400 | (none) | A parameter is malformed; `error` says which |

Error bodies are JSON: `{"error": "...", "reason_code": "..."}`.

**Rate limit:** 120 requests a minute per key by default. The server operator can change it with the
`PUBLIC_API_RATE_PER_MIN` environment variable. The counter is kept in the server process's memory, so with several
server processes each one counts separately.

## 2. Read API

Base path: `https://<your-camtrack-server>/api/v1`. All times are UTC, ISO 8601 with a trailing `Z`.

### `GET /sites` (cameras:read)

```json
{"sites": [{"id": 1, "name": "Anna Nagar", "timezone": "Asia/Kolkata"}]}
```

### `GET /cameras?site_id=` (cameras:read)

```json
{"cameras": [{"id": 4, "site_id": 1, "name": "Billing counter", "status": "online",
              "last_seen_at": "2026-12-26T09:41:07Z", "health": "ok"}]}
```

`site_id` is optional. Camera stream addresses and passwords are never returned.

### `GET /events` (events:read)

Events in id order (oldest first).

| Parameter | Default | Notes |
|---|---|---|
| `since_id` | 0 | Only events with a larger id |
| `limit` | 100 | 1 to 500 |
| `camera_id`, `site_id` | none | Filter to one camera or branch |
| `start`, `end` | none | ISO 8601; `start` is included, `end` is not |
| `type` | none | Comma-separated event types, e.g. `intrusion,loitering` |

```json
{
  "events": [
    {
      "id": 1042,
      "type": "intrusion",
      "label": "Someone in a watched area",
      "severity": "high",
      "occurred_at": "2026-12-26T21:14:03Z",
      "camera": {"id": 4, "name": "Back door"},
      "site": {"id": 1, "name": "Anna Nagar"},
      "has_photo": true,
      "has_clip": true,
      "app_path": "/events?event=1042",
      "details": {"zone": "Store room"}
    }
  ],
  "next_since_id": 1042,
  "has_more": false
}
```

- `details` holds what the detector recorded about the event. Vehicle plate text, file paths and face boxes are
  removed before sending.
- Photos and clips are not served by this API. `has_photo` / `has_clip` say whether they exist; `app_path` opens the
  event in the CamTrack app, where a signed-in person can watch it.

**Polling for new events:** store `next_since_id` and send it as `since_id` next time. When `has_more` is true, ask
again straight away. When it is false, wait (a minute is plenty) before asking again. Ids only grow, so this never
skips or repeats an event.

```bash
curl -s -H "Authorization: Bearer $CAMTRACK_KEY" \
  "https://<your-camtrack-server>/api/v1/events?since_id=1042&limit=200"
```

### `GET /reports/daily?date=YYYY-MM-DD&site_id=` (reports:read)

Counts for one day in the shop's own time zone (`date` is required, `site_id` optional):

```json
{
  "date": "2026-12-26", "timezone": "Asia/Kolkata", "site_id": null,
  "window_utc": {"start": "2026-12-25T18:30:00Z", "end": "2026-12-26T18:30:00Z"},
  "events_total": 37,
  "by_type": {"intrusion": 2, "loitering": 5, "people_count": 30},
  "by_severity": {"high": 2, "low": 30, "medium": 5},
  "source": "Counted from the event log for that day; nothing is estimated."
}
```

The counts are the same events `GET /events` returns for that window. The tests check this.

## 3. Webhooks

The owner adds an https address in **Settings → API and webhooks**, with a lowest severity to send (and,
through the API, an optional list of event types). CamTrack shows a **signing secret** (`whsec_...`) once.
At most 10 addresses per organisation.

### What is sent

`POST` to your address, `Content-Type: application/json`, `User-Agent: CamTrack-Webhooks/1`, with headers:

| Header | Value |
|---|---|
| `X-CamTrack-Signature` | `t=<unix seconds>,v1=<hex HMAC-SHA256>` |
| `X-CamTrack-Delivery` | `whd_<id>`, the same on every retry of one delivery |
| `X-CamTrack-Event` | `event.created` or `test` |

Body for a new event (the `data` object has the same fields as in `GET /events`):

```json
{"id": "whd_88", "created_at": "2026-12-26T21:14:04Z", "type": "event.created", "data": { "...": "..." }}
```

Body for **Send a test** in Settings:

```json
{"id": "whd_87", "created_at": "2026-12-26T21:10:00Z", "type": "test",
 "data": {"message": "Test message from CamTrack. Your endpoint works."}}
```

### Answering and retries

- Any 2xx answer counts as delivered. Answer within 5 seconds; do slow work after you answer.
- Anything else (another status, a timeout, a refused connection) is retried after 1 min, 5 min, 30 min, 2 h and 6 h.
  After 6 tries the delivery is marked failed.
- Redirects are **not** followed: a 301 or 302 counts as a failure.
- A retry has the same `X-CamTrack-Delivery` id. Use it to ignore a message you have already handled.
- **Send a test** is tried once and not retried.
- The last 30 deliveries, with their answer codes or errors, are listed in Settings.

### Which addresses are allowed

The address must be `https://` and resolve only to public IP addresses. CamTrack refuses localhost and private,
link-local, carrier-grade NAT (100.64.0.0/10), multicast and reserved ranges. It checks when the address is saved and
again before every send, and connects to the IP it checked, so a later DNS change cannot point it into a private
network. A refused address answers 400 with `reason_code: UNSAFE_WEBHOOK_URL`.

### Checking the signature

Compute `HMAC-SHA256(secret, "<t>.<raw body>")` over the **raw request body bytes** (before any JSON parsing).
Compare it in constant time with `v1`, and reject messages whose `t` is more than 5 minutes from your clock.
These snippets are run against CamTrack's own signer by `tests/test_phase11_docs.py`.

Python:

```python
import hashlib, hmac, time

def camtrack_signature_ok(secret: str, raw_body: bytes, header: str, tolerance_s: int = 300) -> bool:
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        ts, sig = int(parts["t"]), parts["v1"]
    except (KeyError, ValueError):
        return False
    if abs(time.time() - ts) > tolerance_s:
        return False
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig)
```

Node.js:

```js
const crypto = require("node:crypto");

function camtrackSignatureOk(secret, rawBody, header, toleranceS = 300) {
  const parts = Object.fromEntries(String(header).split(",").map((p) => p.split(/=(.*)/s).slice(0, 2)));
  const ts = Number(parts.t), sig = parts.v1 || "";
  if (!Number.isInteger(ts) || Math.abs(Date.now() / 1000 - ts) > toleranceS) return false;
  const expected = crypto.createHmac("sha256", secret).update(`${ts}.`).update(rawBody).digest("hex");
  return sig.length === expected.length && crypto.timingSafeEqual(Buffer.from(sig), Buffer.from(expected));
}
```

In Express, read the raw body with `express.raw({ type: "application/json" })`. A body that has been parsed and
re-serialised will not match.

## 4. What is not here yet

- No write endpoints, and no access to photos or clips through the API.
- No per-key branch limits: a key sees every branch of the organisation.
- Rate limits are per server process (see above).
- These have only been tested against local receivers in the test suite, not yet against a real third-party
  service.
