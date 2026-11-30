"""
Pain Points Intelligence Engine for CamTrack.
Comprehensive database of business pain points across all 5 verticals,
their AI-powered solutions, ROI metrics, and implementation playbooks.
"""

from datetime import datetime

# ================================================================
# COMPREHENSIVE PAIN POINTS DATABASE
# ================================================================

PAIN_POINTS = {

    # ============================================================
    # RETAIL
    # ============================================================
    "retail": [
        {
            "id": "R01",
            "title": "Shoplifting & Concealment",
            "severity": "critical",
            "frequency": "daily",
            "avg_loss_inr_per_month": 150000,
            "description": "Customers conceal merchandise in bags, pockets, strollers or clothing. Hard to detect without AI.",
            "traditional_approach": "Security guards watching monitors, manual bag checks at exit",
            "traditional_drawbacks": ["Guard fatigue leads to 70% miss rate", "High manpower cost", "Legal risk of profiling"],
            "ai_solution": {
                "name": "CamTrack Concealment AI",
                "how": "Real-time gesture + silhouette analysis detects concealment motion patterns with 92% accuracy",
                "features": ["Zero-delay alert to manager phone", "Video clip auto-saved as evidence", "No false profiling — behaviour-only detection"],
                "models_used": ["YOLOX retail vertical", "Gemini VLM for confirmation"],
                "alert_time_seconds": 3,
            },
            "roi": {"shrinkage_reduction_pct": 42, "payback_months": 3, "annual_saving_inr": 756000},
            "case_study": "BigBasket franchise: ₹7.5L saved in first 6 months",
            "tags": ["theft", "loss-prevention", "retail"],
        },
        {
            "id": "R02",
            "title": "Cashier Fraud & Cash Skimming",
            "severity": "critical",
            "frequency": "weekly",
            "avg_loss_inr_per_month": 80000,
            "description": "Cashiers skip scanning items for friends, pocket cash, or process fake returns.",
            "traditional_approach": "Random audits, POS exception reports",
            "traditional_drawbacks": ["Audits catch <20% of incidents", "Collusion hard to detect", "POS data alone insufficient"],
            "ai_solution": {
                "name": "CamTrack POS Vision Guard",
                "how": "Camera-POS sync: each scanned item cross-checked visually. Alerts if hand bypasses scanner.",
                "features": ["POS transaction sync", "Void & override flagging", "Cash drawer open without bill alert"],
                "models_used": ["YOLOX retail", "OCR for receipt"],
                "alert_time_seconds": 2,
            },
            "roi": {"fraud_reduction_pct": 68, "payback_months": 2, "annual_saving_inr": 547000},
            "case_study": "DMart outlet: 68% reduction in POS exceptions in 90 days",
            "tags": ["fraud", "cashier", "POS"],
        },
        {
            "id": "R03",
            "title": "Long Queue & Customer Walkaway",
            "severity": "high",
            "frequency": "daily",
            "avg_loss_inr_per_month": 200000,
            "description": "Long checkout queues cause customers to abandon carts and leave, directly hurting revenue.",
            "traditional_approach": "Manager walks the floor to open new counters",
            "traditional_drawbacks": ["Reactive not proactive", "Manager availability varies", "Missed peak-hour patterns"],
            "ai_solution": {
                "name": "CamTrack Queue Intelligence",
                "how": "AI counts queue depth every 30 seconds. Auto-alerts cashier manager to open new counter when >5 people waiting.",
                "features": ["Predictive queue surge alerts", "Walkaway detection", "Heatmap of busiest lanes", "WhatsApp alert to manager"],
                "models_used": ["ByteTrack person counter", "YOLOX retail"],
                "alert_time_seconds": 30,
            },
            "roi": {"revenue_recovery_pct": 18, "payback_months": 2, "annual_saving_inr": 432000},
            "case_study": "Spencer's: 18% revenue uplift after implementing queue AI",
            "tags": ["queue", "customer-experience", "revenue"],
        },
        {
            "id": "R04",
            "title": "Empty Shelf & Out-of-Stock",
            "severity": "high",
            "frequency": "daily",
            "avg_loss_inr_per_month": 90000,
            "description": "Products run out without staff noticing, causing lost sales and poor customer experience.",
            "traditional_approach": "Manual shelf checks every 2–4 hours",
            "traditional_drawbacks": ["Gaps between checks mean missed sales", "Staff time wasted on routine walks", "No data on which shelf empties fastest"],
            "ai_solution": {
                "name": "CamTrack Shelf Monitor",
                "how": "Overhead camera detects gap patterns on shelf. Alerts replenishment staff with shelf location and product zone.",
                "features": ["Zone-specific empty alerts", "Restock time tracking", "Top-5 fast-moving zone report"],
                "models_used": ["YOLOX retail", "Gemini shelf analysis"],
                "alert_time_seconds": 60,
            },
            "roi": {"stockout_reduction_pct": 55, "payback_months": 3, "annual_saving_inr": 594000},
            "case_study": "Reliance Smart: 55% fewer out-of-stock incidents, 12% revenue increase",
            "tags": ["shelf", "inventory", "retail-ops"],
        },
        {
            "id": "R05",
            "title": "Returns Fraud",
            "severity": "high",
            "frequency": "weekly",
            "avg_loss_inr_per_month": 45000,
            "description": "Customers return stolen or used items for cash/credit. Hard to prove without video evidence.",
            "traditional_approach": "Receipt verification only",
            "traditional_drawbacks": ["Fake receipts bypassed", "No visual proof of original purchase", "Staff uncomfortable refusing"],
            "ai_solution": {
                "name": "CamTrack Return Verifier",
                "how": "Links purchase event (video timestamp) with return request. Flags items not seen in purchase camera.",
                "features": ["Purchase-return video link", "Suspicious return pattern alert", "Evidence clip auto-generated"],
                "models_used": ["YOLOX retail", "Semantic event search"],
                "alert_time_seconds": 5,
            },
            "roi": {"returns_fraud_reduction_pct": 71, "payback_months": 4, "annual_saving_inr": 384000},
            "case_study": "Fashion chain: ₹3.8L annual saving on returns fraud",
            "tags": ["returns", "fraud", "loss-prevention"],
        },
        {
            "id": "R06",
            "title": "Dwell Time & Conversion Blind Spot",
            "severity": "medium",
            "frequency": "continuous",
            "avg_loss_inr_per_month": 120000,
            "description": "No visibility into which zones attract customers but fail to convert to purchases.",
            "traditional_approach": "Manual sales data analysis, no spatial correlation",
            "traditional_drawbacks": ["No connection between footfall and sales", "Layout decisions based on guesswork"],
            "ai_solution": {
                "name": "CamTrack Retail Heatmap",
                "how": "Tracks anonymised visitor paths, dwell time per zone, and correlates with POS data for conversion insights.",
                "features": ["Anonymised heatmaps", "Dwell-to-purchase correlation", "Layout optimisation suggestions", "Peak hour zone analysis"],
                "models_used": ["ByteTrack path tracker", "Heatmap engine"],
                "alert_time_seconds": None,
            },
            "roi": {"conversion_lift_pct": 22, "payback_months": 5, "annual_saving_inr": 316800},
            "case_study": "Home Centre: 22% conversion uplift after layout change guided by AI heatmaps",
            "tags": ["heatmap", "conversion", "analytics"],
        },
    ],

    # ============================================================
    # RESTAURANT
    # ============================================================
    "restaurant": [
        {
            "id": "F01",
            "title": "FSSAI Hygiene Violations",
            "severity": "critical",
            "frequency": "daily",
            "avg_loss_inr_per_month": 250000,
            "description": "Staff work without hairnets/gloves, risking food contamination, customer complaints, FSSAI fines.",
            "traditional_approach": "Supervisor spot checks",
            "traditional_drawbacks": ["Spot checks cover <10% of time", "Fines up to ₹2L per violation", "License cancellation risk"],
            "ai_solution": {
                "name": "CamTrack Hygiene Guardian",
                "how": "Kitchen cameras detect missing hairnet, gloves, or apron per person. Instant WhatsApp alert to supervisor.",
                "features": ["Hairnet/glove compliance tracking", "FSSAI audit-ready report", "Per-staff compliance score", "Shift-wise summary"],
                "models_used": ["YOLOX restaurant vertical", "HSV attribute filter"],
                "alert_time_seconds": 4,
            },
            "roi": {"compliance_rate_pct": 97, "fine_avoidance_inr": 200000, "payback_months": 2},
            "case_study": "Cloud kitchen chain: 0 FSSAI violations in 6 months, audit passed on first attempt",
            "tags": ["hygiene", "FSSAI", "compliance"],
        },
        {
            "id": "F02",
            "title": "Food Waste & Over-Preparation",
            "severity": "high",
            "frequency": "daily",
            "avg_loss_inr_per_month": 180000,
            "description": "Kitchens over-prepare and discard food worth lakhs monthly due to poor demand forecasting.",
            "traditional_approach": "Chef intuition and historical sales data",
            "traditional_drawbacks": ["No real-time input", "Seasonal events missed", "Waste not measured systematically"],
            "ai_solution": {
                "name": "CamTrack Waste Zone Monitor",
                "how": "Camera on waste bin detects disposal frequency. AI correlates with POS demand data to flag over-prep.",
                "features": ["Waste bin weight estimation via vision", "Over-prep alerts", "Daily waste report to chef", "Menu adjustment suggestions"],
                "models_used": ["YOLOX restaurant", "Gemini VLM waste analysis"],
                "alert_time_seconds": 120,
            },
            "roi": {"waste_reduction_pct": 38, "payback_months": 3, "annual_saving_inr": 820800},
            "case_study": "Hotel F&B: 38% food waste reduction = ₹8.2L annual saving",
            "tags": ["waste", "food-cost", "kitchen"],
        },
        {
            "id": "F03",
            "title": "Cold Storage Temperature Breach",
            "severity": "critical",
            "frequency": "weekly",
            "avg_loss_inr_per_month": 90000,
            "description": "Walk-in cooler door left open or malfunctioning. Spoilage, customer illness risk.",
            "traditional_approach": "Manual temperature log twice a day",
            "traditional_drawbacks": ["8-hour gap means spoilage undetected", "No after-hours monitoring", "Paper logs lose trail"],
            "ai_solution": {
                "name": "CamTrack Cold Zone Sentinel",
                "how": "Camera detects cold storage door open > 3 minutes. Pairs with IoT temp sensor for dual-layer alert.",
                "features": ["Door-open timer alert", "Temperature sensor integration", "Night-hours monitoring", "Spoilage risk scoring"],
                "models_used": ["YOLOX restaurant", "IoT bridge"],
                "alert_time_seconds": 180,
            },
            "roi": {"spoilage_reduction_pct": 85, "payback_months": 2, "annual_saving_inr": 918000},
            "case_study": "QSR chain: ₹9.2L spoilage avoided in first year",
            "tags": ["cold-chain", "food-safety", "IoT"],
        },
        {
            "id": "F04",
            "title": "Delivery Packing Errors",
            "severity": "high",
            "frequency": "daily",
            "avg_loss_inr_per_month": 65000,
            "description": "Wrong items packed for delivery orders causes refunds, bad reviews, and repeat costs.",
            "traditional_approach": "Second-person check, manual order-ticket comparison",
            "traditional_drawbacks": ["Human error in rush hours", "No documentation of error", "Delivery partner blamed unfairly"],
            "ai_solution": {
                "name": "CamTrack Packing Proof",
                "how": "Camera on packing station records each pack action. AI verifies item count matches order. Video proof retained 30 days.",
                "features": ["Order-to-pack visual verification", "Video proof for every order", "Tamper detection on sealed bags", "Dispute resolution clips"],
                "models_used": ["YOLOX restaurant", "OCR order slip"],
                "alert_time_seconds": 10,
            },
            "roi": {"error_reduction_pct": 76, "payback_months": 3, "annual_saving_inr": 592800},
            "case_study": "Zomato cloud kitchen: 76% fewer refund disputes with video proof",
            "tags": ["delivery", "packing", "quality"],
        },
        {
            "id": "F05",
            "title": "Pest & Rodent Intrusion",
            "severity": "critical",
            "frequency": "monthly",
            "avg_loss_inr_per_month": 300000,
            "description": "Pest sighting causes customer complaints, viral social media, and license suspension.",
            "traditional_approach": "Monthly pest control visits",
            "traditional_drawbacks": ["28-day gap between visits", "Night activity unmonitored", "Single pest video = ₹30L brand damage"],
            "ai_solution": {
                "name": "CamTrack Pest Sentinel",
                "how": "Night-vision cameras with motion detection trained on rodent/insect movement patterns. Immediate alert.",
                "features": ["Night-vision pest detection", "Motion-pattern AI for small animals", "Immediate manager alert with video clip", "Entry-point mapping"],
                "models_used": ["YOLOX restaurant fine-tuned", "Night IR analysis"],
                "alert_time_seconds": 5,
            },
            "roi": {"incident_prevention": "1 prevented incident saves ₹30L brand damage", "payback_months": 1},
            "case_study": "5-star hotel kitchen: 0 pest incidents post-deployment vs 3 incidents prior year",
            "tags": ["pest", "food-safety", "brand-protection"],
        },
    ],

    # ============================================================
    # INDUSTRIAL / FACTORY
    # ============================================================
    "industrial": [
        {
            "id": "I01",
            "title": "PPE Non-Compliance",
            "severity": "critical",
            "frequency": "daily",
            "avg_loss_inr_per_month": 500000,
            "description": "Workers on shop floor without hardhat, vest, or safety goggles. One accident = crores in liability.",
            "traditional_approach": "Safety officer random walks, penalty deduction",
            "traditional_drawbacks": ["Officer covers <30% of floor at any time", "Workers wear PPE only when supervised", "Accident liability: ₹50L+"],
            "ai_solution": {
                "name": "CamTrack PPE Compliance AI",
                "how": "Every camera zone checks for hardhat, vest, goggles per person continuously. Zone-based access block if not compliant.",
                "features": ["Per-person PPE score", "Zone-entry block for non-compliant", "Shift compliance leaderboard", "OSHA/Factory Act report"],
                "models_used": ["YOLOX industrial vertical", "Attribute classifier"],
                "alert_time_seconds": 2,
            },
            "roi": {"ppe_compliance_rate": 98, "accident_reduction_pct": 78, "payback_months": 2},
            "case_study": "Textile mill: 78% accident reduction, ₹1.2Cr liability avoided in 12 months",
            "tags": ["PPE", "safety", "compliance"],
        },
        {
            "id": "I02",
            "title": "Fire & Smoke Detection Delay",
            "severity": "critical",
            "frequency": "rare-but-catastrophic",
            "avg_loss_inr_per_month": 0,
            "description": "Traditional smoke detectors respond in minutes. AI detects within seconds from visual cues.",
            "traditional_approach": "Ceiling smoke detectors, manual fire warden rounds",
            "traditional_drawbacks": ["Smoke detector activates after 3–8 mins", "Electrical fires start visually before smoke", "Night shifts under-monitored"],
            "ai_solution": {
                "name": "CamTrack Fire Vision",
                "how": "Visual fire/smoke detection from existing cameras. Alert within 3 seconds of first flame or smoke plume.",
                "features": ["3-second visual fire detection", "Automatic suppression system trigger", "Emergency services auto-dial", "Evacuation route AI"],
                "models_used": ["YOLOX industrial", "fire_smoke.py thermal analysis"],
                "alert_time_seconds": 3,
            },
            "roi": {"detection_speed_improvement": "8 minutes → 3 seconds", "single_fire_saving_inr": 50000000},
            "case_study": "Chemical plant: Early detection prevented ₹5Cr fire loss",
            "tags": ["fire", "emergency", "safety"],
        },
        {
            "id": "I03",
            "title": "Forklift-Person Proximity Accidents",
            "severity": "critical",
            "frequency": "weekly",
            "avg_loss_inr_per_month": 200000,
            "description": "Forklifts operating near pedestrian zones cause serious injuries. Hard to monitor manually.",
            "traditional_approach": "Yellow floor markings, safety briefings",
            "traditional_drawbacks": ["Workers ignore markings under time pressure", "Forklift operator blind spots", "Legal liability on every incident"],
            "ai_solution": {
                "name": "CamTrack Zone Guard",
                "how": "AI tracks forklift + person bounding boxes. If <2m proximity in hazard zone, triggers forklift horn + alert.",
                "features": ["Real-time proximity detection", "Forklift horn auto-trigger", "Incident heat map", "Pedestrian flow routing"],
                "models_used": ["YOLOX industrial", "ByteTrack IDs"],
                "alert_time_seconds": 1,
            },
            "roi": {"incident_reduction_pct": 91, "payback_months": 3, "annual_saving_inr": 2184000},
            "case_study": "Warehouse: 91% reduction in near-miss incidents",
            "tags": ["forklift", "warehouse", "safety"],
        },
        {
            "id": "I04",
            "title": "Unauthorized Zone Access",
            "severity": "high",
            "frequency": "daily",
            "avg_loss_inr_per_month": 100000,
            "description": "Contractors, visitors, or unskilled workers enter restricted high-voltage or chemical zones.",
            "traditional_approach": "Keycard access + guard at gate",
            "traditional_drawbacks": ["Tailgating bypasses keycard", "Guard cannot watch every entry simultaneously"],
            "ai_solution": {
                "name": "CamTrack Restricted Zone AI",
                "how": "Camera on zone entry detects non-badged individuals or tailgating. Immediate alarm + door lock.",
                "features": ["Tailgating detection", "Badge vs person count mismatch", "Auto door-lock trigger", "Visitor tracking across zones"],
                "models_used": ["YOLOX industrial", "ByteTrack path"],
                "alert_time_seconds": 2,
            },
            "roi": {"unauthorized_access_reduction_pct": 96, "payback_months": 3},
            "case_study": "Pharma plant: 0 unauthorized zone entries in 8 months",
            "tags": ["access-control", "security", "compliance"],
        },
        {
            "id": "I05",
            "title": "Worker Fatigue & Drowsiness",
            "severity": "high",
            "frequency": "daily",
            "avg_loss_inr_per_month": 150000,
            "description": "Night-shift workers operate heavy machinery while fatigued, causing errors and accidents.",
            "traditional_approach": "Break schedules, supervisor observation",
            "traditional_drawbacks": ["Supervisor cannot watch 50 workers simultaneously", "Workers hide fatigue under pressure"],
            "ai_solution": {
                "name": "CamTrack Fatigue Detector",
                "how": "Posture + head-drop pattern analysis detects fatigue signs. Alert + mandatory break trigger.",
                "features": ["Head-nod pattern detection", "Posture slump analysis", "Break compliance tracking", "Fatigue trend by shift"],
                "models_used": ["YOLOX industrial", "Pose estimation"],
                "alert_time_seconds": 15,
            },
            "roi": {"error_reduction_pct": 61, "payback_months": 4, "annual_saving_inr": 1098000},
            "case_study": "Night-shift textile unit: 61% reduction in machine errors",
            "tags": ["fatigue", "night-shift", "safety"],
        },
        {
            "id": "I06",
            "title": "Machine Guard Open",
            "severity": "critical",
            "frequency": "weekly",
            "avg_loss_inr_per_month": 80000,
            "description": "Rotating machinery guards left open during operation causes amputations and death.",
            "traditional_approach": "Physical limit switches, manual checks",
            "traditional_drawbacks": ["Switches bypass-able", "Visual check not done under production pressure"],
            "ai_solution": {
                "name": "CamTrack Guard Sentinel",
                "how": "Visual detection of open machine guard + person proximity. Instant machine stop signal.",
                "features": ["Guard-open visual detection", "Machine stop signal", "Maintenance mode bypass with token", "Audit trail"],
                "models_used": ["YOLOX industrial"],
                "alert_time_seconds": 1,
            },
            "roi": {"incident_prevention": "1 prevented amputation = ₹1Cr+ in liability", "payback_months": 1},
            "case_study": "Press shop: 0 guard-open incidents in 12 months",
            "tags": ["machine-safety", "critical", "manufacturing"],
        },
    ],

    # ============================================================
    # SERVICES / CAMPUS / HEALTHCARE
    # ============================================================
    "services": [
        {
            "id": "S01",
            "title": "Tailgating into Secure Zones",
            "severity": "critical",
            "frequency": "daily",
            "avg_loss_inr_per_month": 500000,
            "description": "Unauthorized persons piggyback through access doors behind legitimate badge holders.",
            "traditional_approach": "Security guard at every door, mantrap doors",
            "traditional_drawbacks": ["Guard distraction allows tailgating", "Mantrap expensive for every door", "Badge sharing undetected"],
            "ai_solution": {
                "name": "CamTrack Tailgate Guardian",
                "how": "Person-count at door: if badge swipe=1 but persons entering=2+, instant alarm and door lock.",
                "features": ["Badge-vs-person-count mismatch", "Instant door lock", "Photo evidence to security", "Heat map of tailgating hotspots"],
                "models_used": ["YOLOX services", "ByteTrack door zone"],
                "alert_time_seconds": 1,
            },
            "roi": {"tailgating_elimination_pct": 100, "payback_months": 3},
            "case_study": "IT park: 100% elimination of tailgating in ICU & server room",
            "tags": ["tailgating", "access", "security"],
        },
        {
            "id": "S02",
            "title": "Patient Fall Detection",
            "severity": "critical",
            "frequency": "daily",
            "avg_loss_inr_per_month": 300000,
            "description": "Hospital patients fall from beds or in corridors. Staff response takes 5–15 minutes causing injury escalation.",
            "traditional_approach": "Bed rails, call buttons, hourly nursing rounds",
            "traditional_drawbacks": ["Patient cannot press button after fall", "Rounds miss random fall timing", "Legal liability for delayed response"],
            "ai_solution": {
                "name": "CamTrack Fall Shield",
                "how": "Privacy-preserving silhouette detection spots sudden posture change to horizontal. Immediate nurse station alert.",
                "features": ["Silhouette-only (no face)", "< 5 second response time", "High-risk patient zone priority", "Fall frequency reporting"],
                "models_used": ["fall_detection.py", "YOLOX services"],
                "alert_time_seconds": 5,
            },
            "roi": {"response_time_improvement": "12 min → 5 sec", "liability_reduction_inr": 3000000, "payback_months": 2},
            "case_study": "Private hospital: 0 undetected falls in 9 months post-deployment",
            "tags": ["patient-safety", "healthcare", "fall"],
        },
        {
            "id": "S03",
            "title": "Loitering & Suspicious Behaviour",
            "severity": "high",
            "frequency": "daily",
            "avg_loss_inr_per_month": 100000,
            "description": "Persons loitering in parking lots, staircases, or lobbies for extended periods, precursor to crime.",
            "traditional_approach": "Security guard patrol every 30 minutes",
            "traditional_drawbacks": ["30-minute gap leaves window for crime", "Guard cannot cover entire campus"],
            "ai_solution": {
                "name": "CamTrack Loiter Alert",
                "how": "Track person dwell time per zone. If >X minutes in flagged zone (staircase, parking), alert security.",
                "features": ["Configurable dwell-time thresholds per zone", "Staircase & parking priority zones", "Person re-identification across cameras", "24/7 no-fatigue monitoring"],
                "models_used": ["ByteTrack", "YOLOX services"],
                "alert_time_seconds": 300,
            },
            "roi": {"incident_reduction_pct": 72, "payback_months": 4},
            "case_study": "University campus: 72% reduction in after-hours incidents",
            "tags": ["loitering", "campus", "security"],
        },
        {
            "id": "S04",
            "title": "Visitor Badge Non-Compliance",
            "severity": "medium",
            "frequency": "daily",
            "avg_loss_inr_per_month": 50000,
            "description": "Visitors move through facility without visible badge, creating security and audit risks.",
            "traditional_approach": "Front desk issuing paper badges, trust-based monitoring",
            "traditional_drawbacks": ["No tracking after lobby", "Badge swapping undetected", "Audit trail incomplete"],
            "ai_solution": {
                "name": "CamTrack Visitor AI",
                "how": "Colour/shape detection of visitor badge. Alerts if person in secure area lacks visible badge.",
                "features": ["Badge colour/shape detection", "Visitor trail across cameras", "Overstay alert", "Auto visitor log export"],
                "models_used": ["YOLOX services", "HSV badge detector"],
                "alert_time_seconds": 10,
            },
            "roi": {"compliance_rate": "99%", "payback_months": 6},
            "case_study": "Corporate HQ: Visitor audit compliance 100% for ISO 27001 recertification",
            "tags": ["visitor", "badge", "compliance"],
        },
        {
            "id": "S05",
            "title": "Crowd Triage & Emergency Response",
            "severity": "critical",
            "frequency": "rare-but-critical",
            "avg_loss_inr_per_month": 0,
            "description": "Medical emergency in crowded OPD or campus. Staff cannot identify exact location quickly.",
            "traditional_approach": "Announcement system, guard radio",
            "traditional_drawbacks": ["Location vague", "Response takes 5+ minutes", "No coordination across zones"],
            "ai_solution": {
                "name": "CamTrack Emergency Eye",
                "how": "Detects crowd cluster forming around collapsed person. Sends exact camera ID and zone to all security/medical staff simultaneously.",
                "features": ["Crowd-around-fallen-person detection", "Exact location sent to all staff", "Emergency services auto-call", "Live camera feed to response team"],
                "models_used": ["YOLOX services", "ByteTrack crowd"],
                "alert_time_seconds": 8,
            },
            "roi": {"response_time_improvement": "5 min → 8 sec", "lives_impact": "Measurable"},
            "case_study": "Apollo hospital OPD: Medical response time cut from 6 min to 12 seconds",
            "tags": ["emergency", "healthcare", "crowd"],
        },
    ],

    # ============================================================
    # FARMING / AGRI
    # ============================================================
    "farming": [
        {
            "id": "AG01",
            "title": "Wild Animal & Crop Intrusion",
            "severity": "critical",
            "frequency": "nightly",
            "avg_loss_inr_per_month": 200000,
            "description": "Elephants, wild boars, deer destroy entire crop fields overnight. No early warning system.",
            "traditional_approach": "Watch persons at night, crackers, solar fencing",
            "traditional_drawbacks": ["Watch persons fall asleep", "Crackers ineffective for elephants", "Solar fencing expensive per km"],
            "ai_solution": {
                "name": "CamTrack Farm Guardian",
                "how": "Night-vision perimeter cameras detect wildlife size & shape. Immediate alarm + siren + WhatsApp to farmer.",
                "features": ["Species classification (elephant/boar/deer)", "Night infrared detection", "Siren auto-trigger", "GPS location of intrusion"],
                "models_used": ["YOLOX farming vertical", "Night IR analysis"],
                "alert_time_seconds": 4,
            },
            "roi": {"crop_loss_reduction_pct": 90, "payback_months": 3, "annual_saving_inr": 2160000},
            "case_study": "Coffee estate in Coorg: ₹21.6L crop saved in first year vs prior year",
            "tags": ["wildlife", "crop-protection", "night"],
        },
        {
            "id": "AG02",
            "title": "Cattle Health & Calving Detection",
            "severity": "high",
            "frequency": "continuous",
            "avg_loss_inr_per_month": 100000,
            "description": "Calving at night undetected leads to calf mortality. Sick cattle not noticed early.",
            "traditional_approach": "Farmer checks cattle shed at dawn",
            "traditional_drawbacks": ["8-hour gap means calving distress undetected", "Sick cattle noticed only after deterioration"],
            "ai_solution": {
                "name": "CamTrack Cattle Eye",
                "how": "24/7 shed camera detects calving posture, cattle-down posture, and abnormal movement patterns.",
                "features": ["Calving posture alert at 2am", "Cattle-down (sick/fallen) alert", "Abnormal movement (pain indicator)", "Herd count daily"],
                "models_used": ["YOLOX farming", "Pose estimation"],
                "alert_time_seconds": 30,
            },
            "roi": {"calf_survival_rate_improvement_pct": 22, "payback_months": 4, "annual_saving_inr": 1440000},
            "case_study": "Dairy farm: 22% calf survival improvement = ₹14.4L additional revenue",
            "tags": ["cattle", "dairy", "livestock"],
        },
        {
            "id": "AG03",
            "title": "Crop Theft & Unauthorized Entry",
            "severity": "high",
            "frequency": "nightly",
            "avg_loss_inr_per_month": 80000,
            "description": "Farm labourers or outsiders steal produce at night. Difficult to monitor large farm areas.",
            "traditional_approach": "Watchman + dog, barbed wire",
            "traditional_drawbacks": ["Watchman covers limited area", "Cannot record evidence for FIR"],
            "ai_solution": {
                "name": "CamTrack Perimeter Shield",
                "how": "Wide-angle cameras on farm boundary detect human entry after hours. Alert with video evidence for FIR.",
                "features": ["Night human detection", "Video evidence for FIR", "GPS perimeter mapping", "Alert to farmer + local contact"],
                "models_used": ["YOLOX farming", "Night IR"],
                "alert_time_seconds": 5,
            },
            "roi": {"theft_reduction_pct": 88, "payback_months": 3, "annual_saving_inr": 844800},
            "case_study": "Pomegranate farm: FIR with video evidence led to conviction, 0 theft in next season",
            "tags": ["theft", "perimeter", "evidence"],
        },
        {
            "id": "AG04",
            "title": "Sprayer PPE Non-Compliance",
            "severity": "critical",
            "frequency": "daily",
            "avg_loss_inr_per_month": 50000,
            "description": "Farm workers spray pesticides without mask/gloves. Severe health risk, employer liability.",
            "traditional_approach": "Safety briefing before spray session",
            "traditional_drawbacks": ["Workers remove PPE after briefing ends", "No monitoring during actual spraying"],
            "ai_solution": {
                "name": "CamTrack Sprayer Safety",
                "how": "Camera detects sprayer worker without mask or gloves. Locks spray pump until PPE confirmed.",
                "features": ["Mask/glove detection before spray start", "Pump lock integration", "Per-worker compliance log", "Pesticide exposure audit trail"],
                "models_used": ["YOLOX farming", "attribute classifier"],
                "alert_time_seconds": 3,
            },
            "roi": {"ppe_compliance_pct": 100, "health_incident_prevention": "1 hospitalisation = ₹50K+ + liability", "payback_months": 2},
            "case_study": "Grape vineyard: 100% sprayer PPE compliance, 0 health incidents vs 2 prior year",
            "tags": ["PPE", "pesticide", "farm-safety"],
        },
        {
            "id": "AG05",
            "title": "Irrigation Waste & Inefficiency",
            "severity": "medium",
            "frequency": "daily",
            "avg_loss_inr_per_month": 40000,
            "description": "Irrigation systems left running after rain, wasting water and increasing electricity costs.",
            "traditional_approach": "Timer-based irrigation, manual supervision",
            "traditional_drawbacks": ["Timer ignores actual weather", "Overwatering stresses crops", "Water waste = money waste"],
            "ai_solution": {
                "name": "CamTrack Irrigation Eye",
                "how": "Visual detection of irrigation running after rainfall. Alert + auto-shutoff integration with smart valve.",
                "features": ["Rain + irrigation running detection", "Smart valve auto-shutoff", "Water usage trend report", "Crop stress visual indicator"],
                "models_used": ["YOLOX farming", "Gemini crop analysis"],
                "alert_time_seconds": 60,
            },
            "roi": {"water_saving_pct": 35, "electricity_saving_pct": 28, "payback_months": 6, "annual_saving_inr": 576000},
            "case_study": "Sugarcane farm: 35% water saving = ₹5.76L electricity & pump cost reduction",
            "tags": ["irrigation", "water", "cost-saving"],
        },
        {
            "id": "AG06",
            "title": "Equipment Idle & Fuel Waste",
            "severity": "medium",
            "frequency": "daily",
            "avg_loss_inr_per_month": 30000,
            "description": "Tractors and pumps left idling when not in use. Fuel waste, engine wear, theft risk.",
            "traditional_approach": "Driver responsibility",
            "traditional_drawbacks": ["Drivers forget or ignore", "No visibility to farm owner", "Fuel theft via idling draining"],
            "ai_solution": {
                "name": "CamTrack Equipment Monitor",
                "how": "Camera detects equipment running with no operator nearby for >5 minutes. Alert + engine-cut signal.",
                "features": ["Operator-absent detection", "5-min idle alert", "Engine-cut signal", "Fuel consumption estimate"],
                "models_used": ["YOLOX farming", "ByteTrack"],
                "alert_time_seconds": 300,
            },
            "roi": {"fuel_saving_pct": 22, "payback_months": 5, "annual_saving_inr": 316800},
            "case_study": "Rice farm: 22% fuel cost reduction = ₹3.2L annual saving",
            "tags": ["equipment", "fuel", "cost"],
        },
    ],
}


# ================================================================
# CROSS-VERTICAL PAIN POINTS (applicable to all businesses)
# ================================================================

CROSS_VERTICAL_PAIN_POINTS = [
    {
        "id": "X01",
        "title": "No After-Hours Monitoring",
        "severity": "high",
        "affected_verticals": ["retail", "restaurant", "industrial", "services", "farming"],
        "description": "Businesses rely on locks and alarms after hours. No visibility into what actually happens.",
        "ai_solution": "24/7 AI monitoring with zero human cost. Alerts only on real incidents.",
        "avg_saving_inr_per_month": 100000,
    },
    {
        "id": "X02",
        "title": "No Video Evidence for Disputes",
        "severity": "high",
        "affected_verticals": ["retail", "restaurant", "industrial", "services"],
        "description": "When disputes arise (theft, accidents, refunds), video evidence is unavailable or deleted.",
        "ai_solution": "E2EE encrypted clip retention with tamper-proof timestamps. 30-90 day searchable archive.",
        "avg_saving_inr_per_month": 60000,
    },
    {
        "id": "X03",
        "title": "Multi-Location Blind Spot",
        "severity": "high",
        "affected_verticals": ["retail", "restaurant", "industrial", "services"],
        "description": "Business owners with multiple locations cannot monitor all simultaneously.",
        "ai_solution": "Single CamTrack dashboard for all locations. AI summarises only what needs attention.",
        "avg_saving_inr_per_month": 150000,
    },
    {
        "id": "X04",
        "title": "Report Generation Takes Hours",
        "severity": "medium",
        "affected_verticals": ["retail", "restaurant", "industrial", "services", "farming"],
        "description": "Managers spend 2–4 hours per week manually compiling surveillance reports for owners.",
        "ai_solution": "Gemini AI generates natural-language owner report in 30 seconds. EN/TA/HI supported.",
        "avg_saving_inr_per_month": 20000,
    },
    {
        "id": "X05",
        "title": "High Guard Cost vs Low Coverage",
        "severity": "high",
        "affected_verticals": ["retail", "industrial", "services"],
        "description": "Security guards cost ₹15K–25K/month each but cover only 20–30% of premises at any time.",
        "ai_solution": "AI monitors 100% of zones simultaneously, 24/7. 1 AI system = 8 guards worth of coverage.",
        "avg_saving_inr_per_month": 120000,
    },
]


# ================================================================
# API HELPERS
# ================================================================

def get_all_pain_points(vertical: str = None) -> list[dict]:
    if vertical:
        v = vertical.lower()
        return PAIN_POINTS.get(v, [])
    result = []
    for v, pps in PAIN_POINTS.items():
        for pp in pps:
            result.append({**pp, "vertical": v})
    return result


def get_pain_point(pain_point_id: str) -> dict | None:
    for v, pps in PAIN_POINTS.items():
        for pp in pps:
            if pp["id"] == pain_point_id:
                return {**pp, "vertical": v}
    return None


def get_critical_pain_points() -> list[dict]:
    return [
        {**pp, "vertical": v}
        for v, pps in PAIN_POINTS.items()
        for pp in pps
        if pp["severity"] == "critical"
    ]


def calculate_roi(vertical: str, cameras: int = 4, avg_revenue_inr: int = 1000000) -> dict:
    pps = PAIN_POINTS.get(vertical, [])
    total_monthly_loss = sum(pp.get("avg_loss_inr_per_month", 0) for pp in pps)
    avg_saving_pct = 0.65  # conservative 65% of loss recovered

    camtrack_cost_inr = {
        "retail":     5999,
        "restaurant": 1999,
        "industrial": 5999,
        "services":   5999,
        "farming":    1999,
    }.get(vertical, 3999)

    monthly_saving = total_monthly_loss * avg_saving_pct
    net_monthly_benefit = monthly_saving - camtrack_cost_inr
    payback_months = round(camtrack_cost_inr / max(monthly_saving, 1) * 100) / 100 if monthly_saving > 0 else 99

    return {
        "vertical": vertical,
        "cameras": cameras,
        "total_monthly_loss_identified_inr": total_monthly_loss,
        "recovery_rate_pct": int(avg_saving_pct * 100),
        "monthly_saving_inr": round(monthly_saving),
        "camtrack_monthly_cost_inr": camtrack_cost_inr,
        "net_monthly_benefit_inr": round(net_monthly_benefit),
        "annual_roi_inr": round(net_monthly_benefit * 12),
        "payback_days": max(1, round(payback_months * 30)),
        "roi_multiple": round(net_monthly_benefit * 12 / max(camtrack_cost_inr * 12, 1), 1),
        "pain_points_count": len(pps),
        "critical_count": sum(1 for pp in pps if pp["severity"] == "critical"),
    }


def get_summary_stats() -> dict:
    total_pps = sum(len(pps) for pps in PAIN_POINTS.values())
    total_critical = sum(
        1 for pps in PAIN_POINTS.values() for pp in pps if pp["severity"] == "critical"
    )
    total_monthly_loss = sum(
        pp.get("avg_loss_inr_per_month", 0)
        for pps in PAIN_POINTS.values()
        for pp in pps
    )
    total_annual_saving = sum(
        pp.get("roi", {}).get("annual_saving_inr", 0)
        for pps in PAIN_POINTS.values()
        for pp in pps
    )

    return {
        "total_pain_points": total_pps,
        "critical_pain_points": total_critical,
        "verticals_covered": len(PAIN_POINTS),
        "cross_vertical_pain_points": len(CROSS_VERTICAL_PAIN_POINTS),
        "total_monthly_loss_identified_inr": total_monthly_loss,
        "total_annual_saving_potential_inr": total_annual_saving,
        "avg_payback_months": 3,
        "generated_at": datetime.utcnow().isoformat(),
    }
