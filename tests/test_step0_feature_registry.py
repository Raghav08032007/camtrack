"""Step 0: Feature Registry & Truth Audit Tests."""

from cryptography.fernet import Fernet


def test_features_yaml_valid_and_no_unverified_real():
    from edge_core.feature_registry import load_feature_registry

    reg = load_feature_registry()
    features = reg["features"]
    assert len(features) >= 20

    allowed = {"REAL", "BETA", "EXPERIMENTAL", "DISABLED", "NOT_FEASIBLE"}
    for feat in features:
        assert feat["status"] in allowed
        # Step 0 rule: no feature starts as REAL or BETA without measured real-video evidence
        assert feat["status"] in {"EXPERIMENTAL", "DISABLED", "NOT_FEASIBLE"}
        assert "known_limits" in feat
        assert "input_source" in feat


def test_registry_endpoint_and_disabled_gate():
    from backend.app import create_app

    app = create_app({
        "TESTING": True,
        "ENFORCE_FEATURE_REGISTRY": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "JWT_SECRET_KEY": "step0-test-secret-key-at-least-32-bytes!",
        "FERNET_KEY": Fernet.generate_key().decode(),
        "ENABLE_SCHEDULER": False,
    })
    c = app.test_client()

    r = c.get("/api/features/registry")
    assert r.status_code == 200
    data = r.get_json()
    assert "/efficiency" in data["disabled_routes"]
    assert "/vertical-ai" in data["disabled_routes"]
    assert "/pain-points" in data["disabled_routes"]

    # Disabled routes must return 403 FEATURE_DISABLED when gate is enforced
    for ep in ("/api/verticals/models", "/api/efficiency/dashboard", "/api/pain-points/dashboard", "/api/owner-watch/notes"):
        blocked = c.get(ep)
        assert blocked.status_code == 403
        assert blocked.get_json()["reason_code"] == "FEATURE_DISABLED"
