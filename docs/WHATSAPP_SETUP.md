# Official WhatsApp Business Cloud API Setup Guide

CamTrack's WhatsApp integration is disabled by default (`billing_razorpay_whatsapp_live: DISABLED` in `features.yaml`) until live Meta Cloud API credentials are configured.

## 1. Prerequisites
1. A Meta Business Portfolio & WhatsApp Business Account (WABA).
2. A permanent System User access token (`WHATSAPP_TOKEN`) with `whatsapp_business_messaging` permission.
3. Your Phone Number ID (`WHATSAPP_PHONE_ID`) from Meta Developer Portal -> WhatsApp -> API Setup.
4. Approved message templates for alerts (or 24-hour customer-initiated session).

## 2. Environment Configuration (`.env`)
```env
WHATSAPP_TOKEN=EAA...your_permanent_token...
WHATSAPP_PHONE_ID=123456789012345
```

## 3. Feature Flag Activation
- Update `billing_razorpay_whatsapp_live` in `features.yaml` after verifying sandbox delivery to an approved test number.
- Never commit `.env` or live tokens to git (enforced by CI secrets scan).
