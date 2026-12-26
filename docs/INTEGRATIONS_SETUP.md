# CamTrack AI — Notifications & Billing Integrations Setup Guide

## 1. Telegram Bot Alerts
1. Create a bot with `@BotFather` on Telegram and copy the bot token.
2. Start a chat with your bot (or add it to a manager group) and obtain the `chat_id`.
3. In **Settings → Telegram & Quiet Hours**, enter the `chat_id` and `bot_token` (stored encrypted with `FERNET_KEY`), set `min_severity`, and click **Send test alert** (`POST /api/settings/alerts/test-telegram`).

## 2. Web Push Notifications
1. In **Settings → Notifications & Billing Integrations**, click **Enable Web Push** (`POST /api/settings/alerts/web-push`) with a valid HTTPS push subscription endpoint.
2. Use `DELETE /api/settings/alerts/web-push` to unsubscribe at any time.

## 3. WhatsApp Business Cloud API (Feature-Flagged)
WhatsApp Cloud API delivery is **disabled by default** (`ENABLE_WHATSAPP_CLOUD_API=false`).
To enable it in production or staging:
1. Verify your Meta Business account and register a WhatsApp Cloud API phone number (`WHATSAPP_PHONE_ID`) and permanent/system-user token (`WHATSAPP_TOKEN`).
2. Set in `.env`:
   ```env
   ENABLE_WHATSAPP_CLOUD_API=true
   WHATSAPP_PHONE_ID=<your-phone-number-id>
   WHATSAPP_TOKEN=<your-meta-bearer-token>
   ```
3. The send endpoint (`POST /api/integrations/whatsapp-send`) is also marked DISABLED in `features.yaml` (`whatsapp_cloud_api`), so it answers 404 until that entry is changed after a real test with a verified Meta account. Alerts go out by Telegram, email and phone notifications meanwhile.

## 4. Razorpay Subscriptions (billing per camera)
Billing is set up in `.env` by the owner; the full steps are in [BILLING.md](BILLING.md). In short:
1. In the Razorpay Dashboard (test mode works before business KYC), create test API keys, one plan per price, and a
   webhook secret. Put them in `.env` yourself: `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`,
   and `BILLING_PLANS` (the plans and their per-camera prices). No prices are written in CamTrack.
2. Point the Razorpay webhook at `POST /api/billing/razorpay/webhook` (a public https address; Razorpay does not call
   localhost) for the `subscription.*` events.
3. Run `python scripts/razorpay_test_mode_check.py` to check the keys and plans against Razorpay test mode.
4. Each webhook is checked against `X-Razorpay-Signature`, applied once per event id, matched to the shop by its
   stored subscription id, and audit-logged. Camera limits apply only with `BILLING_ENFORCE=true`.
