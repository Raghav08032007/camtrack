"""Per-business vertical personalization packs (detectors, zones, SOP checks, KPIs, and wow feature)."""

from typing import Any

VERTICAL_PACKS: dict[str, dict[str, Any]] = {
    "retail": {
        "key": "retail",
        "name": "Retail, Supermarket, Pharmacy & Jewellery",
        "wow_feature": "Morning Leak Report + Walk-Away Queue Counter",
        "default_zones": [
            {"name": "Billing Counter", "type": "intrusion"},
            {"name": "Checkout Queue", "type": "count"},
        ],
        "sop_checks": ["Morning Shutter Open", "Counter Staffed at Peak", "Night Safe & Lights"],
        "kpis": ["Billing exceptions/week", "Walk-away lost sales (₹)", "Footfall conversion"],
        "recommended_modules": ["opencv_health", "face_blur", "supervision", "rf_detr", "telegram_alerts"],
    },
    "restaurant": {
        "key": "restaurant",
        "name": "Restaurants, Cafes & Cloud Kitchens",
        "wow_feature": "Rider Handover Timing & Packing-Station Proof",
        "default_zones": [
            {"name": "Rider Handover Counter", "type": "count"},
            {"name": "Kitchen Pass", "type": "intrusion"},
        ],
        "sop_checks": ["Kitchen Opening Routine", "Hygiene & Uniform Check", "Cash Counter Secure"],
        "kpis": ["Rider wait time", "Table turnaround", "Hygiene pass rate"],
        "recommended_modules": ["opencv_health", "face_blur", "supervision", "mediapipe", "telegram_alerts"],
    },
    "factory": {
        "key": "factory",
        "name": "Small Factories & Workshops",
        "wow_feature": "Monthly Safety Audit Pack + PPE Compliance",
        "default_zones": [
            {"name": "High-Voltage / Restricted Bay", "type": "intrusion"},
            {"name": "Assembly Line 1", "type": "count"},
        ],
        "sop_checks": ["PPE Vest & Helmet Check", "Fire Exit Unblocked", "End-of-Shift Housekeeping"],
        "kpis": ["PPE compliance %", "Zone violations", "Idle machine hours"],
        "recommended_modules": ["opencv_health", "supervision", "yolox", "onnxruntime", "telegram_alerts"],
    },
    "warehouse": {
        "key": "warehouse",
        "name": "Warehouses, Godowns & Logistics",
        "wow_feature": "Dispatch Proof Clips & Truck Detention Clock",
        "default_zones": [
            {"name": "Loading Dock", "type": "count"},
            {"name": "Main Gate", "type": "line"},
        ],
        "sop_checks": ["Shutter Locked After Hours", "Dock Bay Clear", "Gate Vehicle Log"],
        "kpis": ["Dock turnaround time", "After-hours entries", "Disputes resolved"],
        "recommended_modules": ["opencv_health", "fast_alpr", "paddleocr", "supervision", "telegram_alerts"],
    },
    "clinic": {
        "key": "clinic",
        "name": "Clinics & Hospitals",
        "wow_feature": "Live Waiting-Time Estimate + Privacy-by-Default",
        "default_zones": [
            {"name": "Waiting Lounge", "type": "count"},
            {"name": "Pharmacy / Records Store", "type": "intrusion"},
        ],
        "sop_checks": ["Reception Covered", "Pharmacy Locked After Hours", "Corridor Clear"],
        "kpis": ["Average wait time", "Restricted-room alerts", "Faces auto-blurred"],
        "recommended_modules": ["opencv_health", "face_blur", "mediapipe", "supervision"],
    },
    "school": {
        "key": "school",
        "name": "Schools, Colleges & Hostels",
        "wow_feature": "Morning Curfew & Gate Report + One-Tap Incident Pack",
        "default_zones": [
            {"name": "Main Gate", "type": "line"},
            {"name": "Lab / Records Room", "type": "intrusion"},
        ],
        "sop_checks": ["Gate Schedule", "After-Hours Perimeter Clear", "Minors Face-Blur Active"],
        "kpis": ["After-hours entries", "Incident resolution time", "Gate congestion"],
        "recommended_modules": ["opencv_health", "face_blur", "supervision", "telegram_alerts"],
    },
    "society": {
        "key": "society",
        "name": "Residential Societies & Offices",
        "wow_feature": "Self-Filling Visitor & Vehicle Plate Log",
        "default_zones": [
            {"name": "Entry Barrier", "type": "line"},
            {"name": "No-Parking Bay", "type": "intrusion"},
        ],
        "sop_checks": ["Guard Post Staffed", "Night Perimeter Clear", "Common-Area Lights"],
        "kpis": ["Gate wait time", "Parking violations", "Camera uptime %"],
        "recommended_modules": ["opencv_health", "fast_alpr", "supervision", "telegram_alerts"],
    },
    "petrol_pump": {
        "key": "petrol_pump",
        "name": "Petrol Pumps, Parking & Showrooms",
        "wow_feature": "Bay Utilisation & Turnaround Dashboard",
        "default_zones": [
            {"name": "Fuel / Service Bay 1", "type": "count"},
            {"name": "Cash Cabin", "type": "intrusion"},
        ],
        "sop_checks": ["Forecourt Clear", "Cash Cabin Secure", "Night Lighting Check"],
        "kpis": ["Bay turnaround time", "Queue length", "After-hours alerts"],
        "recommended_modules": ["opencv_health", "fast_alpr", "supervision", "telegram_alerts"],
    },
    "salon_gym": {
        "key": "salon_gym",
        "name": "Salons, Gyms & Coaching Centres",
        "wow_feature": "Empty-Hour Map for Targeted Offers",
        "default_zones": [
            {"name": "Reception Desk", "type": "count"},
            {"name": "Floor / Equipment Area", "type": "count"},
        ],
        "sop_checks": ["Reception Covered", "Morning Cleanliness", "Closing Lock Check"],
        "kpis": ["Peak vs empty hours", "Reception wait time", "Equipment utilisation"],
        "recommended_modules": ["opencv_health", "face_blur", "supervision"],
    },
    "hotel": {
        "key": "hotel",
        "name": "Hotels & Guesthouses",
        "wow_feature": "Fire-Exit Blocked Alert + Common-Area Evidence Pack",
        "default_zones": [
            {"name": "Fire Exit Corridor", "type": "intrusion"},
            {"name": "Lobby Check-In", "type": "count"},
        ],
        "sop_checks": ["Fire Exit Unblocked", "Reception Covered 24x7", "Night Entrance Check"],
        "kpis": ["Check-in wait time", "Blocked-exit incidents", "Complaint resolution"],
        "recommended_modules": ["opencv_health", "face_blur", "fast_alpr", "supervision", "telegram_alerts"],
    },
}


def get_vertical_pack(business_type: str) -> dict[str, Any]:
    key = (business_type or "retail").lower().strip()
    return VERTICAL_PACKS.get(key, VERTICAL_PACKS["retail"])
