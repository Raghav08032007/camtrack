"""Phase 4 gate: measure real Telegram delivery time with the owner's own bot.

The owner creates a bot with @BotFather and presses Start in it. Then run:

    .venv\\Scripts\\python.exe scripts\\phase4\\telegram_latency.py --count 20

The token is read from TELEGRAM_BOT_TOKEN or typed at a hidden prompt; it is never printed or saved. The chat id
comes from TELEGRAM_CHAT_ID, --chat-id, or is found from the bot's recent messages (getUpdates).

For each round it sends what a CamTrack alert sends: a photo with a caption (sendPhoto), then the clip as a
document (sendDocument), and times each call until the Bot API answers ok. That is "Telegram accepted it", the
same moment CamTrack records as sent. The time until the phone shows it cannot be read by a bot; to sample it,
use --ask-phone and type, for a few rounds, the seconds the phone took (stopwatch from the "sending" line).

Results go to local/phase4/telegram_latency_<time>.json (git-ignored). Uses only the Bot API methods documented at
https://core.telegram.org/bots/api (getMe, getUpdates, sendPhoto, sendDocument).
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib import request as urlrequest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app import channels  # noqa: E402

FIX = ROOT / "frontend" / "e2e" / "fixtures"
API = os.environ.get("TELEGRAM_API_BASE", "https://api.telegram.org")  # override only to test this script


def _get(token: str, method: str) -> dict:
    with urlrequest.urlopen(f"{API}/bot{token}/{method}", timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _pct(vals: list[float], q: float) -> float:
    s = sorted(vals)
    return round(s[max(0, min(len(s) - 1, int(round(q * (len(s) - 1)))))], 3)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--gap", type=float, default=3.0, help="seconds between rounds (stay well under rate limits)")
    ap.add_argument("--chat-id", default=os.environ.get("TELEGRAM_CHAT_ID", ""))
    ap.add_argument("--ask-phone", action="store_true", help="after each round, type how long the phone took")
    args = ap.parse_args()

    token = os.environ.get("TELEGRAM_BOT_TOKEN") or getpass.getpass("Bot token (hidden): ").strip()
    try:
        me = _get(token, "getMe")
    except Exception as exc:  # the URL holds the token: print only the kind of error
        print(f"Could not reach Telegram with that token ({type(exc).__name__}).")
        return 2
    bot = (me.get("result") or {}).get("username", "?")
    chat_id = args.chat_id
    if not chat_id:
        chats = {str(u[k]["chat"]["id"]) for u in _get(token, "getUpdates?timeout=0").get("result", [])
                 for k in ("message", "channel_post") if k in u}
        if len(chats) != 1:
            print(f"Found {len(chats)} chats that messaged @{bot}. Press Start in the bot, or pass --chat-id.")
            return 2
        chat_id = chats.pop()
    snapshot = (FIX / "snapshot.jpg").read_bytes()
    clip = (FIX / "clip.webm").read_bytes()
    print(f"Bot @{bot}, chat {chat_id}, {args.count} rounds, photo {len(snapshot)} B, clip {len(clip)} B")

    rounds = []
    for i in range(1, args.count + 1):
        msg = channels.Message(title=f"[TEST] CamTrack latency round {i}/{args.count}",
                               body=f"Sent {datetime.now().strftime('%H:%M:%S')}. This is a test, not a detection.",
                               snapshot=snapshot, clip=clip, clip_name="clip.webm")
        print(f"round {i}: sending...", flush=True)
        t0 = time.monotonic()
        photo = channels.send_telegram(API, token, chat_id, channels.Message(**{**msg.__dict__, "clip": None}))
        t_photo = time.monotonic() - t0
        doc = None
        if photo.ok:
            t1 = time.monotonic()
            body, ctype = channels._multipart({"chat_id": chat_id, "disable_notification": "true",
                                               "reply_to_message_id": photo.ref or ""},
                                              "document", "clip.webm", clip, "video/webm")
            doc = channels._telegram_call(API, token, "sendDocument", body, ctype, 60)
            t_doc = time.monotonic() - t1
        row = {"round": i, "at_utc": datetime.now(timezone.utc).isoformat(), "photo_ok": photo.ok,
               "photo_s": round(t_photo, 3), "photo_error": photo.error,
               "clip_ok": bool(doc and doc.ok), "clip_s": round(t_doc, 3) if doc else None,
               "clip_error": doc.error if doc else None}
        if args.ask_phone:
            typed = input("  seconds until the phone showed it (blank = not timed): ").strip()
            row["phone_s_typed"] = float(typed) if typed else None
        print(f"  photo {'ok' if photo.ok else 'FAILED'} {row['photo_s']} s"
              + (f", clip {'ok' if row['clip_ok'] else 'FAILED'} {row['clip_s']} s" if doc else "")
              + (f"  ({photo.error or (doc.error if doc else '')})" if not (photo.ok and row['clip_ok']) else ""))
        rounds.append(row)
        if photo.retry_after:
            time.sleep(photo.retry_after)
        time.sleep(args.gap)

    ok_photo = [r["photo_s"] for r in rounds if r["photo_ok"]]
    ok_clip = [r["clip_s"] for r in rounds if r["clip_ok"]]
    phone = [r["phone_s_typed"] for r in rounds if r.get("phone_s_typed") is not None]
    summary = {
        "rounds": len(rounds), "photo_accepted": len(ok_photo), "clip_accepted": len(ok_clip),
        "photo_s": {"median": round(statistics.median(ok_photo), 3), "p95": _pct(ok_photo, 0.95), "max": max(ok_photo)} if ok_photo else None,
        "clip_s": {"median": round(statistics.median(ok_clip), 3), "p95": _pct(ok_clip, 0.95), "max": max(ok_clip)} if ok_clip else None,
        "phone_s_typed": {"n": len(phone), "median": round(statistics.median(phone), 3)} if phone else None,
        "what_is_measured": "send -> Bot API answered ok (Telegram accepted); not the phone's display time",
        "network_note": "from this PC's internet connection; a shop's connection may differ",
    }
    out_dir = ROOT / "local" / "phase4"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"telegram_latency_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps({"bot": bot, "summary": summary, "rounds": rounds}, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"Saved {out.relative_to(ROOT)}")
    return 0 if len(ok_photo) == len(rounds) else 1


if __name__ == "__main__":
    raise SystemExit(main())
