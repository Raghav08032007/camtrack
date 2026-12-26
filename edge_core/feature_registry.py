"""Machine-readable feature registry loader backed by features.yaml."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
FEATURES_YAML_PATH = REPO_ROOT / "features.yaml"

VISIBLE_STATUSES = {"REAL", "BETA", "EXPERIMENTAL"}
ALL_STATUSES = VISIBLE_STATUSES | {"DISABLED", "NOT_FEASIBLE"}


@lru_cache(maxsize=1)
def load_feature_registry(path: str | None = None) -> dict[str, Any]:
    """Load and parse features.yaml from the repository root."""
    target = Path(path) if path else FEATURES_YAML_PATH
    if not target.exists():
        raise RuntimeError("Feature registry is missing; refusing to enable unverified features")
    data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    features = data.get("features") or []
    return {"version": str(data.get("version", "1.0")), "updated_at": data.get("updated_at", ""), "features": features}


def feature_prefixes(feat: dict[str, Any]) -> list[str]:
    """Backend path prefixes owned by a feature (``backend_prefix`` or ``backend_prefixes``)."""
    out: list[str] = []
    if feat.get("backend_prefix"):
        out.append(str(feat["backend_prefix"]))
    out.extend(str(p) for p in (feat.get("backend_prefixes") or []) if p)
    return out


def _path_matches(path: str, prefix: str) -> bool:
    prefix = prefix.rstrip("/")
    return path == prefix or path.startswith(prefix + "/")


def disabled_feature_for_path(path: str) -> dict[str, Any] | None:
    """Return the DISABLED/NOT_FEASIBLE feature that owns ``path``, if any."""
    for feat in load_feature_registry()["features"]:
        if str(feat.get("status", "DISABLED")).upper() in VISIBLE_STATUSES:
            continue
        if any(_path_matches(path, p) for p in feature_prefixes(feat)):
            return feat
    return None


def feature_id_for_path(path: str) -> str | None:
    """Id of the feature whose backend prefix matches ``path`` most specifically (longest prefix), or None."""
    best, best_len = None, -1
    for feat in load_feature_registry()["features"]:
        for p in feature_prefixes(feat):
            if _path_matches(path, p) and len(p.rstrip("/")) > best_len:
                best, best_len = feat.get("id"), len(p.rstrip("/"))
    return best


def get_feature(feature_id: str) -> dict[str, Any] | None:
    """Return a single feature entry by id."""
    for feat in load_feature_registry()["features"]:
        if feat.get("id") == feature_id:
            return feat
    return None


def is_feature_enabled(feature_id: str) -> bool:
    """Return True only when a feature is REAL, BETA, or EXPERIMENTAL (not DISABLED/NOT_FEASIBLE)."""
    feat = get_feature(feature_id)
    if not feat:
        return False
    return str(feat.get("status", "DISABLED")).upper() in VISIBLE_STATUSES


def get_registry_summary() -> dict[str, Any]:
    """Return full registry with counts by status and visible routes for frontend/backend gating."""
    reg = load_feature_registry()
    features = reg["features"]
    counts: dict[str, int] = {}
    disabled_routes: list[str] = []
    route_badges: dict[str, str] = {}

    for feat in features:
        st = str(feat.get("status", "DISABLED")).upper()
        counts[st] = counts.get(st, 0) + 1
        route = feat.get("frontend_route")
        if route:
            if st not in VISIBLE_STATUSES:
                disabled_routes.append(route)
            else:
                route_badges[route] = st

    return {
        "version": reg["version"],
        "updated_at": reg.get("updated_at", ""),
        "counts": counts,
        "disabled_routes": sorted(set(disabled_routes)),
        "route_badges": route_badges,
        "features": features,
    }
