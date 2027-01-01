"""The published output schemas are complete, and say something. The answers themselves are checked against them in
every other test of this suite (conftest.answers_match_their_output_schema)."""

from __future__ import annotations

import jsonschema
import pytest

from symmartys.output_schemas import OUTPUT_SCHEMAS


def test_every_capability_has_one_and_it_rules_something_out(tmp_path):
    from conftest import _answering_functions

    checked = {capability for _, _, capability in _answering_functions()}
    assert checked | {"symmartys.sources@v1"} == set(OUTPUT_SCHEMAS), "a capability whose answers no test checks"
    for capability, schema in OUTPUT_SCHEMAS.items():
        jsonschema.Draft202012Validator.check_schema(schema)
        assert schema["required"] and set(schema["required"]) <= set(schema["properties"]), capability
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({"note": "something else"}, schema)
