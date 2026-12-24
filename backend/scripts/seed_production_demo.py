"""Safely prepare deterministic demo data through the public API.

Dry-run is the default. Writes require an explicit HTTPS API base URL,
``--execute``, and a separate hostname confirmation.
"""
import argparse
import math
import os
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.demo_reference import (
    load_demo_reference_baseline,
    REFERENCE_ROUTE_ID,
    REFERENCE_SAMPLE_COUNT,
    REFERENCE_SOURCE,
)


EXPECTED_HORIZONS = {"T+1", "T+7", "T+15", "T+30", "T+45"}
EXPECTED_API_BASE_URL = "https://sih-backend-kvyb.onrender.com/api/v1"
EXPECTED_API_HOST = "sih-backend-kvyb.onrender.com"
API_TIMEOUT = 30.0
WRITE_TIMEOUT = 300.0


class SeedSafetyError(RuntimeError):
    """Raised when a precondition or API response is unsafe for seeding."""


@dataclass(frozen=True)
class SeedSnapshot:
    data_mode: str | None
    counts: dict[str, int]
    horizons: dict[str, dict[str, Any]]
    quality_log_count: int
    backtest_results: list[dict[str, Any]]
    official_weights_available: bool
    active_weight_route_count: int
    legacy_empty_weight_contract: bool

    @property
    def historical_indexes_complete(self) -> bool:
        if self.data_mode != "HISTORICAL":
            return False
        return all(
            horizon in self.horizons
            and self.horizons[horizon].get("index_observation_count", 0) >= 18
            for horizon in EXPECTED_HORIZONS
        )

    @property
    def synthetic_validation_complete(self) -> bool:
        return any(
            run.get("reference_source") == REFERENCE_SOURCE
            and run.get("status") == "VALIDATED"
            and run.get("data_mode") == "SYNTHETIC"
            and run.get("route_id") == REFERENCE_ROUTE_ID
            and run.get("booking_horizon") == "T+1"
            and run.get("methodology") == "JEVONS"
            and run.get("sample_count") == REFERENCE_SAMPLE_COUNT
            and run.get("match_count") == REFERENCE_SAMPLE_COUNT
            for run in self.backtest_results
        )

    @property
    def complete(self) -> bool:
        return (
            self.historical_indexes_complete
            and self.quality_log_count > 0
            and self.synthetic_validation_complete
        )

    @property
    def has_records(self) -> bool:
        return any(value > 0 for value in self.counts.values()) or (
            self.active_weight_route_count > 0
        ) or self.quality_log_count > 0 or bool(self.backtest_results) or any(
            item.get("index_observation_count", 0) > 0
            for item in self.horizons.values()
        )

    def report_counts(self) -> dict[str, int]:
        return {
            "raw": self.counts["raw"],
            "parsed": self.counts["parsed"],
            "normalized": self.counts["normalized"],
            "dq_ready": self.counts["dq"],
            "index_ready": self.counts["index_ready"],
            "elementary_indices": sum(
                item.get("index_observation_count", 0)
                for item in self.horizons.values()
            ),
            "national_horizons": sum(
                item.get("availability_state") == "AVAILABLE"
                for item in self.horizons.values()
            ),
            "dq_logs": self.quality_log_count,
            "synthetic_backtests": len(self.backtest_results),
            "active_weight_routes": self.active_weight_route_count,
        }


def validate_api_base_url(value: str | None) -> tuple[str, str]:
    if not value:
        raise SeedSafetyError(
            f"Pass --api-base-url exactly as {EXPECTED_API_BASE_URL}."
        )
    if value != EXPECTED_API_BASE_URL:
        raise SeedSafetyError(
            f"Production seeding is restricted to {EXPECTED_API_BASE_URL}."
        )
    return EXPECTED_API_BASE_URL, EXPECTED_API_HOST


class ProductionDemoSeeder:
    def __init__(
        self,
        client: httpx.Client,
        api_base_url: str,
        reference_values: dict[date, float] | None = None,
    ):
        validated_url, _ = validate_api_base_url(api_base_url)
        self.client = client
        self.api_base_url = validated_url
        self.reference_values = reference_values or {}

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        try:
            response = self.client.request(
                method,
                f"{self.api_base_url}{path}",
                params=params,
                json=payload,
                timeout=WRITE_TIMEOUT if method == "POST" else API_TIMEOUT,
            )
        except httpx.RequestError as exc:
            raise SeedSafetyError(
                f"{method} {path} failed ({type(exc).__name__}); no subsequent writes were attempted."
            ) from None
        if not 200 <= response.status_code < 300:
            raise SeedSafetyError(
                f"{method} {path} returned HTTP {response.status_code}; no subsequent writes were attempted."
            )
        try:
            return response.json()
        except ValueError:
            raise SeedSafetyError(
                f"{method} {path} returned invalid JSON; no subsequent writes were attempted."
            ) from None

    def snapshot(self) -> SeedSnapshot:
        health = self._request_json("GET", "/health")
        if not isinstance(health, dict) or health.get("status") != "ok":
            raise SeedSafetyError("API health check did not report status=ok.")

        system = self._request_json("GET", "/health/system")
        if (
            not isinstance(system, dict)
            or system.get("status") != "ok"
            or system.get("database_connected") is not True
            or system.get("redis_connected") is not True
        ):
            raise SeedSafetyError(
                "API system health is not fully healthy; database and Redis must both be connected."
            )

        pipeline = self._request_json("GET", "/pipeline/status")
        if not isinstance(pipeline, dict) or not isinstance(pipeline.get("counts"), dict):
            raise SeedSafetyError("Pipeline status response has an invalid shape.")
        expected_counts = ("raw", "parsed", "normalized", "dq", "index_ready", "routes")
        counts = pipeline["counts"]
        if any(type(counts.get(name)) is not int or counts[name] < 0 for name in expected_counts):
            raise SeedSafetyError("Pipeline status counts are missing or invalid.")
        data_mode = pipeline.get("data_mode")
        if data_mode not in {None, "LIVE", "HISTORICAL", "SYNTHETIC"}:
            raise SeedSafetyError("Pipeline status data mode is invalid.")

        horizons_response = self._request_json("GET", "/index/horizons")
        if not isinstance(horizons_response, dict) or not isinstance(
            horizons_response.get("horizons"), list
        ):
            raise SeedSafetyError("Index horizon status response has an invalid shape.")
        if horizons_response.get("data_mode") != data_mode:
            raise SeedSafetyError("Pipeline and index status data modes do not match.")
        horizons = {
            item["horizon"]: item
            for item in horizons_response["horizons"]
            if isinstance(item, dict) and isinstance(item.get("horizon"), str)
        }
        if EXPECTED_HORIZONS - horizons.keys() or any(
            type(horizons[horizon].get("index_observation_count")) is not int
            or horizons[horizon]["index_observation_count"] < 0
            or not isinstance(horizons[horizon].get("availability_state"), str)
            for horizon in EXPECTED_HORIZONS.intersection(horizons)
        ):
            raise SeedSafetyError("Index horizon status is incomplete or invalid.")

        weights = self._request_json("GET", "/index/weights")
        if not isinstance(weights, dict):
            raise SeedSafetyError("Route-weight status response has an invalid shape.")
        weight_routes = weights.get("routes")
        total_weight = weights.get("total_weight")
        if not isinstance(weight_routes, list) or type(total_weight) not in (int, float):
            raise SeedSafetyError("Route-weight status response has an invalid shape.")
        legacy_empty_weight_contract = (
            "status" not in weights
            and "official_weights_available" not in weights
            and weight_routes == []
            and total_weight == 0
        )
        if legacy_empty_weight_contract:
            official_weights_available = False
        else:
            if (
                weights.get("status") not in {"AVAILABLE", "UNAVAILABLE"}
                or not isinstance(weights.get("official_weights_available"), bool)
                or (weights["status"] == "AVAILABLE")
                != weights["official_weights_available"]
                or (
                    weights["official_weights_available"]
                    and (
                        not isinstance(weights.get("weight_source"), str)
                        or not weights["weight_source"].strip()
                    )
                )
                or not math.isfinite(float(total_weight))
                or total_weight < 0
                or any(not isinstance(route, dict) for route in weight_routes)
            ):
                raise SeedSafetyError("Route-weight status response has an invalid shape.")
            official_weights_available = weights["official_weights_available"]

        quality = self._request_json("GET", "/quality/history")
        if (
            not isinstance(quality, dict)
            or type(quality.get("total")) is not int
            or quality["total"] < 0
        ):
            raise SeedSafetyError("Data-quality history response has an invalid shape.")

        backtests = self._request_json(
            "GET", "/backtest/results", params={"data_mode": "SYNTHETIC"}
        )
        if not isinstance(backtests, list) or any(not isinstance(run, dict) for run in backtests):
            raise SeedSafetyError("Synthetic backtest response has an invalid shape.")

        return SeedSnapshot(
            data_mode=data_mode,
            counts={name: counts[name] for name in expected_counts},
            horizons=horizons,
            quality_log_count=quality["total"],
            backtest_results=backtests,
            official_weights_available=official_weights_available,
            active_weight_route_count=len(weight_routes),
            legacy_empty_weight_contract=legacy_empty_weight_contract,
        )

    def _post_step(
        self,
        label: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        result = self._request_json("POST", path, params=params, payload=payload)
        if isinstance(result, dict):
            created: dict[str, int] = {}
            skipped: dict[str, int] = {}
            ingestion = result.get("ingestion", result)
            if isinstance(ingestion, dict):
                for source, target in (
                    ("raw_ingested", "raw"),
                    ("parsed_ingested", "parsed"),
                ):
                    if type(ingestion.get(source)) is int:
                        created[target] = ingestion[source]
                for source, target in (
                    ("duplicates_skipped", "duplicates"),
                    ("invalid_rejected", "rejected"),
                ):
                    if type(ingestion.get(source)) is int:
                        skipped[target] = ingestion[source]
            normalization = result.get("normalization", result)
            if isinstance(normalization, dict) and type(
                normalization.get("total_normalized_created")
            ) is int:
                created["normalized"] = normalization["total_normalized_created"]
            index = result.get("index", result)
            if isinstance(index, dict):
                for source, target in (
                    ("elementary_indices_generated", "elementary_indices"),
                    ("national_indices_generated", "national_indices"),
                ):
                    if type(index.get(source)) is int:
                        created[target] = index[source]
            details = []
            if created:
                details.append(f"created={created}")
            if skipped:
                details.append(f"skipped={skipped}")
            suffix = " " + " ".join(details) if details else ""
            print(f"[{label}] status={result.get('status') or 'ok'}{suffix}")
        else:
            print(f"[{label}] completed")
        return result

    def _print_validation_status(self, snapshot: SeedSnapshot) -> None:
        if not snapshot.official_weights_available:
            print(
                "National weighted aggregation remains unavailable without verified official "
                "route weights; the DEMO SYNTHETIC / ROUTE-LEVEL benchmark uses no national weights."
            )

    @staticmethod
    def _simulate_empty_historical_pipeline() -> dict[str, int]:
        from sqlalchemy import create_engine, func
        from sqlalchemy.orm import sessionmaker

        from app.database.session import Base
        from app.api.v1.pipeline import execute_pipeline
        from app.models.index import ElementaryRouteIndex, NationalAggregateIndex
        from app.models.log import DataQualityLog, ProvenanceAuditTrail
        from app.models.observation import (
            NormalizedIndexObservation,
            ParsedAirfareObservation,
            RawAirfareObservation,
        )
        from app.models.route import Route
        from app.models.source_health import SourceHealth

        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine)
        db = session_factory()
        try:
            result = execute_pipeline(db)
            if (
                result.status != "SUCCESS"
                or result.ingestion.get("invalid_rejected") != 0
                or result.ingestion.get("raw_ingested")
                != result.ingestion.get("parsed_ingested")
            ):
                raise SeedSafetyError(
                    "The isolated fixture replay did not complete cleanly; exact dry-run counts are unavailable."
                )

            def count(model: Any, column: Any) -> int:
                return int(db.query(func.count(column)).select_from(model).scalar() or 0)

            return {
                "raw": count(RawAirfareObservation, RawAirfareObservation.raw_id),
                "parsed": count(
                    ParsedAirfareObservation,
                    ParsedAirfareObservation.observation_id,
                ),
                "provenance": count(ProvenanceAuditTrail, ProvenanceAuditTrail.audit_id),
                "normalized": count(
                    NormalizedIndexObservation,
                    NormalizedIndexObservation.index_obs_id,
                ),
                "dq_logs": count(DataQualityLog, DataQualityLog.log_id),
                "routes": count(Route, Route.route_id),
                "source_health": count(SourceHealth, SourceHealth.source_name),
                "elementary_indices": count(
                    ElementaryRouteIndex,
                    ElementaryRouteIndex.elementary_id,
                ),
                "national_indices": count(
                    NationalAggregateIndex,
                    NationalAggregateIndex.aggregate_id,
                ),
                "duplicates_skipped": int(
                    result.ingestion.get("duplicates_skipped", 0)
                ),
                "invalid_rejected": int(
                    result.ingestion.get("invalid_rejected", 0)
                ),
            }
        finally:
            db.close()
            engine.dispose()

    def _print_dry_run_counts(self, snapshot: SeedSnapshot) -> None:
        if snapshot.complete:
            print("Exact planned create/skip counts (already complete):")
            for name, count in snapshot.report_counts().items():
                print(f"  {name}: create=0 skip={count}")
            return

        if snapshot.has_records:
            raise SeedSafetyError(
                "Exact record-level create/skip counts cannot be derived from an aggregate-only "
                "snapshot of a partially populated database; no writes were attempted."
            )

        forecast = self._simulate_empty_historical_pipeline()
        from app.scrapers.fixture_adapter import ValidationFixtureAdapter

        validation_rows = len(ValidationFixtureAdapter().collect())
        reference_rows = len(load_demo_reference_baseline())
        counts = [
            ("historical raw observations", forecast["raw"], 0),
            ("historical parsed observations", forecast["parsed"], 0),
            ("historical provenance records", forecast["provenance"], 0),
            ("historical normalized observations", forecast["normalized"], 0),
            ("historical data-quality logs", forecast["dq_logs"], 0),
            ("route rows (zero unverified weights)", forecast["routes"], 0),
            ("source-health rows", forecast["source_health"], 0),
            ("historical elementary index rows", forecast["elementary_indices"], 0),
            ("national weighted index rows", forecast["national_indices"], 0),
            ("synthetic validation raw observations", validation_rows, 0),
            ("synthetic validation parsed observations", validation_rows, 0),
            ("synthetic validation provenance records", validation_rows, 0),
            ("synthetic validation normalized observations", validation_rows, 0),
            ("synthetic T+1 elementary route-index rows", reference_rows, 0),
            ("synthetic route-level benchmark runs", 1, 0),
        ]
        print("Exact planned create/skip counts (empty production app database):")
        for label, created, skipped in counts:
            print(f"  {label}: create={created} skip={skipped}")
        print(
            "Fixture replay checks: "
            f"duplicate skips={forecast['duplicates_skipped']}, "
            f"invalid rows={forecast['invalid_rejected']}."
        )
        print(
            f"Reference baseline: {reference_rows} date/value pairs used by the backtest; "
            "reference values are not persisted as observation records."
        )
        print(
            "Expected after counts (isolated replay): "
            f"{forecast}"
        )
        if not snapshot.official_weights_available:
            print("National weighted index rows remain unavailable; no fallback weights are used.")

    def _run_synthetic_validation(self) -> None:
        self._post_step("Synthetic validation fixture ingestion", "/ingestion/fixtures/synthetic-validation")
        self._post_step("Normalization", "/normalization/run")

        base_date = date(2026, 1, 14)
        for calculation_date in sorted(self.reference_values):
            self._post_step(
                f"Validation index {calculation_date.isoformat()}",
                "/index/calculate",
                params={
                    "calculation_date": calculation_date.isoformat(),
                    "base_date": base_date.isoformat(),
                    "data_mode": "SYNTHETIC",
                },
            )

        self._post_step(
            "Synthetic benchmark validation",
            "/backtest/run",
            payload={
                "start_date": min(self.reference_values).isoformat(),
                "end_date": max(self.reference_values).isoformat(),
                "reference_data": {
                    day.isoformat(): value for day, value in self.reference_values.items()
                },
                "reference_source": REFERENCE_SOURCE,
                "methodology": "JEVONS",
                "booking_horizon": "T+1",
                "route_id": REFERENCE_ROUTE_ID,
                "data_mode": "SYNTHETIC",
            },
        )

    def run(self, *, execute: bool) -> None:
        before = self.snapshot()
        print(f"Database state: {'EXISTING RECORDS' if before.has_records else 'EMPTY'}")
        print(f"Before counts: {before.report_counts()}")
        if before.legacy_empty_weight_contract:
            print(
                "Weight API note: legacy empty response treated as UNAVAILABLE "
                "(zero routes, zero total weight); no weights or national values are inferred."
            )
        self._print_validation_status(before)

        if not execute:
            self._print_dry_run_counts(before)
            print("DRY RUN: no write requests were sent.")
            if before.complete:
                print("Planned: no writes required; all existing complete records are skipped.")
            else:
                print(
                    "Planned: historical RAW -> PARSED -> PROVENANCE -> NORMALIZED -> DQ -> "
                    "INDEX pipeline plus DEMO SYNTHETIC / ROUTE-LEVEL validation; "
                    "national weighted aggregation remains unavailable without official weights."
                )
            return

        if before.complete:
            print("Seed status: already complete; all writes skipped.")
            print("Skipped: historical pipeline, route-level synthetic benchmark, DQ recalculation.")
            print(f"After counts: {before.report_counts()}")
            return

        if not before.synthetic_validation_complete and not self.reference_values:
            raise SeedSafetyError(
                "The route-level demo benchmark is incomplete but no deterministic reference baseline was loaded."
            )

        planned = []
        if not before.historical_indexes_complete:
            planned.append("historical RAW -> PARSED -> NORMALIZED -> INDEX pipeline")
        if not before.synthetic_validation_complete:
            planned.append(
                "DEMO SYNTHETIC / ROUTE-LEVEL validation and provenance pipeline"
            )
        if before.quality_log_count == 0:
            planned.append("create a DQ log only if the pipelines did not create one")

        if not before.historical_indexes_complete:
            self._post_step("Historical pipeline", "/pipeline/run")

        current = self.snapshot()
        if not current.synthetic_validation_complete:
            self._run_synthetic_validation()

        current = self.snapshot()
        if current.quality_log_count == 0 and current.counts["normalized"] > 0:
            self._post_step(
                "Historical DQ recalculation",
                "/quality/recalculate",
                params={"data_mode": "HISTORICAL"},
            )

        after = self.snapshot()
        print(f"After counts: {after.report_counts()}")
        before_counts = before.report_counts()
        after_counts = after.report_counts()
        created = {
            name: after_counts[name] - before_counts[name]
            for name in before_counts
            if after_counts[name] > before_counts[name]
        }
        print(f"Created count deltas: {created or 'none'}")
        print("Skipped: any already-complete pipeline stage and any existing benchmark.")

        if not after.complete:
            raise SeedSafetyError(
                "Post-seed verification is incomplete. No reset or downgrade was attempted; "
                "inspect the reported status before retrying."
            )
        print("Seed status: verified complete.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--api-base-url",
        default=os.environ.get("API_BASE_URL"),
        help=f"Must be exactly {EXPECTED_API_BASE_URL}.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--execute", action="store_true", help="Allow guarded API write requests.")
    mode.add_argument("--dry-run", action="store_true", help="Check status and print the plan only.")
    parser.add_argument(
        "--confirm-target",
        help="For --execute, must exactly match the target hostname (case-insensitive).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        api_base_url, hostname = validate_api_base_url(args.api_base_url)
        if args.execute and (args.confirm_target or "").lower() != hostname:
            raise SeedSafetyError(
                "--execute requires --confirm-target to exactly match the API hostname."
            )
        if args.execute:
            reference_values = load_demo_reference_baseline()
        else:
            reference_values = {}

        print(f"Target host: {hostname}")
        with httpx.Client(follow_redirects=False) as client:
            ProductionDemoSeeder(
                client,
                api_base_url,
                reference_values=reference_values,
            ).run(execute=args.execute)
        return 0
    except SeedSafetyError as exc:
        print(f"Seed stopped safely: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(
            f"Seed stopped safely: deterministic baseline unavailable ({type(exc).__name__}).",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
