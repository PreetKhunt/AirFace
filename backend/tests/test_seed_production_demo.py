from datetime import date

import httpx
import pytest

from scripts.seed_production_demo import (
    ProductionDemoSeeder,
    SeedSafetyError,
    main,
    validate_api_base_url,
)
from app.services.demo_reference import (
    load_demo_reference_baseline,
    REFERENCE_ROUTE_ID,
    REFERENCE_SOURCE,
)


BASE_URL = "https://sih-backend-kvyb.onrender.com/api/v1"
HORIZONS = ("T+1", "T+7", "T+15", "T+30", "T+45")


class SeedAPIFake:
    def __init__(self):
        self.pipeline_ready = False
        self.pipeline_posts = 0
        self.dq_posts = 0
        self.fail_pipeline_status = False
        self.legacy_empty_weights = False
        self.backtest_result = None
        self.backtest_payload = None
        self.validation_ingestion_posts = 0
        self.normalization_posts = 0
        self.index_posts = 0
        self.backtest_posts = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v1")
        if request.method == "GET" and path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        if request.method == "GET" and path == "/health/system":
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "database_connected": True,
                    "redis_connected": True,
                },
            )
        if request.method == "GET" and path == "/pipeline/status":
            if self.fail_pipeline_status:
                return httpx.Response(503, json={"detail": "unavailable"})
            return httpx.Response(
                200,
                json={
                    "data_mode": "HISTORICAL" if self.pipeline_ready else None,
                    "counts": {
                        "raw": 20 if self.pipeline_ready else 0,
                        "parsed": 20 if self.pipeline_ready else 0,
                        "normalized": 20 if self.pipeline_ready else 0,
                        "dq": 20 if self.pipeline_ready else 0,
                        "index_ready": 20 if self.pipeline_ready else 0,
                        "airlines": 2 if self.pipeline_ready else 0,
                        "routes": 2 if self.pipeline_ready else 0,
                    },
                },
            )
        if request.method == "GET" and path == "/index/horizons":
            return httpx.Response(
                200,
                json={
                    "data_mode": "HISTORICAL" if self.pipeline_ready else None,
                    "horizons": [
                        {
                            "horizon": horizon,
                            "index_observation_count": 18 if self.pipeline_ready else 0,
                            "availability_state": "DATA_NOT_AVAILABLE",
                        }
                        for horizon in HORIZONS
                    ],
                },
            )
        if request.method == "GET" and path == "/index/weights":
            if self.legacy_empty_weights:
                return httpx.Response(
                    200,
                    json={"total_weight": 0, "routes": []},
                )
            return httpx.Response(
                200,
                json={
                    "status": "UNAVAILABLE",
                    "official_weights_available": False,
                    "weight_source": None,
                    "reason": "unverified",
                    "total_weight": 0,
                    "routes": [],
                },
            )
        if request.method == "GET" and path == "/quality/history":
            return httpx.Response(
                200,
                json={"total": int(self.pipeline_ready), "results": []},
            )
        if request.method == "GET" and path == "/backtest/results":
            return httpx.Response(
                200,
                json=[self.backtest_result] if self.backtest_result else [],
            )
        if request.method == "POST" and path == "/pipeline/run":
            self.pipeline_posts += 1
            self.pipeline_ready = True
            return httpx.Response(200, json={"status": "SUCCESS"})
        if request.method == "POST" and path == "/ingestion/fixtures/synthetic-validation":
            self.validation_ingestion_posts += 1
            return httpx.Response(
                200,
                json={"raw_ingested": 31, "parsed_ingested": 31},
            )
        if request.method == "POST" and path == "/normalization/run":
            self.normalization_posts += 1
            return httpx.Response(
                200,
                json={"total_normalized_created": 31},
            )
        if request.method == "POST" and path == "/index/calculate":
            self.index_posts += 1
            return httpx.Response(200, json={"status": "success"})
        if request.method == "POST" and path == "/backtest/run":
            import json

            self.backtest_posts += 1
            self.backtest_payload = json.loads(request.content)
            self.backtest_result = {
                "reference_source": self.backtest_payload["reference_source"],
                "status": "VALIDATED",
                "data_mode": self.backtest_payload["data_mode"],
                "route_id": self.backtest_payload["route_id"],
                "booking_horizon": self.backtest_payload["booking_horizon"],
                "methodology": self.backtest_payload["methodology"],
                "sample_count": len(self.backtest_payload["reference_data"]),
                "match_count": len(self.backtest_payload["reference_data"]),
            }
            return httpx.Response(200, json=self.backtest_result)
        if request.method == "POST" and path == "/quality/recalculate":
            self.dq_posts += 1
            return httpx.Response(200, json={"status": "recalculated"})
        return httpx.Response(404, json={"detail": "unexpected endpoint"})


def build_seeder(fake: SeedAPIFake):
    client = httpx.Client(transport=httpx.MockTransport(fake))
    return ProductionDemoSeeder(
        client,
        BASE_URL,
        reference_values=load_demo_reference_baseline(),
    ), client


def test_api_target_requires_explicit_credential_free_https_url():
    assert validate_api_base_url(BASE_URL) == (
        BASE_URL,
        "sih-backend-kvyb.onrender.com",
    )
    with pytest.raises(SeedSafetyError):
        validate_api_base_url(None)
    with pytest.raises(SeedSafetyError):
        validate_api_base_url("https://user:secret@sih-backend-kvyb.onrender.com/api/v1")
    with pytest.raises(SeedSafetyError):
        validate_api_base_url("http://sih-backend-kvyb.onrender.com/api/v1")
    with pytest.raises(SeedSafetyError):
        validate_api_base_url("https://other.example.test/api/v1")
    with pytest.raises(SeedSafetyError):
        validate_api_base_url("https://sih-backend-kvyb.onrender.com:443/api/v1")
    with pytest.raises(SeedSafetyError):
        validate_api_base_url("https://sih-backend-kvyb.onrender.com/api/v1/")


def test_health_or_status_failure_fails_closed_before_any_post():
    fake = SeedAPIFake()
    fake.fail_pipeline_status = True
    seeder, client = build_seeder(fake)
    try:
        with pytest.raises(SeedSafetyError, match="HTTP 503"):
            seeder.run(execute=True)
        assert fake.pipeline_posts == 0
        assert fake.dq_posts == 0
    finally:
        client.close()


def test_dry_run_never_sends_write_requests_and_accepts_empty_legacy_weights(
    capsys, monkeypatch
):
    fake = SeedAPIFake()
    fake.legacy_empty_weights = True
    monkeypatch.setattr(
        ProductionDemoSeeder,
        "_simulate_empty_historical_pipeline",
        staticmethod(
            lambda: {
                "raw": 450,
                "parsed": 450,
                "provenance": 450,
                "normalized": 450,
                "dq_logs": 1,
                "routes": 9,
                "source_health": 1,
                "elementary_indices": 90,
                "national_indices": 0,
                "duplicates_skipped": 0,
                "invalid_rejected": 0,
            }
        ),
    )
    seeder, client = build_seeder(fake)
    try:
        seeder.run(execute=False)
        assert fake.pipeline_posts == 0
        output = capsys.readouterr().out
        assert "DRY RUN" in output
        assert "Database state: EMPTY" in output
        assert "legacy empty response treated as UNAVAILABLE" in output
        assert "historical raw observations: create=450 skip=0" in output
        assert "historical elementary index rows: create=90 skip=0" in output
        assert "national weighted index rows: create=0 skip=0" in output
        assert "synthetic validation raw observations: create=31 skip=0" in output
        assert "synthetic T+1 elementary route-index rows: create=30 skip=0" in output
        assert "synthetic route-level benchmark runs: create=1 skip=0" in output
        assert "30 date/value pairs used by the backtest" in output
    finally:
        client.close()


def test_repeated_execution_does_not_duplicate_dq_or_pipeline_records(capsys):
    fake = SeedAPIFake()
    seeder, client = build_seeder(fake)
    try:
        seeder.run(execute=True)
        first_output = capsys.readouterr().out
        assert "Created count deltas" in first_output
        assert fake.pipeline_posts == 1
        assert fake.dq_posts == 0
        assert fake.validation_ingestion_posts == 1
        assert fake.normalization_posts == 1
        assert fake.index_posts == 30
        assert fake.backtest_posts == 1
        assert fake.backtest_payload["route_id"] == REFERENCE_ROUTE_ID
        assert fake.backtest_payload["reference_source"] == REFERENCE_SOURCE
        assert fake.backtest_payload["data_mode"] == "SYNTHETIC"

        seeder.run(execute=True)
        second_output = capsys.readouterr().out
        assert "Database state: EXISTING RECORDS" in second_output
        assert "already complete; all writes skipped" in second_output
        assert fake.pipeline_posts == 1
        assert fake.dq_posts == 0
        assert fake.validation_ingestion_posts == 1
        assert fake.normalization_posts == 1
        assert fake.index_posts == 30
        assert fake.backtest_posts == 1
    finally:
        client.close()


def test_execute_requires_matching_hostname_confirmation(capsys):
    assert main(
        [
            "--api-base-url",
            BASE_URL,
            "--execute",
            "--confirm-target",
            "wrong.example.test",
        ]
    ) == 2
    assert "hostname" in capsys.readouterr().err


def test_partial_snapshot_does_not_claim_exact_create_skip_counts(capsys, monkeypatch):
    fake = SeedAPIFake()
    fake.pipeline_ready = True
    fake.pipeline_ready = False

    def partial_status(request: httpx.Request) -> httpx.Response:
        response = fake(request)
        if request.method == "GET" and request.url.path.endswith("/pipeline/status"):
            payload = response.json()
            payload["counts"]["raw"] = 1
            return httpx.Response(200, json=payload)
        return response

    client = httpx.Client(transport=httpx.MockTransport(partial_status))
    seeder = ProductionDemoSeeder(client, BASE_URL)
    try:
        with pytest.raises(SeedSafetyError, match="aggregate-only snapshot"):
            seeder.run(execute=False)
        assert fake.pipeline_posts == 0
        assert "Before counts" in capsys.readouterr().out
    finally:
        client.close()
