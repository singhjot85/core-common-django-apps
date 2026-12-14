"""OpenAPI schema snapshot test guarding the public API contract during refactors."""

import json
import os
from pathlib import Path

import pytest
from drf_spectacular.generators import SchemaGenerator

SNAPSHOT = Path(__file__).parent / "openapi_snapshot.json"


@pytest.mark.e2e
@pytest.mark.django_db
class TestOpenAPISnapshot:
    def test_openapi_schema_matches_snapshot(self):
        """Public API OpenAPI schema matches the committed snapshot."""
        schema = SchemaGenerator().get_schema(request=None, public=True)
        current = json.dumps(schema, indent=2, sort_keys=True, default=str)

        if os.environ.get("UPDATE_SNAPSHOT") == "1":
            SNAPSHOT.write_text(current + "\n")
            pytest.skip("snapshot updated")

        assert current == SNAPSHOT.read_text().rstrip("\n")
