"""What each SYMMARTYS answer carries: the output schema a hub publishes and signs into its 402.

``required`` holds the members that every successful answer has, on every path through the code. Members that depend
on the input or the source are listed without being required. A source that cannot answer raises, and the call is
``ok: false``, so a refusal never has to match these. Until 2027-01-01 all eighteen said only ``{"type": "object"}``,
and a checker such as JobCheck passed any object against that.

``tests/conftest.py`` checks every answer the test suite gets against this table.
"""

from __future__ import annotations

from typing import Any

_S: dict[str, Any] = {"type": "string"}
_SN: dict[str, Any] = {"type": ["string", "null"]}
_I: dict[str, Any] = {"type": "integer"}
_IN: dict[str, Any] = {"type": ["integer", "null"]}
_B: dict[str, Any] = {"type": "boolean"}
_O: dict[str, Any] = {"type": "object"}
_ON: dict[str, Any] = {"type": ["object", "null"]}
_A: dict[str, Any] = {"type": "array"}


def _evidence(text: str = "source URL, fetch time and SHA-256 of what the source answered") -> dict[str, Any]:
    return {"type": "object", "description": text}


def _out(always: dict[str, Any], sometimes: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"type": "object", "required": list(always), "properties": {**always, **(sometimes or {})}}


_CACHED = {"cached": _B, "cache_age_s": {"type": "number"}}

OUTPUT_SCHEMAS: dict[str, dict[str, Any]] = {
    "symmartys.vat.check@v1": _out(
        {"vat": _S, "country_code": _S, "valid": _B, "name": _SN, "address": _SN, "checked_at": _S,
         "consultation_number": _SN, "requester_vat": _SN, "note": _S, "evidence": _evidence()}, _CACHED),
    "symmartys.lei.lookup@v1": _out(
        {"found": _B},
        {"record": {"type": "object", "description": "the LEI record, when found by LEI or by one exact name"},
         "candidates": {"type": "array", "description": "ranked matches of a name"}, "query": _S, "lei": _S,
         "note": _S, "evidence": _evidence(), **_CACHED}),
    "symmartys.fx.rate@v1": _out(
        {"base": _S, "quote": _S, "requested_date": _SN, "ecb_date": _S, "rate": _S, "inverse": _S, "via": _SN,
         "eur_rates": _O, "latest_ecb_date": _S, "note": _S, "evidence": _evidence()},
        {"amount": _S, "converted": _S}),
    "symmartys.sanctions.screen@v1": _out(
        {"query": _O, "listed": _B, "hits": _A,
         "lists": {"type": "array", "description": "each list screened, with its date and SHA-256"}, "note": _S}),
    "symmartys.timestamp.stamp@v1": _out(
        {"digest": _S, "status": _S, "proof": {"type": "string", "description": "the .ots proof, base64"},
         "proof_sha256": _S, "calendars": _A, "submitted_at": _S, "next": _S, "note": _S}),
    "symmartys.timestamp.verify@v1": _out(
        {"digest": _S, "status": _S, "bitcoin": _A, "existed_by": _SN, "pending_calendars": _A,
         "calendars_asked": _O, "proof": _S, "proof_changed": _B}, {"note": _S, "how_to_verify": _S}),
    "symmartys.web.capture@v1": _out(
        {"record": {"type": "object", "description": "final URL, redirects, IP, status, headers, TLS, body SHA-256"},
         "record_sha256": _S, "anchor": _ON, "body_b64": _SN, "how_to_verify": _S, "note": _S}, {"body_note": _S}),
    "symmartys.domain.rdap@v1": _out(
        {"domain": _S, "queried": _S, "tld": _S, "registered": _B, "registry_terms": _A, "evidence": _evidence()},
        {"created": _SN, "updated": _SN, "expires": _SN, "age_days": _IN, "registrar": _ON, "status": _A,
         "nameservers": _A, "dnssec": _B, "note": _S, **_CACHED}),
    "symmartys.company.lookup@v1": _out(
        {"country": _S, "query": _O, "found": _B, "companies": _A, "evidence": _evidence()},
        {"personal_data": _O, "note": _S, **_CACHED}),
    "symmartys.company.verify@v1": _out(
        {"verdict": {"type": "string", "enum": ["confirmed", "attention", "candidates", "not_found", "inconclusive"]},
         "summary": _S, "next": _S, "query": _O, "entity": _ON, "checks": _O, "agreement": _A, "warnings": _A,
         "thresholds": _O, "scope": _S}, {"personal_data": _O}),
    "symmartys.eori.check@v1": _out({"results": _A, "checked_on": _S, "note": _S, "evidence": _evidence()}),
    "symmartys.calendar.check@v1": _out(
        {"calendar": _O, "date": _S, "weekday": _S, "is_business_day": _B, "holiday": _SN, "weekend": _A,
         "next_business_day": _S, "previous_business_day": _S, "evidence": _evidence("python-holidays version and licence")},
        {"add_business_days": _I, "result_date": _S, "until": _S, "business_days_between": _I, "between_note": _S,
         "holidays": _A}),
    "symmartys.timer.set@v1": _out(
        {"timer_id": _S, "token": {"type": "string", "description": "shown once"}, "kind": _S, "callback": _S,
         "due_at": _S, "expires_at": _S, "note": _S}, {"deadman_seconds": _I, "next": _S}),
    "symmartys.timer.checkin@v1": _out({"timer_id": _S, "state": _S, "due_at": _S, "checked_in_at": _S}),
    "symmartys.timer.cancel@v1": _out({"timer_id": _S, "state": _S}, {"note": _S}),
    "symmartys.timer.status@v1": _out(
        {"timer_id": _S, "kind": _S, "state": _S, "callback": _S, "due_at": _S, "deadman_seconds": _IN,
         "created_at": _S, "expires_at": _S, "last_checkin": _SN, "attempts": _I, "fired_at": _SN,
         "delivered_status": _IN, "last_error": _SN}),
    "symmartys.sources@v1": _out(
        {"sources": _A, "sanctions": _O, "calendars": _O, "timers": _O, "bitcoin_headers": _O, "version": _S,
         "ecb_latest": _S}),
    "vuln.cve.lookup@v1": _out(
        {"found": _B, "cve_id": _S, "published": _SN, "last_modified": _SN, "vuln_status": _SN, "description": _SN,
         "cvss_base_score": {"type": ["number", "null"]}, "cvss_severity": _SN, "nvd_notice": _S,
         "evidence": _evidence()}),
}
