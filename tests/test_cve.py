"""NIST NVD CVE lookup — miss and missing key are ok:false / no debit."""

from __future__ import annotations

import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from symmartys.app import build_app
from symmartys.capabilities import Runtime
from symmartys import cve
from symmartys.fx import HIST_URL
from symmartys.net import UpstreamError


@pytest.fixture
def client(tmp_path, monkeypatch, upstream):
    monkeypatch.setenv("SYMMARTYS_SIGNING_KEY_PATH", str(tmp_path / "k"))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("h.csv", "Date, USD, \n2026-10-15,1.1208,\n")
    upstream.on("GET", HIST_URL, body=buf.getvalue())
    return TestClient(build_app(Runtime(), public_url="http://symmartys.test"))


def test_missing_key_is_upstream_error(monkeypatch):
    monkeypatch.delenv("NVD_API_KEY", raising=False)
    monkeypatch.delenv("SYMMARTYS_NVD_API_KEY", raising=False)
    with pytest.raises(UpstreamError, match="NVD_API_KEY"):
        cve.lookup("CVE-2024-1234")


def test_bad_cve_id_is_value_error(monkeypatch):
    monkeypatch.setenv("NVD_API_KEY", "test-key")
    with pytest.raises(ValueError):
        cve.lookup("not-a-cve")


def test_miss_and_hit(monkeypatch, upstream):
    monkeypatch.setenv("NVD_API_KEY", "test-key")
    upstream.on(
        "GET", "https://services.nvd.nist.gov/rest/json/cves/2.0",
        json={"resultsPerPage": 0, "totalResults": 0, "vulnerabilities": []},
    )
    with pytest.raises(UpstreamError, match="not found"):
        cve.lookup("CVE-2099-99999")

    upstream.on(
        "GET", "https://services.nvd.nist.gov/rest/json/cves/2.0",
        json={
            "resultsPerPage": 1, "totalResults": 1,
            "vulnerabilities": [{
                "cve": {
                    "id": "CVE-2024-1234",
                    "published": "2024-03-13T16:15:18.390",
                    "lastModified": "2024-06-17T07:03:46.833",
                    "vulnStatus": "Modified",
                    "descriptions": [{"lang": "en", "value": "Example vulnerability."}],
                    "metrics": {"cvssMetricV31": [{"cvssData": {
                        "baseScore": 7.5, "baseSeverity": "HIGH",
                    }}]},
                },
            }],
        },
    )
    out = cve.lookup("CVE-2024-1234")
    assert out["found"] is True and out["cve_id"] == "CVE-2024-1234"
    assert out["cvss_base_score"] == 7.5
    assert "NVD" in out["nvd_notice"]
    assert out["evidence"]["licence"]


def test_invoke_without_key_is_ok_false(client, monkeypatch):
    monkeypatch.delenv("NVD_API_KEY", raising=False)
    monkeypatch.delenv("SYMMARTYS_NVD_API_KEY", raising=False)
    body = client.post("/ai-market/v2/invoke", json={
        "capability_id": "vuln.cve.lookup@v1", "input": {"cve_id": "CVE-2024-1234"},
    }).json()
    assert body["ok"] is False and "receipt" not in body


def test_manifest_lists_cve_capability(client):
    tools = {t["capability_id"]: t for t in client.get("/ai-market/v2/manifest").json()["tools"]}
    assert "vuln.cve.lookup@v1" in tools
    assert tools["vuln.cve.lookup@v1"]["price_per_call_usd"] == 0.001
    assert "NVD" in tools["vuln.cve.lookup@v1"]["description"]
