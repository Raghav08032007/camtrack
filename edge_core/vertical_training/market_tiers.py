"""
Market Launch Tier System for CamTrack Verticals.

Defines pricing, feature gates, and partner channel architecture
for each vertical SaaS tier.
"""

from datetime import datetime

# ------------------------------------------------------------------ #
# Pricing & Feature Matrix
# ------------------------------------------------------------------ #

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

# ------------------------------------------------------------------ #
# Vertical → Recommended Tier & USP
# ------------------------------------------------------------------ #

VERTICAL_GO_TO_MARKET = {
    "retail": {
        "target_customers": ["Supermarkets", "Apparel chains", "Convenience stores", "Malls"],
        "primary_pain_points": ["Shrinkage / shoplifting", "Cashier idle time", "Queue abandonment"],
        "usp": "Catch concealment in real-time. Reduce shrinkage by 40%.",
        "recommended_tier": "professional",
        "avg_roi_months": 4,
        "channel_partners": ["Hikvision dealers", "CP Plus distributors", "POS vendors"],
        "case_study": "BigBasket franchise: 32% reduction in shrinkage in 90 days",
    },
    "restaurant": {
        "target_customers": ["QSR chains", "Cloud kitchens", "FSSAI-audited restaurants", "Hotel F&B"],
        "primary_pain_points": ["FSSAI compliance", "Hygiene violations", "Food safety audits"],
        "usp": "FSSAI-ready hygiene AI. Auto-generate audit reports.",
        "recommended_tier": "starter",
        "avg_roi_months": 3,
        "channel_partners": ["Restaurant POS vendors", "Food delivery aggregators", "FSSAI consultants"],
        "case_study": "Cloud kitchen chain: 0 FSSAI violations in 6 months with AI monitoring",
    },
    "industrial": {
        "target_customers": ["Manufacturing plants", "Warehouses", "Chemical facilities", "Construction"],
        "primary_pain_points": ["PPE compliance", "Fire & safety", "Accident prevention"],
        "usp": "Real-time PPE compliance. Zero-accident AI guardian.",
        "recommended_tier": "enterprise",
        "avg_roi_months": 6,
        "channel_partners": ["EHS consultants", "Factory automation integrators", "Insurance cos"],
        "case_study": "Textile mill: 78% reduction in PPE violations, 0 LTI in 12 months",
    },
    "services": {
        "target_customers": ["Hospitals", "Universities", "IT parks", "Government buildings"],
        "primary_pain_points": ["Tailgating", "Unauthorized access", "Patient safety"],
        "usp": "Smart access AI. Stop tailgating. Protect patients.",
        "recommended_tier": "professional",
        "avg_roi_months": 8,
        "channel_partners": ["Security integrators", "FM companies", "Healthcare IT vendors"],
        "case_study": "Private hospital: 100% tailgating elimination in ICU wing",
    },
    "farming": {
        "target_customers": ["Large farms", "Agri cooperatives", "Dairy farms", "Plantation estates"],
        "primary_pain_points": ["Cattle monitoring", "Wild animal intrusion", "Crop theft"],
        "usp": "24/7 AI farm guardian. No internet needed with edge mode.",
        "recommended_tier": "starter",
        "avg_roi_months": 5,
        "channel_partners": ["AgriTech dealers", "Tractor companies", "FPO aggregators"],
        "case_study": "Dairy farm: Calving alert at 2am, calf survival rate up 22%",
    },
}

# ------------------------------------------------------------------ #
# Partner Program
# ------------------------------------------------------------------ #

PARTNER_PROGRAM = {
    "silver": {
        "min_annual_arr_inr": 500_000,
        "commission_pct": 15,
        "benefits": ["Co-marketing", "Demo kit", "Lead sharing"],
    },
    "gold": {
        "min_annual_arr_inr": 2_000_000,
        "commission_pct": 22,
        "benefits": ["Dedicated BDM", "NFR license", "Training & certification", "Co-branded content"],
    },
    "platinum": {
        "min_annual_arr_inr": 10_000_000,
        "commission_pct": 30,
        "benefits": ["White-label rights", "API priority access", "Joint BD", "Revenue sharing"],
    },
}

# ------------------------------------------------------------------ #
# API helpers
# ------------------------------------------------------------------ #

def get_tier_info(tier_name: str) -> dict:
    t = tier_name.lower()
    if t not in TIERS:
        raise ValueError(f"Unknown tier: {tier_name}")
    return TIERS[t]


def get_vertical_gtm(vertical: str) -> dict:
    v = vertical.lower()
    if v not in VERTICAL_GO_TO_MARKET:
        raise ValueError(f"Unknown vertical: {vertical}")
    return VERTICAL_GO_TO_MARKET[v]


def get_all_tiers() -> list[dict]:
    return [{"tier_key": k, **v} for k, v in TIERS.items()]


def get_full_market_plan() -> dict:
    return {
        "generated_at": datetime.utcnow().isoformat(),
        "tiers": get_all_tiers(),
        "vertical_gtm": VERTICAL_GO_TO_MARKET,
        "partner_program": PARTNER_PROGRAM,
        "total_addressable_market_inr_cr": 8500,
        "serviceable_market_inr_cr": 850,
        "target_year1_arr_inr_cr": 5,
        "pricing_strategy": "Land-and-expand: Freemium → Starter → Pro → Enterprise",
        "distribution": [
            "Direct inside sales (web + WhatsApp)",
            "Channel partners (dealers, integrators)",
            "Marketplace listing (AWS, Azure, GCP)",
            "AgriTech / RetailTech partnerships",
        ],
    }
