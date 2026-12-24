import pytest
from datetime import date, timedelta
from decimal import Decimal
import math

from app.models.observation import NormalizedIndexObservation, ParsedAirfareObservation, RawAirfareObservation
from app.models.route import Route
from app.models.index import ElementaryRouteIndex, NationalAggregateIndex
from app.services.index_engine import IndexEngine
from app.core.enums import DataMode

@pytest.fixture
def setup_routes(db_session, monkeypatch):
    monkeypatch.setattr(
        "app.services.route_weight_policy.OFFICIAL_DGCA_WEIGHT_SOURCE",
        "test-only fixture source",
    )
    monkeypatch.setattr(
        "app.services.route_weight_policy.OFFICIAL_DGCA_ROUTE_WEIGHTS",
        {"DEL-BOM": Decimal("0.4"), "BOM-BLR": Decimal("0.6")},
    )
    r1 = Route(
        route_id="DEL-BOM", origin_iata="DEL", destination_iata="BOM",
        corridor_region="METRO", dgca_volume_weight=Decimal("0.4"), is_active=True
    )
    r2 = Route(
        route_id="BOM-BLR", origin_iata="BOM", destination_iata="BLR",
        corridor_region="METRO", dgca_volume_weight=Decimal("0.6"), is_active=True
    )
    db_session.add_all([r1, r2])
    db_session.commit()
    return {"DEL-BOM": r1, "BOM-BLR": r2}

def _create_obs(db_session, route_id, flight_number, collection_date, index_fare, horizon="T+1", is_valid=True, data_mode=DataMode.LIVE):
    raw = RawAirfareObservation(
        collection_timestamp=collection_date,
        source_name="Fixture", source_url="", raw_displayed_price_text="0",
        collection_mode=data_mode
    )
    db_session.add(raw)
    db_session.commit()
    
    parsed = ParsedAirfareObservation(
        raw_id=raw.raw_id, origin=route_id.split("-")[0], destination=route_id.split("-")[1],
        airline_code=flight_number[:2], flight_number=flight_number, travel_date=collection_date,
        booking_window_days=int(horizon.replace("T+", "")), raw_total_fare=index_fare
    )
    db_session.add(parsed)
    db_session.commit()
    
    norm = NormalizedIndexObservation(
        observation_id=parsed.observation_id, route_id=route_id, booking_horizon=horizon,
        comparable_index_fare=index_fare, valid_for_index=is_valid
    )
    db_session.add(norm)
    db_session.commit()
    return norm

def test_identical_fares_yields_index_100(db_session, setup_routes):
    d_base = date(2026, 1, 1)
    d_calc = date(2026, 1, 2)
    
    _create_obs(db_session, "DEL-BOM", "6E-100", d_base, Decimal("5000"))
    _create_obs(db_session, "DEL-BOM", "6E-100", d_calc, Decimal("5000"))
    
    engine = IndexEngine(db_session)
    results = engine.calculate_elementary_route_indices(d_calc, d_base)
    
    assert len(results) == 1
    assert results[0].index_value == Decimal("100.0000")


def test_elementary_recalculation_updates_existing_row_without_deleting_it(
    db_session, setup_routes
):
    d_base = date(2026, 1, 1)
    d_calc = date(2026, 1, 2)
    _create_obs(db_session, "DEL-BOM", "6E-100", d_base, Decimal("5000"))
    _create_obs(db_session, "DEL-BOM", "6E-100", d_calc, Decimal("5500"))
    existing = ElementaryRouteIndex(
        calculation_date=d_calc,
        route_id="DEL-BOM",
        booking_horizon="T+1",
        methodology="JEVONS",
        data_mode=DataMode.LIVE,
        index_value=Decimal("999"),
        observation_count=7,
        coverage_pct=Decimal("7"),
        base_date=d_base,
    )
    db_session.add(existing)
    db_session.commit()
    original_id = existing.elementary_id

    results = IndexEngine(db_session).calculate_elementary_route_indices(d_calc, d_base)

    assert len(results) == 1
    assert results[0].elementary_id == original_id
    assert results[0].index_value == Decimal("110.0000")
    assert db_session.query(ElementaryRouteIndex).count() == 1


def test_national_recalculation_updates_existing_row_without_deleting_it(
    db_session, setup_routes
):
    d_base = date(2026, 1, 1)
    d_calc = date(2026, 1, 2)
    _create_obs(db_session, "DEL-BOM", "6E-100", d_base, Decimal("1000"))
    _create_obs(db_session, "DEL-BOM", "6E-100", d_calc, Decimal("1100"))
    _create_obs(db_session, "BOM-BLR", "AI-100", d_base, Decimal("1000"))
    _create_obs(db_session, "BOM-BLR", "AI-100", d_calc, Decimal("1200"))
    IndexEngine(db_session).calculate_elementary_route_indices(d_calc, d_base)
    existing = NationalAggregateIndex(
        calculation_date=d_calc,
        booking_horizon="T+1",
        methodology="JEVONS",
        data_mode=DataMode.LIVE,
        index_value=Decimal("999"),
        route_count=1,
        coverage_pct=Decimal("1"),
        dq_score=Decimal("0"),
        base_date=d_base,
    )
    db_session.add(existing)
    db_session.commit()
    original_id = existing.aggregate_id

    results = IndexEngine(db_session).calculate_national_aggregate_indices(
        d_calc, d_base, methodology="JEVONS"
    )

    assert len(results) == 1
    assert results[0].aggregate_id == original_id
    assert float(results[0].index_value) == pytest.approx(
        math.exp(0.4 * math.log(110) + 0.6 * math.log(120)), 0.001
    )
    assert db_session.query(NationalAggregateIndex).count() == 1

def test_all_fares_double_yields_index_200(db_session, setup_routes):
    d_base = date(2026, 1, 1)
    d_calc = date(2026, 1, 2)
    
    _create_obs(db_session, "DEL-BOM", "6E-100", d_base, Decimal("5000"))
    _create_obs(db_session, "DEL-BOM", "6E-100", d_calc, Decimal("10000"))
    
    engine = IndexEngine(db_session)
    results = engine.calculate_elementary_route_indices(d_calc, d_base)
    
    assert results[0].index_value == Decimal("200.0000")

def test_mixed_price_relatives_geometric_mean(db_session, setup_routes):
    d_base = date(2026, 1, 1)
    d_calc = date(2026, 1, 2)
    
    _create_obs(db_session, "DEL-BOM", "6E-100", d_base, Decimal("1000"))
    _create_obs(db_session, "DEL-BOM", "6E-100", d_calc, Decimal("1000")) # relative: 1.0
    
    _create_obs(db_session, "DEL-BOM", "6E-200", d_base, Decimal("1000"))
    _create_obs(db_session, "DEL-BOM", "6E-200", d_calc, Decimal("1100")) # relative: 1.1
    
    _create_obs(db_session, "DEL-BOM", "6E-300", d_base, Decimal("1000"))
    _create_obs(db_session, "DEL-BOM", "6E-300", d_calc, Decimal("1200")) # relative: 1.2
    
    engine = IndexEngine(db_session)
    results = engine.calculate_elementary_route_indices(d_calc, d_base)
    
    expected_jevons = math.exp((math.log(1.0) + math.log(1.1) + math.log(1.2)) / 3) * 100
    assert float(results[0].index_value) == pytest.approx(expected_jevons, 0.001)

def test_invalid_observation_excluded(db_session, setup_routes):
    d_base = date(2026, 1, 1)
    d_calc = date(2026, 1, 2)
    
    _create_obs(db_session, "DEL-BOM", "6E-100", d_base, Decimal("5000"))
    _create_obs(db_session, "DEL-BOM", "6E-100", d_calc, Decimal("10000"))
    # Invalid observation
    _create_obs(db_session, "DEL-BOM", "6E-200", d_calc, Decimal("20000"), is_valid=False)
    
    engine = IndexEngine(db_session)
    results = engine.calculate_elementary_route_indices(d_calc, d_base)
    
    assert results[0].index_value == Decimal("200.0000")
    assert results[0].observation_count == 1

def test_missing_reference_fare(db_session, setup_routes):
    d_base = date(2026, 1, 1)
    d_calc = date(2026, 1, 2)
    
    _create_obs(db_session, "DEL-BOM", "6E-100", d_calc, Decimal("5000"))
    # No base observation for 6E-100
    
    engine = IndexEngine(db_session)
    results = engine.calculate_elementary_route_indices(d_calc, d_base)
    
    # Empty result or observation skipped
    assert len(results) == 0

def test_product_match_fallback_when_flight_number_changes(db_session, setup_routes):
    d_base = date(2026, 1, 1)
    d_calc = date(2026, 1, 2)

    _create_obs(db_session, "DEL-BOM", "6E-100", d_base, Decimal("5000"))
    _create_obs(db_session, "DEL-BOM", "6E-200", d_calc, Decimal("5500"))

    results = IndexEngine(db_session).calculate_elementary_route_indices(d_calc, d_base)

    assert len(results) == 1
    assert results[0].index_value == Decimal("110.0000")
    assert results[0].observation_count == 1

def test_separate_booking_horizons(db_session, setup_routes):
    d_base = date(2026, 1, 1)
    d_calc = date(2026, 1, 2)
    
    _create_obs(db_session, "DEL-BOM", "6E-100", d_base, Decimal("5000"), horizon="T+1")
    _create_obs(db_session, "DEL-BOM", "6E-100", d_calc, Decimal("5500"), horizon="T+1")
    
    _create_obs(db_session, "DEL-BOM", "6E-100", d_base, Decimal("4000"), horizon="T+7")
    _create_obs(db_session, "DEL-BOM", "6E-100", d_calc, Decimal("4800"), horizon="T+7")
    
    engine = IndexEngine(db_session)
    results = engine.calculate_elementary_route_indices(d_calc, d_base)
    
    assert len(results) == 2
    r_t1 = next(r for r in results if r.booking_horizon == "T+1")
    r_t7 = next(r for r in results if r.booking_horizon == "T+7")
    
    assert r_t1.index_value == Decimal("110.0000")
    assert r_t7.index_value == Decimal("120.0000")

def test_horizon_specific_base_date_uses_only_matching_horizon(db_session, setup_routes):
    d_base_t1 = date(2026, 1, 1)
    d_base_t7 = date(2025, 12, 1)
    d_calc = date(2026, 1, 2)

    _create_obs(db_session, "DEL-BOM", "6E-100", d_base_t1, Decimal("5000"), horizon="T+1")
    _create_obs(db_session, "DEL-BOM", "6E-100", d_base_t7, Decimal("4000"), horizon="T+7")
    _create_obs(db_session, "DEL-BOM", "6E-100", d_calc, Decimal("5500"), horizon="T+1")
    _create_obs(db_session, "DEL-BOM", "6E-100", d_calc, Decimal("4800"), horizon="T+7")

    engine = IndexEngine(db_session)
    t1_results = engine.calculate_elementary_route_indices(
        d_calc, d_base_t1, booking_horizon="T+1"
    )
    t7_results = engine.calculate_elementary_route_indices(
        d_calc, d_base_t7, booking_horizon="T+7"
    )
    t1_national = engine.calculate_national_aggregate_indices(
        d_calc, d_base_t1, methodology="JEVONS", booking_horizon="T+1"
    )
    t7_national = engine.calculate_national_aggregate_indices(
        d_calc, d_base_t7, methodology="JEVONS", booking_horizon="T+7"
    )

    assert [(row.booking_horizon, row.index_value) for row in t1_results] == [
        ("T+1", Decimal("110.0000"))
    ]
    assert [(row.booking_horizon, row.index_value) for row in t7_results] == [
        ("T+7", Decimal("120.0000"))
    ]
    assert [(row.booking_horizon, row.base_date) for row in t1_national] == [
        ("T+1", d_base_t1)
    ]
    assert [(row.booking_horizon, row.base_date) for row in t7_national] == [
        ("T+7", d_base_t7)
    ]

def test_national_aggregation_young_and_jevons(db_session, setup_routes):
    d_base = date(2026, 1, 1)
    d_calc = date(2026, 1, 2)
    
    # Route A = 110
    _create_obs(db_session, "DEL-BOM", "6E-100", d_base, Decimal("1000"))
    _create_obs(db_session, "DEL-BOM", "6E-100", d_calc, Decimal("1100"))
    
    # Route B = 120
    _create_obs(db_session, "BOM-BLR", "AI-100", d_base, Decimal("1000"))
    _create_obs(db_session, "BOM-BLR", "AI-100", d_calc, Decimal("1200"))
    
    engine = IndexEngine(db_session)
    engine.calculate_elementary_route_indices(d_calc, d_base)
    
    young_results = engine.calculate_national_aggregate_indices(d_calc, d_base, methodology="YOUNG_MODIFIED_LASPEYRES")
    jevons_results = engine.calculate_national_aggregate_indices(d_calc, d_base, methodology="JEVONS")
    
    # Young: 0.4 * 110 + 0.6 * 120 = 44 + 72 = 116
    assert young_results[0].index_value == Decimal("116.0000")
    
    # Jevons: exp(0.4*log(110) + 0.6*log(120))
    expected_jevons = math.exp(0.4 * math.log(110) + 0.6 * math.log(120))
    assert float(jevons_results[0].index_value) == pytest.approx(expected_jevons, 0.001)

def test_national_aggregation_renormalizes_observed_route_weights(db_session, setup_routes):
    d_base = date(2026, 1, 1)
    d_calc = date(2026, 1, 2)

    _create_obs(db_session, "DEL-BOM", "6E-100", d_base, Decimal("1000"))
    _create_obs(db_session, "DEL-BOM", "6E-100", d_calc, Decimal("1100"))

    engine = IndexEngine(db_session)
    elementary = engine.calculate_elementary_route_indices(d_calc, d_base)
    young = engine.calculate_national_aggregate_indices(
        d_calc, d_base, methodology="YOUNG_MODIFIED_LASPEYRES"
    )
    jevons = engine.calculate_national_aggregate_indices(
        d_calc, d_base, methodology="JEVONS"
    )

    assert len(elementary) == 1
    assert young[0].index_value == elementary[0].index_value
    assert jevons[0].index_value == elementary[0].index_value
    assert young[0].coverage_pct == Decimal("40.00")
    assert jevons[0].coverage_pct == Decimal("40.00")

def test_data_mode_isolation(db_session, setup_routes):
    d_base = date(2026, 1, 1)
    d_calc = date(2026, 1, 2)
    
    # Live data
    _create_obs(db_session, "DEL-BOM", "6E-100", d_base, Decimal("1000"), data_mode=DataMode.LIVE)
    _create_obs(db_session, "DEL-BOM", "6E-100", d_calc, Decimal("1100"), data_mode=DataMode.LIVE)
    
    # Synthetic data
    _create_obs(db_session, "DEL-BOM", "6E-200", d_base, Decimal("1000"), data_mode=DataMode.SYNTHETIC)
    _create_obs(db_session, "DEL-BOM", "6E-200", d_calc, Decimal("2000"), data_mode=DataMode.SYNTHETIC)
    
    engine = IndexEngine(db_session)
    live_results = engine.calculate_elementary_route_indices(d_calc, d_base, data_mode=DataMode.LIVE)
    syn_results = engine.calculate_elementary_route_indices(d_calc, d_base, data_mode=DataMode.SYNTHETIC)
    
    assert live_results[0].index_value == Decimal("110.0000")
    assert syn_results[0].index_value == Decimal("200.0000")

def test_zero_negative_fare_protection(db_session, setup_routes):
    d_base = date(2026, 1, 1)
    d_calc = date(2026, 1, 2)
    
    _create_obs(db_session, "DEL-BOM", "6E-100", d_base, Decimal("1000"))
    _create_obs(db_session, "DEL-BOM", "6E-100", d_calc, Decimal("0")) # Zero fare, should be skipped
    
    _create_obs(db_session, "DEL-BOM", "6E-200", d_base, Decimal("1000"))
    _create_obs(db_session, "DEL-BOM", "6E-200", d_calc, Decimal("-500")) # Negative fare, should be skipped
    
    _create_obs(db_session, "DEL-BOM", "6E-300", d_base, Decimal("1000"))
    _create_obs(db_session, "DEL-BOM", "6E-300", d_calc, Decimal("1500")) # Valid
    
    engine = IndexEngine(db_session)
    results = engine.calculate_elementary_route_indices(d_calc, d_base)
    
    assert len(results) == 1
    assert results[0].index_value == Decimal("150.0000")
    assert results[0].observation_count == 1

