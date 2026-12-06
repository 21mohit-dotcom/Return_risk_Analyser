"""The OpenAPI spec: every endpoint is documented, and docs/api/openapi.json is current."""

from scripts.export_openapi import OUT, render


def test_spec_lists_every_endpoint() -> None:
    import json

    paths = json.loads(render())["paths"]
    for path in (
        "/api/v1/auth/login",
        "/api/v1/score/return",
        "/api/v1/customers",
        "/api/v1/customers/{customer_id}",
        "/api/v1/returns/{return_id}",
        "/api/v1/review-queue",
        "/api/v1/review-cases/{case_id}/decision",
        "/api/v1/review-cases/labels",
        "/api/v1/analytics/summary",
        "/api/v1/analytics/trends",
        "/api/v1/analytics/categories",
        "/api/v1/rules",
        "/api/v1/export/flagged.csv",
    ):
        assert path in paths, path


def test_committed_spec_is_up_to_date() -> None:
    assert OUT.read_text(encoding="utf-8") == render(), (
        "API changed: run `uv run python -m scripts.export_openapi` and commit the file"
    )
