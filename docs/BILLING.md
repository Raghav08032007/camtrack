# Billing (Razorpay Subscriptions)

CamTrack charges per camera through Razorpay Subscriptions. CamTrack never sees card or bank details: payment
happens on Razorpay's own page. Status: **EXPERIMENTAL** until the test-mode run below passes with your keys.

## What you set up (owner)

1. **Razorpay account.** Test mode works without business KYC. Live payments need KYC.
2. **Plans.** In the Razorpay Dashboard (test mode), create one plan per price you want to offer: for example
   "per camera, monthly". CamTrack charges `plan amount × number of cameras`.
3. **`.env` on the server.** Never paste keys into a chat or a ticket.

   ```
   RAZORPAY_KEY_ID=rzp_test_...
   RAZORPAY_KEY_SECRET=...
   RAZORPAY_WEBHOOK_SECRET=...            # you choose it when you add the webhook (step 4)
   BILLING_PLANS=[{"key":"per_camera","name":"Per camera","razorpay_plan_id":"plan_...","inr_per_camera":<your price>,"period":"monthly","total_count":12,"notes":"Billed monthly"}]
   BILLING_ENFORCE=false                  # true: cameras are limited to what is paid for
   BILLING_FREE_CAMERAS=0                 # with BILLING_ENFORCE=true: cameras allowed without a subscription
   ```

   `inr_per_camera` must equal the plan's amount in Razorpay. The check script compares them.
   `total_count` is the number of billing cycles Razorpay requires for a subscription.
   CamTrack has no prices in its code. With `BILLING_PLANS` empty, the pricing page says "Prices not set yet".
4. **Webhook.** Dashboard → Webhooks → add `https://<your server>/api/billing/razorpay/webhook`. Use the secret from
   step 3, and the events `subscription.authenticated`, `activated`, `charged`, `pending`, `halted`, `cancelled`,
   `completed`, `updated`, `paused` and `resumed`. Razorpay only calls public addresses on ports 80/443, not localhost.

## Check it (test mode)

```
python scripts/razorpay_test_mode_check.py            # keys are test keys; each plan exists and matches BILLING_PLANS
python scripts/razorpay_test_mode_check.py --create   # also creates and cancels one test subscription
```

Results are saved to `local/phase12_razorpay_test_mode.json`. To test payment and webhooks end to end:

1. Deploy to a public HTTPS address.
2. Subscribe in Settings → Plan and billing, then pay on Razorpay's page with a test card from Razorpay's docs.
3. Check that the status changes to `active`.

The plan check uses Razorpay's "fetch a plan" endpoint (`GET /v1/plans/:id`). If it fails, compare the amounts by
hand in the Dashboard.

## How it works

| Step | What happens |
| --- | --- |
| Subscribe (owner) | `POST /v1/subscriptions` with the plan, `quantity` = cameras and `notes.organization_id`. CamTrack stores the `sub_…` id and shows Razorpay's payment page. |
| Checkout signature | If Razorpay Checkout is used, `HMAC-SHA256(payment_id + "|" + subscription_id, key secret)` is checked against **CamTrack's stored** subscription id, never the one the browser sends. |
| Webhooks | `X-Razorpay-Signature` is checked over the raw body. Each `x-razorpay-event-id` is applied once. Events are matched by subscription id, not by notes. An event older than one already applied is recorded but not applied. A cancelled, completed or expired subscription never comes back. |
| Cancel (owner) | `POST /v1/subscriptions/:id/cancel` with `cancel_at_cycle_end=1`: cameras keep working to the end of the paid period. |
| Camera limit | Only with `BILLING_ENFORCE=true`. `authenticated`, `active` and `pending` (Razorpay is retrying a failed charge) count as paid; `halted`, `cancelled` and the rest do not. |

Every step is written to the audit log (Settings → Privacy and records).

## Facts and where they come from

Razorpay's API facts above come from Razorpay's official documentation, read on 2026-12-25 (subscriptions,
checkout, webhooks). The API address (`RAZORPAY_API_BASE`, default `https://api.razorpay.com`) is configurable.
Nothing here is legal or tax advice. GST invoices are not produced by CamTrack.
