"""Phase 29: Vertical Annotation Schema, Market Tiers & Real Model Registry Tests."""

import pytest


def test_all_vertical_schemas_and_classes():
    from edge_core.vertical_training.annotation_schema import (
        VERTICAL_SCHEMAS,
        get_alert_classes,
        get_class_names,
        get_critical_classes,
        get_schema,
    )

    for v in ("retail", "restaurant", "industrial", "services", "farming"):
        assert v in VERTICAL_SCHEMAS
        assert len(get_class_names(v)) >= 8
        assert len(get_alert_classes(v)) >= 1
        assert len(get_critical_classes(v)) >= 1
    with pytest.raises(ValueError):
        get_schema("unknown")


def test_market_tiers_and_gtm():
    from edge_core.vertical_training.market_tiers import get_all_tiers, get_full_market_plan, get_vertical_gtm

    tiers = get_all_tiers()
    assert {t["tier_key"] for t in tiers} == {"freemium", "starter", "professional", "enterprise"}
    for v in ("retail", "restaurant", "industrial", "services", "farming"):
        assert "usp" in get_vertical_gtm(v)
    assert len(get_full_market_plan()["tiers"]) == 4
