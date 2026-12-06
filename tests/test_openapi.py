import json
from typing import Any

import pytest

from milk_man.discover.openapi import import_openapi


def test_import_openapi_json_resolves_schemas_and_persists(
    fake_project, tmp_path, read_endpoints
):
    spec_path = tmp_path / "openapi.json"
    spec_path.write_text(
        json.dumps(
            {
                "openapi": "3.1.0",
                "info": {"title": "Test API", "version": "1"},
                "paths": {
                    "/users": {
                        "post": {
                            "requestBody": {
                                "content": {
                                    "application/json": {
                                        "schema": {"$ref": "#/components/schemas/User"}
                                    }
                                }
                            },
                            "responses": {
                                "201": {
                                    "content": {
                                        "application/json": {
                                            "schema": {
                                                "$ref": "#/components/schemas/User"
                                            }
                                        }
                                    }
                                },
                                "200": {
                                    "content": {
                                        "application/json": {
                                            "schema": {"type": "boolean"}
                                        }
                                    }
                                },
                            },
                        }
                    }
                },
                "components": {
                    "schemas": {
                        "User": {
                            "type": "object",
                            "properties": {"name": {"type": "string"}},
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    import_openapi(spec_path)

    [saved] = read_endpoints()
    assert saved["method"] == "POST"
    assert saved["body_schema"] == {
        "type": "object",
        "properties": {"name": {"type": "string"}},
    }
    assert saved["response_schema"] == {"type": "boolean"}
    assert saved["documented_status"] == 200
    # The observed fields stay empty until live traffic is seen.
    assert saved["body"] == {}
    assert saved["response_body"] is None
    assert saved["response_status"] is None
    assert saved["observed_by"] == {
        "source_code": False,
        "live_traffic": False,
        "imported": True,
    }


def test_import_openapi_yaml_extracts_parameters_and_response(fake_project, tmp_path):
    spec_path = tmp_path / "openapi.yaml"
    spec_path.write_text(
        """
openapi: 3.0.3
info:
  title: Test API
  version: "1"
paths:
  /users/{user_id}:
    parameters:
      - name: user_id
        in: path
        required: true
        schema:
          type: integer
    get:
      responses:
        "200":
          content:
            application/json:
              schema:
                type: object
                properties:
                  id:
                    type: integer
""",
        encoding="utf-8",
    )

    imported = import_openapi(spec_path)

    assert imported[0]["body_schema"] == {"user_id": {"type": "integer"}}
    assert imported[0]["documented_status"] == 200
    assert imported[0]["response_schema"]["type"] == "object"


@pytest.mark.parametrize("version", ["2.0", "3.2.0"])
def test_import_openapi_rejects_unsupported_versions(tmp_path, version):
    spec_path = tmp_path / "openapi.json"
    spec_path.write_text(
        json.dumps({"openapi": version, "paths": {}}),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Only OpenAPI 3.0 and 3.1"):
        import_openapi(spec_path)


def pet_paths(pet_properties: dict[str, Any], status: str = "200") -> dict[str, Any]:
    """Paths object with GET /pets/{petId} returning a Pet with the given properties."""
    return {
        "/pets/{petId}": {
            "get": {
                "responses": {
                    status: {
                        "content": {
                            "application/json": {
                                "schema": {"type": "object", "properties": pet_properties}
                            }
                        }
                    }
                }
            }
        }
    }


def test_reimport_replaces_documented_fields_instead_of_blending(
    write_spec, read_endpoints
):
    import_openapi(
        write_spec(pet_paths({"id": {"type": "integer"}, "name": {"type": "string"}}))
    )

    import_openapi(write_spec(pet_paths({"id": {"type": "integer"}}, status="201")))

    [saved] = read_endpoints()
    assert saved["response_schema"] == {
        "type": "object",
        "properties": {"id": {"type": "integer"}},
    }
    assert saved["documented_status"] == 201


def old_style_imported_record(*, live_traffic: bool) -> dict[str, Any]:
    """A record written before documented fields existed: the spec's schema sits in body."""
    return {
        "route": "/pets/**var**",
        "method": "GET",
        "body": {"petId": {"type": "integer"}},
        "observed_by": {
            "source_code": False,
            "live_traffic": live_traffic,
            "imported": True,
        },
        "response_body": {"type": "object"},
        "response_status": 204,
    }


@pytest.mark.parametrize(
    "live_traffic, expected_observed",
    [
        # Never seen in traffic: whatever sits there is stale spec data.
        (False, ({}, None, None)),
        # Seen in traffic: real samples are kept.
        (True, ({"petId": {"type": "integer"}}, {"type": "object"}, 204)),
    ],
)
def test_reimport_clears_observed_fields_only_without_traffic(
    seed_endpoints, write_spec, read_endpoints, live_traffic, expected_observed
):
    seed_endpoints([old_style_imported_record(live_traffic=live_traffic)])

    import_openapi(write_spec(pet_paths({"id": {"type": "integer"}})))

    [saved] = read_endpoints()
    observed = (saved["body"], saved["response_body"], saved["response_status"])
    assert observed == expected_observed


def test_operation_without_request_details_has_no_body_schema(
    write_spec, read_endpoints
):
    paths = pet_paths({"id": {"type": "integer"}})
    paths["/pets"] = {"get": {"responses": {"200": {"description": "ok"}}}}

    import_openapi(write_spec(paths))

    [pets] = [e for e in read_endpoints() if e["route"] == "/pets"]
    assert pets["body_schema"] is None


def test_reimport_removes_documented_details_the_spec_dropped(
    write_spec, read_endpoints
):
    pet = {"type": "object", "properties": {"name": {"type": "string"}}}
    import_openapi(
        write_spec(
            {
                "/pets/{petId}": {
                    "put": {
                        "requestBody": {"content": {"application/json": {"schema": pet}}},
                        "responses": {
                            "201": {"content": {"application/json": {"schema": pet}}}
                        },
                    }
                }
            }
        )
    )

    import_openapi(
        write_spec(
            {"/pets/{petId}": {"put": {"responses": {"default": {"description": "x"}}}}}
        )
    )

    [saved] = read_endpoints()
    documented = (saved["body_schema"], saved["response_schema"], saved["documented_status"])
    assert documented == (None, None, None)
