from datetime import date
from decimal import Decimal

from app.models.route import Route
from app.models.index import NationalAggregateIndex
from app.services.index_engine import IndexEngine
from app.core.enums import DataMode


def test_empty_route_weights_include_unavailable_contract(client):
    response = client.get("/api/v1/index/weights")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "UNAVAILABLE"
    assert data["official_weights_available"] is False
    assert data["weight_source"] is None
    assert data["total_weight"] == 0
    assert data["routes"] == []


def test_unverified_equal_route_weights_are_not_nationally_aggregated(
    db_session, client, monkeypatch
):
    monkeypatch.setattr(
        "app.services.route_weight_policy.OFFICIAL_DGCA_WEIGHT_SOURCE",
        "test-only source does not match stored rows",
    )
    monkeypatch.setattr(
        "app.services.route_weight_policy.OFFICIAL_DGCA_ROUTE_WEIGHTS",
        {"DEL-BOM": Decimal("0.4"), "BOM-BLR": Decimal("0.6")},
    )
    db_session.add_all(
        [
            Route(
                route_id="DEL-BOM",
                origin_iata="DEL",
                destination_iata="BOM",
                corridor_region="Metro",
                dgca_volume_weight=Decimal("0.5"),
                is_active=True,
            ),
            Route(
                route_id="BOM-BLR",
                origin_iata="BOM",
                destination_iata="BLR",
                corridor_region="Metro",
                dgca_volume_weight=Decimal("0.5"),
                is_active=True,
            ),
        ]
    )
    db_session.add(
        NationalAggregateIndex(
            calculation_date=date(2026, 1, 2),
            booking_horizon="T+1",
            methodology="JEVONS",
            data_mode=DataMode.SYNTHETIC,
            index_value=Decimal("100"),
            route_count=2,
            coverage_pct=Decimal("100"),
            dq_score=Decimal("90"),
            base_date=date(2026, 1, 1),
        )
    )
    db_session.commit()

    assert IndexEngine(db_session).calculate_national_aggregate_indices(
        calculation_date=date(2026, 1, 2),
        base_date=date(2026, 1, 1),
    ) == []

    response = client.get("/api/v1/index/weights")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "UNAVAILABLE"
    assert data["official_weights_available"] is False
    assert data["weight_source"] is None
    assert "not approved" in data["reason"]
    assert all(route["normalized_weight_pct"] is None for route in data["routes"])
    national = client.get(
        "/api/v1/index/national?methodology=JEVONS&data_mode=SYNTHETIC"
    )
    assert national.status_code == 200
    assert national.json() == []
