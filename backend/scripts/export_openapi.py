"""Write the API's OpenAPI spec to docs/api/openapi.json.

    uv run python -m scripts.export_openapi

The same spec is served live at /openapi.json and drawn at /docs. A copy in the
repo lets reviewers see API changes in a pull request diff, and lets the Phase 4
dashboard generate its TypeScript types (openapi-typescript) without a running API.
tests/test_openapi.py fails if the copy is out of date.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.main import create_app

OUT = Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi.json"


def render() -> str:
    return json.dumps(create_app().openapi(), indent=2, sort_keys=True) + "\n"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(), encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
