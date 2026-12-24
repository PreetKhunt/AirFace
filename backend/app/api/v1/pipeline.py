from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import func
from datetime import date
from app.database.session import get_db
from app.models.observation import RawAirfareObservation
from app.models.observation import ParsedAirfareObservation, NormalizedIndexObservation
from app.models.route import Route
from app.scrapers.fixture_adapter import FixtureAdapter
from app.services.ingestion import run_ingestion
from app.services.phase_c_pipeline import run_phase_c_normalization
from app.services.index_engine import IndexEngine, get_active_data_mode
from app.core.enums import DataMode
from app.services.route_weight_policy import route_weight_status
from pydantic import BaseModel
from typing import Dict, Any

router = APIRouter(tags=["Pipeline"])


def _historical_collection_dates(db: Session) -> list[date]:
    timestamps = (
        db.query(RawAirfareObservation.collection_timestamp)
        .filter(RawAirfareObservation.collection_mode == DataMode.HISTORICAL)
        .distinct()
        .all()
    )
    return sorted({timestamp.date() for (timestamp,) in timestamps if timestamp is not None})


def _historical_dates_by_horizon(db: Session) -> dict[str, list[date]]:
    rows = (
        db.query(
            NormalizedIndexObservation.booking_horizon,
            RawAirfareObservation.collection_timestamp,
        )
        .join(
            ParsedAirfareObservation,
            ParsedAirfareObservation.observation_id == NormalizedIndexObservation.observation_id,
        )
        .join(
            RawAirfareObservation,
            RawAirfareObservation.raw_id == ParsedAirfareObservation.raw_id,
        )
        .filter(
            RawAirfareObservation.collection_mode == DataMode.HISTORICAL,
            NormalizedIndexObservation.valid_for_index.is_(True),
        )
        .distinct()
        .all()
    )
    dates_by_horizon: dict[str, set[date]] = {}
    for horizon, timestamp in rows:
        if timestamp is not None:
            dates_by_horizon.setdefault(horizon, set()).add(timestamp.date())
    return {horizon: sorted(dates) for horizon, dates in dates_by_horizon.items()}


@router.get("/pipeline/status")
def get_pipeline_status(db: Session = Depends(get_db)):
    mode = get_active_data_mode(db)
    if not mode:
        return {
            "data_mode": None,
            "counts": {"raw": 0, "parsed": 0, "normalized": 0, "dq": 0, "index_ready": 0, "airlines": 0, "routes": 0},
        }

    parsed = db.query(func.count(ParsedAirfareObservation.observation_id)).join(
        RawAirfareObservation, RawAirfareObservation.raw_id == ParsedAirfareObservation.raw_id
    ).filter(RawAirfareObservation.collection_mode == mode)
    normalized = db.query(NormalizedIndexObservation).join(
        ParsedAirfareObservation, ParsedAirfareObservation.observation_id == NormalizedIndexObservation.observation_id
    ).join(
        RawAirfareObservation, RawAirfareObservation.raw_id == ParsedAirfareObservation.raw_id
    ).filter(RawAirfareObservation.collection_mode == mode)

    return {
        "data_mode": mode.value,
        "counts": {
            "raw": db.query(func.count(RawAirfareObservation.raw_id)).filter(RawAirfareObservation.collection_mode == mode).scalar() or 0,
            "parsed": parsed.scalar() or 0,
            "normalized": normalized.count(),
            "dq": normalized.filter(NormalizedIndexObservation.dq_score.is_not(None)).count(),
            "index_ready": normalized.filter(NormalizedIndexObservation.valid_for_index == True).count(),
            "airlines": parsed.with_entities(func.count(func.distinct(ParsedAirfareObservation.airline_code))).scalar() or 0,
            "routes": normalized.with_entities(func.count(func.distinct(NormalizedIndexObservation.route_id))).scalar() or 0,
        },
    }

class PipelineRunResponse(BaseModel):
    status: str
    ingestion: Dict[str, Any]
    normalization: Dict[str, Any]
    index: Dict[str, Any]

@router.post(
    "/pipeline/run",
    response_model=PipelineRunResponse,
    status_code=status.HTTP_200_OK,
    summary="Trigger Full Sequential Pipeline",
    description="Runs Ingestion -> Normalization -> Indexing sequentially."
)
def execute_pipeline(db: Session = Depends(get_db)):
    try:
        results = {"ingestion": {}, "normalization": {}, "index": {}}

        # Phase B: Ingestion
        # We will use FixtureAdapter with historical data for the demo
        adapter = FixtureAdapter(data_mode=DataMode.HISTORICAL)
        ingest_result = run_ingestion(adapter, db)
        results["ingestion"] = ingest_result.model_dump()

        # Phase C: Normalization
        norm_result = run_phase_c_normalization(db)
        results["normalization"] = norm_result.model_dump()

        # Phase D: Indexing
        # We need to run indexing for all target dates that have valid observations
        # Let's find distinct collection dates
        dates_by_horizon = _historical_dates_by_horizon(db)

        if not dates_by_horizon:
            return PipelineRunResponse(
                status="SUCCESS",
                ingestion=results["ingestion"],
                normalization=results["normalization"],
                index={"status": "NO_DATES_TO_INDEX"}
            )
        
        base_dates = {horizon: dates[0] for horizon, dates in dates_by_horizon.items() if dates}
        horizons_by_date: dict[date, set[str]] = {}
        for horizon, dates in dates_by_horizon.items():
            for calculation_date in dates:
                horizons_by_date.setdefault(calculation_date, set()).add(horizon)
        target_dates = sorted(horizons_by_date)

        engine = IndexEngine(db)
        elementary_count = 0
        national_count = 0

        for calc_date in target_dates:
            for horizon in sorted(horizons_by_date[calc_date]):
                elem_indices = engine.calculate_elementary_route_indices(
                    calculation_date=calc_date,
                    base_date=base_dates[horizon],
                    methodology="JEVONS",
                    data_mode=DataMode.HISTORICAL,
                    booking_horizon=horizon,
                )
                elementary_count += len(elem_indices)
                # Aggregate only the horizon just calculated and preserve its base date.
                national_jevons = engine.calculate_national_aggregate_indices(
                    calculation_date=calc_date,
                    base_date=base_dates[horizon],
                    methodology="JEVONS",
                    data_mode=DataMode.HISTORICAL,
                    booking_horizon=horizon,
                )
                national_young = engine.calculate_national_aggregate_indices(
                    calculation_date=calc_date,
                    base_date=base_dates[horizon],
                    methodology="YOUNG_MODIFIED_LASPEYRES",
                    data_mode=DataMode.HISTORICAL,
                    booking_horizon=horizon,
                )
                national_count += len(national_jevons) + len(national_young)

        weight_status = route_weight_status(
            db.query(Route).filter(Route.is_active == True).all()
        )
        results["index"] = {
            "status": "SUCCESS",
            "base_dates": {horizon: str(base_date) for horizon, base_date in base_dates.items()},
            "dates_processed": len(target_dates),
            "horizons_processed": len(base_dates),
            "elementary_indices_generated": elementary_count,
            "national_indices_generated": national_count,
            "national_aggregation_status": weight_status["status"],
            "national_aggregation_reason": weight_status["reason"],
        }

        return PipelineRunResponse(
            status="SUCCESS",
            ingestion=results["ingestion"],
            normalization=results["normalization"],
            index=results["index"]
        )

    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Pipeline execution failed: {str(e)}"
        )
