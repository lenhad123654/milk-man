"""Tests for milk_man.commands.main dispatch output."""

from milk_man import commands


def test_import_lists_each_operation_with_its_method(write_spec):
    spec_path = write_spec(
        {
            "/pets/{petId}": {
                "get": {"responses": {"200": {"description": "ok"}}},
                "delete": {"responses": {"204": {"description": "gone"}}},
            }
        }
    )

    result = commands.main("import", [str(spec_path)])

    assert result == ["GET /pets/**var**", "DELETE /pets/**var**"]
