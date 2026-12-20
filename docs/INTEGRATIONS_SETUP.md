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
3. Utility templates can then be dispatched via `POST /api/integrations/whatsapp-send`.

## 4. Razorpay Subscriptions & Sandbox Webhooks
1. Create Razorpay Test/Sandbox API keys (`RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`) and a Webhook Secret (`RAZORPAY_WEBHOOK_SECRET`) in the Razorpay Dashboard.
2. Set in `.env`:
   ```env
   RAZORPAY_KEY_ID=rzp_test_...
   RAZORPAY_KEY_SECRET=...
   RAZORPAY_WEBHOOK_SECRET=...
   ```
3. Configure Razorpay to send `subscription.activated`, `subscription.charged`, `payment.captured`, `subscription.cancelled`, and `subscription.halted` events to:
   `POST /api/billing/razorpay/webhook`
4. Every webhook is verified via constant-time `HMAC-SHA256` against `X-Razorpay-Signature`, updates `Organization.subscription_tier`, and logs a `RAZORPAY_WEBHOOK` entry in `AuditLog`.
