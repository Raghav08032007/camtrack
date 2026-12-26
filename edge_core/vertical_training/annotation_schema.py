"""
Annotation Schema for each CamTrack business vertical.
Defines per-vertical class taxonomies, label IDs, and severity levels.
"""

VERTICAL_SCHEMAS = {
    "retail": {
        "version": "1.0",
        "description": "Retail store surveillance classes",
        "classes": [
            {"id": 0, "name": "cashier_active",        "severity": "info",    "alert": False},
            {"id": 1, "name": "cashier_idle",           "severity": "warning", "alert": True},
            # NOT_FEASIBLE (features.yaml): kept only so class ids stay stable; never alerts.
            {"id": 2, "name": "concealment_attempt",    "severity": "critical","alert": False, "not_feasible": True},
            {"id": 3, "name": "queue_walkaway",         "severity": "warning", "alert": True},
            {"id": 4, "name": "shelf_empty",            "severity": "warning", "alert": True},
            {"id": 5, "name": "customer_reach",         "severity": "info",    "alert": False},
            {"id": 6, "name": "shoplifting_suspected",  "severity": "critical","alert": False, "not_feasible": True},
            {"id": 7, "name": "returns_fraud",          "severity": "critical","alert": False, "not_feasible": True},
            {"id": 8, "name": "cash_handling",          "severity": "warning", "alert": True},
            {"id": 9, "name": "visitor_counting",       "severity": "info",    "alert": False},
        ],
        "input_size": [640, 640],
        "anchor_free": True,
        "base_model": "yolox_s",
    },

    "restaurant": {
        "version": "1.0",
        "description": "Restaurant & kitchen hygiene classes",
        "classes": [
            {"id": 0, "name": "hairnet_on",             "severity": "info",    "alert": False},
            {"id": 1, "name": "hairnet_missing",        "severity": "critical","alert": True},
            {"id": 2, "name": "glove_on",               "severity": "info",    "alert": False},
            {"id": 3, "name": "glove_missing",          "severity": "critical","alert": True},
            {"id": 4, "name": "hand_wash",              "severity": "info",    "alert": False},
            {"id": 5, "name": "waste_overflow",         "severity": "warning", "alert": True},
            {"id": 6, "name": "packing_in_progress",    "severity": "info",    "alert": False},
            {"id": 7, "name": "food_cross_contamination","severity": "critical","alert": True},
            {"id": 8, "name": "temp_zone_violation",    "severity": "warning", "alert": True},
            {"id": 9, "name": "pest_sighting",          "severity": "critical","alert": True},
        ],
        "input_size": [640, 640],
        "anchor_free": True,
        "base_model": "yolox_s",
    },

    "industrial": {
        "version": "1.0",
        "description": "Factory & industrial safety classes",
        "classes": [
            {"id": 0,  "name": "hardhat_on",             "severity": "info",    "alert": False},
            {"id": 1,  "name": "hardhat_off",            "severity": "critical","alert": True},
            {"id": 2,  "name": "safety_vest_on",         "severity": "info",    "alert": False},
            {"id": 3,  "name": "safety_vest_off",        "severity": "critical","alert": True},
            {"id": 4,  "name": "fire_smoke",             "severity": "critical","alert": True},
            {"id": 5,  "name": "forklift_near_person",   "severity": "critical","alert": True},
            {"id": 6,  "name": "door_blocked",           "severity": "warning", "alert": True},
            {"id": 7,  "name": "spill_detected",         "severity": "warning", "alert": True},
            {"id": 8,  "name": "machine_guard_open",     "severity": "critical","alert": True},
            {"id": 9,  "name": "worker_down",            "severity": "critical","alert": True},
            {"id": 10, "name": "unauthorized_zone",      "severity": "critical","alert": True},
            {"id": 11, "name": "ppe_compliant",          "severity": "info",    "alert": False},
        ],
        "input_size": [640, 640],
        "anchor_free": True,
        "base_model": "yolox_s",
    },

    "services": {
        "version": "1.0",
        "description": "Campus, clinic, and services facility classes",
        "classes": [
            {"id": 0,  "name": "tailgating",            "severity": "critical","alert": True},
            {"id": 1,  "name": "unauthorized_access",   "severity": "critical","alert": True},
            {"id": 2,  "name": "patient_fall",          "severity": "critical","alert": True},
            {"id": 3,  "name": "crowd_triage",          "severity": "warning", "alert": True},
            {"id": 4,  "name": "loitering",             "severity": "warning", "alert": True},
            {"id": 5,  "name": "violence_suspected",    "severity": "critical","alert": True},
            {"id": 6,  "name": "weapon_suspected",      "severity": "critical","alert": True},
            {"id": 7,  "name": "abandoned_object",      "severity": "warning", "alert": True},
            {"id": 8,  "name": "visitor_badge_ok",      "severity": "info",    "alert": False},
            {"id": 9,  "name": "visitor_badge_missing", "severity": "warning", "alert": True},
        ],
        "input_size": [640, 640],
        "anchor_free": True,
        "base_model": "yolox_s",
    },

    "farming": {
        "version": "1.0",
        "description": "Smart farming & agri-ops classes",
        "classes": [
            {"id": 0,  "name": "wild_animal",           "severity": "critical","alert": True},
            {"id": 1,  "name": "cattle_down",           "severity": "critical","alert": True},
            {"id": 2,  "name": "cattle_calving",        "severity": "warning", "alert": True},
            {"id": 3,  "name": "fire_smoke_field",      "severity": "critical","alert": True},
            {"id": 4,  "name": "unauthorized_person",   "severity": "critical","alert": True},
            {"id": 5,  "name": "sprayer_ppe_missing",   "severity": "critical","alert": True},
            {"id": 6,  "name": "irrigation_on",         "severity": "info",    "alert": False},
            {"id": 7,  "name": "crop_stress_visual",    "severity": "warning", "alert": True},
            {"id": 8,  "name": "equipment_idle",        "severity": "warning", "alert": True},
            {"id": 9,  "name": "worker_in_field",       "severity": "info",    "alert": False},
            {"id": 10, "name": "drone_detected",        "severity": "warning", "alert": True},
            {"id": 11, "name": "flood_water_visible",   "severity": "critical","alert": True},
        ],
        "input_size": [640, 640],
        "anchor_free": True,
        "base_model": "yolox_s",
    },
}


def get_schema(vertical: str) -> dict:
    """Return the annotation schema for a given vertical."""
    v = vertical.lower()
    if v not in VERTICAL_SCHEMAS:
        raise ValueError(f"Unknown vertical: {vertical}. Choose from {list(VERTICAL_SCHEMAS)}")
    return VERTICAL_SCHEMAS[v]


def get_class_names(vertical: str) -> list[str]:
    """Return ordered list of class name strings."""
    return [c["name"] for c in get_schema(vertical)["classes"]]


def get_alert_classes(vertical: str) -> list[str]:
    """Return class names that should trigger alerts."""
    return [c["name"] for c in get_schema(vertical)["classes"] if c["alert"]]


def get_critical_classes(vertical: str) -> list[str]:
    """Return class names with severity=critical."""
    return [c["name"] for c in get_schema(vertical)["classes"] if c["severity"] == "critical"]
