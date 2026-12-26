"""Phase 0: feature registry and truth-audit gate tests."""

from cryptography.fernet import Fernet

from edge_core.feature_registry import ALL_STATUSES, feature_prefixes, load_feature_registry


def _app(enforce: bool = True):
    from backend.app import create_app

    return create_app({
        "TESTING": True,
        "ENFORCE_FEATURE_REGISTRY": enforce,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "JWT_SECRET_KEY": "step0-test-secret-key-at-least-32-bytes!",
        "FERNET_KEY": Fernet.generate_key().decode(),
        "ENABLE_SCHEDULER": False,
    })


def test_every_feature_has_status_and_nothing_is_promoted_without_evidence():
    features = load_feature_registry()["features"]
    assert len(features) >= 15
    ids = [f["id"] for f in features]
    assert len(ids) == len(set(ids)), "feature ids must be unique"
    for feat in features:
        assert feat["status"] in ALL_STATUSES, feat["id"]
        # No real-footage measurement exists yet, so nothing may be REAL or BETA.
        assert feat["status"] in {"EXPERIMENTAL", "DISABLED", "NOT_FEASIBLE"}, feat["id"]
        for key in ("name", "vertical", "input_needed", "input_source", "known_limits", "plan_phase"):
            assert key in feat, (feat["id"], key)


def test_registry_endpoint_lists_disabled_routes_and_badges():
    c = _app().test_client()
    data = c.get("/api/features/registry").get_json()
    assert "/pricing" not in data["disabled_routes"]  # Phase 12: billing is EXPERIMENTAL
    assert data["route_badges"]["/pricing"] == "EXPERIMENTAL"
    assert data["route_badges"]["/retail"] == "EXPERIMENTAL"
    assert data["counts"]["EXPERIMENTAL"] >= 10


def test_disabled_feature_routes_answer_404():
    c = _app().test_client()
    for ep in ("/api/integrations/whatsapp-send",):
        r = c.post(ep, json={})
        assert r.status_code == 404, ep
        assert r.get_json()["reason_code"] == "FEATURE_DISABLED"
    assert c.get("/api/billing/plans").status_code == 200  # Phase 12: billing is EXPERIMENTAL, not disabled
    # A sibling path that only shares a prefix string must not be blocked by mistake.
    assert c.get("/api/integrations/status").status_code != 404


def test_removed_modules_are_gone():
    c = _app(enforce=False).test_client()
    for ep in ("/api/verticals/models", "/api/efficiency/dashboard", "/api/pain-points/dashboard",
               "/api/owner-watch/notes", "/api/farming40/command-center", "/api/retail30/summary/highlights",
               "/api/vision/repo-map", "/api/reports/accuracy-benchmark", "/api/clearcam/ptz-control"):
        assert c.get(ep).status_code in (404, 405), ep


def test_every_visible_prefix_is_served_by_a_route():
    app = _app(enforce=False)
    rules = [r.rule for r in app.url_map.iter_rules()]
    for feat in load_feature_registry()["features"]:
        if feat["status"] not in {"REAL", "BETA", "EXPERIMENTAL"}:
            continue
        for prefix in feature_prefixes(feat):
            assert any(r == prefix or r.startswith(prefix.rstrip("/") + "/") for r in rules), (feat["id"], prefix)
