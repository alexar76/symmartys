"""Every SYMMARTYS capability publishes 2-5 sample requests in the v2 manifest."""

import json
from pathlib import Path

import symmartys

QUERIES = {k: v for k, v in json.loads(
    (Path(symmartys.__file__).with_name("representative_queries.json")).read_text(encoding="utf-8")).items()
    if not k.startswith("_")}


def test_every_capability_has_queries(tmp_path, monkeypatch):
    monkeypatch.setenv("SYMMARTYS_SIGNING_KEY", str(tmp_path / "k.pem"))
    from oracle_core import Protocol

    from symmartys.capabilities import Runtime, build_spec

    spec = build_spec(Runtime(), "https://symmartys.example.test")
    tools = Protocol(spec).manifest()["tools"]
    assert {t["capability_id"] for t in tools} <= set(QUERIES)
    for tool in tools:
        assert tool["representative_queries"] == QUERIES[tool["capability_id"]]
        assert 2 <= len(tool["representative_queries"]) <= 5
