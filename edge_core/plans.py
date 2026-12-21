"""Subscription plan limits (camera caps and feature gates). Billing wiring is Phase 7."""

TIERS = {
    "freemium": {
        "name": "CamTrack Free",
        "price_inr_per_month": 0,
        "price_usd_per_month": 0,
        "cameras": 1,
        "storage_days": 3,
        "features": [
            "COCO-80 general detection",
            "Basic motion alerts",
            "Single language (EN)",
            "7-day history",
            "Mobile app",
        ],
        "vertical_model": False,
        "gemini_copilot": False,
        "e2ee": False,
        "pta_reports": False,
        "analytics_dashboard": "basic",
    },

    "starter": {
        "name": "CamTrack Starter",
        "price_inr_per_month": 1999,
        "price_usd_per_month": 24,
        "cameras": 4,
        "storage_days": 30,
        "features": [
            "All Free features",
            "Vertical-specific AI model",
            "EN / TA / HI language support",
            "30-day cloud storage",
            "Email + WhatsApp alerts",
            "Basic PTA reports",
        ],
        "vertical_model": True,
        "gemini_copilot": False,
        "e2ee": True,
        "pta_reports": "basic",
        "analytics_dashboard": "standard",
    },

    "professional": {
        "name": "CamTrack Pro",
        "price_inr_per_month": 5999,
        "price_usd_per_month": 72,
        "cameras": 16,
        "storage_days": 90,
        "features": [
            "All Starter features",
            "Gemini AI Copilot (voice + text)",
            "Full PTA reports (owner dashboard)",
            "NVR Hub + E2EE clips",
            "Floorplan + cross-cam path",
            "POS / ERP integration",
            "Custom alert rules",
            "API access",
        ],
        "vertical_model": True,
        "gemini_copilot": True,
        "e2ee": True,
        "pta_reports": "full",
        "analytics_dashboard": "advanced",
    },

    "enterprise": {
        "name": "CamTrack Enterprise",
        "price_inr_per_month": 0,  # Custom
        "price_usd_per_month": 0,
        "cameras": "unlimited",
        "storage_days": 365,
        "features": [
            "All Pro features",
            "Custom vertical model fine-tuning",
            "On-premise / edge deployment",
            "SLA 99.9%",
            "Dedicated CSM",
            "White-label option",
            "SSO + SAML",
            "Multi-tenant isolation",
            "Annual audit reports",
        ],
        "vertical_model": "custom_trained",
        "gemini_copilot": True,
        "e2ee": True,
        "pta_reports": "enterprise",
        "analytics_dashboard": "enterprise",
    },
}


def get_tier_info(tier_name: str) -> dict:
    t = (tier_name or "").lower()
    if t not in TIERS:
        raise ValueError(f"Unknown tier: {tier_name}")
    return TIERS[t]
