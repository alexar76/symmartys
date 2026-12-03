"""The cache's promises, and the counterparty card on recorded answer shapes, without the network."""

from __future__ import annotations

import json

import httpx
import pytest

from conftest import FIX
from symmartys import cache, counterparty, lei, rdap, registries, sources, vat
from symmartys.net import UpstreamError

GLEIF = "https://api.gleif.org/api/v1"
VIES = vat.CHECK_URL
DB_LEI = "7LTWFZYICNSX8D621K86"


def _vies(**over):
    body = {"countryCode": "FR", "vatNumber": "27552032534", "requestDate": "2026-12-03T17:00:00.000Z",
            "valid": True, "requestIdentifier": "", "name": "SA DANONE", "address": "17 BD HAUSSMANN\n75009 PARIS"}
    body.update(over)
    return body


class Lists:
    """The sanctions service's `screen`, answering from a table."""

    def __init__(self, listed: dict[str, list[dict]] | None = None, fail: bool = False):
        self.listed, self.fail, self.asked = listed or {}, fail, []

    def screen(self, *, name=None, limit=10, **_):
        self.asked.append(name)
        if self.fail:
            raise UpstreamError("sanctions lists are not loaded yet")
        hits = self.listed.get(name, [])
        return {"listed": bool(hits), "hits": hits,
                "lists": [{"list": "OFAC-SDN", "published": "2026-10-15", "sha256": "ab" * 32}]}


@pytest.fixture
def clock(monkeypatch):
    now = [1_800_000_000.0]
    monkeypatch.setattr(cache.time, "time", lambda: now[0])
    return now


# ── the cache ─────────────────────────────────────────────────────────────────


def test_an_answer_is_given_again_while_young_and_says_so(upstream, clock):
    upstream.on("GET", f"{registries.BRREG}/923609016", body=(FIX / "brreg_923609016.json").read_bytes())
    first = registries.lookup("NO", number="923609016")
    assert first["cached"] is False and "cache_age_s" not in first
    asked = len(upstream.calls)
    clock[0] += 600
    again = registries.lookup("no", number="923 609 016")       # the same company, written otherwise
    assert again["cached"] is True and again["cache_age_s"] == 600
    assert len(upstream.calls) == asked, "the register was not asked again"
    assert again["evidence"]["fetched_at"] == first["evidence"]["fetched_at"], "the evidence keeps the fetch it came from"
    assert again["companies"] == first["companies"]


def test_past_its_time_the_source_is_asked_again(upstream, clock):
    upstream.on("GET", f"{registries.BRREG}/923609016", body=(FIX / "brreg_923609016.json").read_bytes())
    registries.lookup("NO", number="923609016")
    asked = len(upstream.calls)
    clock[0] += registries.CACHE_TTL_S + 1
    fresh = registries.lookup("NO", number="923609016")
    assert fresh["cached"] is False and len(upstream.calls) == asked + 1


def test_past_its_time_a_source_that_is_down_is_an_error_not_the_old_copy(upstream, clock):
    upstream.on("GET", f"{registries.BRREG}/923609016", body=(FIX / "brreg_923609016.json").read_bytes())
    registries.lookup("NO", number="923609016")
    clock[0] += registries.CACHE_TTL_S + 1
    upstream.on("GET", f"{registries.BRREG}/923609016", 503)
    with pytest.raises(UpstreamError):
        registries.lookup("NO", number="923609016")
    # … and the error was not kept: the register answers again, and so does the lookup.
    upstream.on("GET", f"{registries.BRREG}/923609016", body=(FIX / "brreg_923609016.json").read_bytes())
    assert registries.lookup("NO", number="923609016")["cached"] is False


def test_not_found_is_kept_an_hour_not_a_day(upstream, clock):
    upstream.on("GET", f"{registries.BRREG}/974760673", 404)
    assert registries.lookup("NO", number="974760673")["found"] is False
    clock[0] += registries.CACHE_TTL_NOT_FOUND_S - 1
    assert registries.lookup("NO", number="974760673")["cached"] is True
    clock[0] += 2
    assert registries.lookup("NO", number="974760673")["cached"] is False


def test_a_cached_answer_cannot_be_changed_by_the_caller_who_got_it(upstream):
    upstream.on("GET", f"{registries.BRREG}/923609016", body=(FIX / "brreg_923609016.json").read_bytes())
    registries.lookup("NO", number="923609016")["companies"][0]["name"] = "SOMEONE ELSE AS"
    assert registries.lookup("NO", number="923609016")["companies"][0]["name"] == "EQUINOR ASA"


def test_vies_validity_is_kept_an_hour_and_a_check_in_a_requesters_name_never(upstream, clock):
    upstream.on("POST", VIES, json=_vies())
    assert vat.check("FR27552032534")["cached"] is False
    asked = len(upstream.calls)
    clock[0] += 3000
    again = vat.check("fr 27 552 032 534")
    assert again["cached"] is True and again["cache_age_s"] == 3000 and len(upstream.calls) == asked
    assert again["checked_at"] == "2026-12-03T17:00:00.000Z", "it says when the check was made"
    # A consultation number is VIES's proof of one check: asked every time, never stored.
    upstream.on("POST", VIES, json=_vies(requestIdentifier="WAPIAAAAZ1x"))
    named = vat.check("FR27552032534", requester_vat="DE811569869")
    assert named["cached"] is False and named["consultation_number"] == "WAPIAAAAZ1x"
    assert len(upstream.calls) == asked + 1
    assert vat.check("FR27552032534")["consultation_number"] is None, "the anonymous answer was not replaced"
    vat.check("FR27552032534", requester_vat="DE811569869")
    assert len(upstream.calls) == asked + 2
    clock[0] += 601
    assert vat.check("FR27552032534")["cached"] is False


def test_an_lei_record_is_kept_a_day_with_or_without_parents_apart(upstream, clock):
    upstream.on("GET", f"{GLEIF}/lei-records/{DB_LEI}", body=(FIX / "gleif_record_deutsche_bank.json").read_bytes())
    upstream.on("GET", f"{GLEIF}/lei-records/{DB_LEI}/", 404)
    assert lei.lookup(lei=DB_LEI)["cached"] is False
    asked = len(upstream.calls)
    assert lei.lookup(lei="7ltw fzyi cnsx 8d62 1k86")["cached"] is True and len(upstream.calls) == asked
    assert lei.lookup(lei=DB_LEI, parents=False)["cached"] is False, "another question, another entry"
    with pytest.raises(ValueError):
        lei.lookup(lei="7LTWFZYICNSX8D621K87")          # a typo is refused before the cache is asked
    clock[0] += lei.CACHE_TTL_S + 1
    assert lei.lookup(lei=DB_LEI)["cached"] is False


def test_the_oldest_entry_goes_when_the_cache_is_full():
    small = cache.TtlCache(max_entries=2)
    for key in ("a", "b", "c"):
        small.put(key, {"v": key}, 60)
    assert small.get("a") is None and small.get("b")[1] == {"v": "b"} and small.get("c")[1] == {"v": "c"}


# ── what a bare string names ──────────────────────────────────────────────────


@pytest.mark.parametrize("text,kind,value", [
    ("7LTWFZYICNSX8D621K86", "lei", DB_LEI),
    ("7ltw fzyi cnsx 8d62 1k86", "lei", DB_LEI),
    ("FR27552032534", "vat", "FR27552032534"),
    ("fr 27 552 032 534", "name", "fr 27 552 032 534"),      # with spaces it is not taken for a number
    ("GR123456789", "vat", "GR123456789"),
    ("US123456789", "name", "US123456789"),                  # not a VIES prefix
    ("example.com", "domain", "example.com"),
    ("https://shop.example.co.uk/pay?x=1", "domain", "https://shop.example.co.uk/pay?x=1"),
    ("Danone", "name", "Danone"),
    ("Deutsche Bank AG", "name", "Deutsche Bank AG"),
    ("7LTWFZYICNSX8D621K87", "name", "7LTWFZYICNSX8D621K87"),  # a failed check digit is not an LEI
])
def test_a_bare_string_is_read_as_what_it_is(text, kind, value):
    assert counterparty.classify(text) == (kind, value)


# ── the card ──────────────────────────────────────────────────────────────────


def test_a_french_vat_number_alone_gives_vies_the_register_and_the_lists(upstream):
    upstream.on("POST", VIES, json=_vies())
    upstream.on("GET", registries.FR_SEARCH, body=(FIX / "fr_search_552032534.json").read_bytes())
    lists = Lists()
    out = counterparty.verify(sanctions=lists, query="FR27552032534")
    assert out["verdict"] == "confirmed" and out["query"] == {"vat": "FR27552032534"}
    assert out["checks"]["vat"]["status"] == "valid"
    # No country and no number were given: the SIREN came out of the VAT number.
    register = out["checks"]["register"]
    assert register["status"] == "found" and register["country"] == "FR" and register["asked"] == "by number from the vat"
    assert register["record"]["company_number"] == "552032534" and "register" not in register["record"]
    assert out["entity"]["name"] == "DANONE" and out["entity"]["vat"] == "FR27552032534"
    assert out["entity"]["company_number"] == "552032534" and out["entity"]["country"] == "FR"
    # VIES says "SA DANONE", the register "DANONE": one company.
    (pair,) = out["agreement"]
    assert pair["between"] == ["vat", "register"] and pair["agree"] is True
    assert sorted(lists.asked) == ["DANONE", "SA DANONE"] and out["checks"]["sanctions"]["status"] == "clear"
    assert out["warnings"] == [] and "6(1)(f)" in out["personal_data"]["lawful_basis"]
    assert "not a compliance determination" in out["scope"]
    for check in ("vat", "register"):
        assert out["checks"][check]["evidence"]["sha256"] and out["checks"][check]["cached"] is False


def test_the_second_card_of_the_same_company_asks_no_source_again(upstream):
    upstream.on("POST", VIES, json=_vies())
    upstream.on("GET", registries.FR_SEARCH, body=(FIX / "fr_search_552032534.json").read_bytes())
    counterparty.verify(sanctions=Lists(), vat="FR27552032534")
    asked = len(upstream.calls)
    again = counterparty.verify(sanctions=Lists(), vat="FR27552032534")
    assert len(upstream.calls) == asked
    assert again["checks"]["vat"]["cached"] is True and again["checks"]["register"]["cached"] is True
    assert again["verdict"] == "confirmed"


def test_an_lei_gives_the_record_and_a_country_without_a_register_says_so(upstream):
    upstream.on("GET", f"{GLEIF}/lei-records/{DB_LEI}", body=(FIX / "gleif_record_deutsche_bank.json").read_bytes())
    upstream.on("GET", f"{GLEIF}/lei-records/{DB_LEI}/", 404)
    out = counterparty.verify(sanctions=Lists(), lei=DB_LEI)
    assert out["verdict"] == "confirmed"
    assert out["checks"]["lei"]["status"] == "found" and out["checks"]["lei"]["record"]["registered_as"] == "HRB 30000"
    # Germany has no open register here: said, not guessed, and not counted against the entity.
    assert out["checks"]["register"]["status"] == "no_register" and "DE" in out["checks"]["register"]["detail"]
    assert out["entity"]["name"] == "DEUTSCHE BANK AKTIENGESELLSCHAFT" and out["entity"]["status"] == "active"
    assert out["entity"]["lei"] == DB_LEI and out["entity"]["company_number"] == "HRB 30000"
    assert "personal_data" not in out


def test_a_register_number_with_its_country_and_a_name_that_is_another_company(upstream):
    upstream.on("GET", f"{registries.BRREG}/923609016", body=(FIX / "brreg_923609016.json").read_bytes())
    upstream.on("GET", f"{GLEIF}/fuzzycompletions", json={"data": []})
    upstream.on("GET", f"{GLEIF}/lei-records?filter", json={"data": []})
    out = counterparty.verify(sanctions=Lists(), company_number="923609016", country="no", name="Nordic Fish Trading")
    assert out["checks"]["register"]["status"] == "found" and out["checks"]["lei"]["status"] == "not_found"
    assert out["verdict"] == "attention"
    (pair,) = out["agreement"]
    assert pair["between"] == ["given", "register"] and pair["agree"] is False
    assert [w["code"] for w in out["warnings"]] == ["names_differ"]
    assert "looked at each warning" in out["next"]


def test_a_name_alone_is_never_a_confirmation(upstream):
    upstream.on("GET", f"{GLEIF}/fuzzycompletions",
                json=json.loads((FIX / "gleif_fuzzy_deutsche_bank.json").read_text()))
    upstream.on("GET", f"{GLEIF}/lei-records?filter",
                json=json.loads((FIX / "gleif_names_deutsche_bank.json").read_text()))
    out = counterparty.verify(sanctions=Lists(), query="Deutsche Bank")
    assert out["checks"]["lei"]["asked"] == "by name"
    assert out["checks"]["lei"]["status"] in ("candidates", "found_by_name")
    assert out["verdict"] == "candidates" and "not an identifier" in out["next"]
    assert "register" not in out["checks"], "no country was given: no register is guessed"


def test_a_sanctions_hit_an_inactive_entity_and_an_invalid_vat_each_call_for_attention(upstream):
    record = json.loads((FIX / "gleif_record_deutsche_bank.json").read_text())
    record["data"]["attributes"]["entity"]["status"] = "INACTIVE"
    record["data"]["attributes"]["registration"]["status"] = "LAPSED"
    upstream.on("GET", f"{GLEIF}/lei-records/{DB_LEI}", json=record)
    upstream.on("GET", f"{GLEIF}/lei-records/{DB_LEI}/", 404)
    upstream.on("POST", VIES, json=_vies(countryCode="DE", vatNumber="811907980", valid=False, name="---", address="---"))
    hit = {"score": 0.97, "matched": "DEUTSCHE BANK AG", "entry": {
        "list": "OFAC-SDN", "ref": "12345", "name": "DEUTSCHE BANK AKTIENGESELLSCHAFT", "kind": "entity",
        "un_ref": None, "programs": ["TEST"], "aliases": ["x"] * 30, "listed_on": "2026-01-01",
        "digital_currency_addresses": [{"asset": "XBT", "address": "1abc"}]}}
    out = counterparty.verify(sanctions=Lists({"DEUTSCHE BANK AKTIENGESELLSCHAFT": [hit]}), lei=DB_LEI, vat="DE811907980")
    assert out["verdict"] == "attention"
    codes = [(w["code"], w["level"]) for w in out["warnings"]]
    assert ("vat_invalid", "attention") in codes and ("entity_inactive", "attention") in codes
    assert ("sanctions_hit", "attention") in codes and ("lei_not_current", "note") in codes
    (listed,) = out["checks"]["sanctions"]["hits"]
    assert listed["ref"] == "12345" and listed["screened_as"] == "DEUTSCHE BANK AKTIENGESELLSCHAFT"
    assert "aliases" not in listed and "digital_currency_addresses" not in listed, "the card carries the reference, not the entry"
    assert out["entity"]["vat"] is None and out["summary"].endswith("3 warnings")


def test_a_source_that_is_down_is_named_and_the_card_is_built_from_the_rest(upstream):
    upstream.on("POST", VIES, json=_vies(userError="MS_UNAVAILABLE", valid=False))
    upstream.on("GET", registries.FR_SEARCH, body=(FIX / "fr_search_552032534.json").read_bytes())
    out = counterparty.verify(sanctions=Lists(fail=True), vat="FR27552032534")
    assert out["checks"]["vat"]["status"] == "unavailable" and out["checks"]["sanctions"]["status"] == "unavailable"
    assert out["checks"]["register"]["status"] == "found" and out["verdict"] == "confirmed"
    assert sorted(w["detail"].split(":")[0] for w in out["warnings"] if w["code"] == "source_unavailable") == ["sanctions", "vat"]
    # Nothing answered at all: nothing was learned, and the card says that.
    upstream.on("GET", registries.FR_SEARCH, 503)
    registries.CACHE.clear()
    assert counterparty.verify(sanctions=Lists(fail=True), vat="FR27552032534")["verdict"] == "inconclusive"


def test_a_valid_vat_number_without_a_published_name_names_the_card_by_the_number(upstream):
    upstream.on("POST", VIES, json=_vies(countryCode="DE", vatNumber="811907980", name="---", address="---"))
    out = counterparty.verify(sanctions=Lists(), query="DE811907980")
    assert out["verdict"] == "confirmed" and out["summary"] == "DE811907980: confirmed (in vat)"
    assert "sanctions" not in out["checks"], "no name was found to screen"


def test_nothing_in_any_register_is_not_found(upstream):
    upstream.on("GET", f"{GLEIF}/lei-records/529900J2KCFIPEYJIE34", 404)
    out = counterparty.verify(sanctions=Lists(), lei="529900J2KCFIPEYJIE34")
    assert out["verdict"] == "not_found" and out["entity"] is None and out["checks"]["lei"]["status"] == "not_found"
    assert "sanctions" not in out["checks"], "no name was found to screen"


def test_a_domain_registered_last_month_is_said_so(upstream, monkeypatch):
    monkeypatch.setitem(sources.DYNAMIC_HOSTS, "iana_rdap", frozenset())
    monkeypatch.setattr(rdap, "GATE", rdap._Gate())
    boot = {"publication": "2026-09-30T23:00:03Z", "services": [[["com"], ["https://rdap.verisign.com/com/v1/"]]]}
    upstream.on("GET", rdap.BOOTSTRAP_URL, json=boot)
    monkeypatch.setattr(rdap, "BOOTSTRAP", rdap.Bootstrap())
    monkeypatch.setattr(rdap.lookup, "__kwdefaults__", {"bootstrap": rdap.BOOTSTRAP, "gate": None})
    old = json.loads((FIX / "rdap_example_com.json").read_text())
    upstream.on("GET", "https://rdap.verisign.com/com/v1/domain/example.com", json=old)
    out = counterparty.verify(sanctions=Lists(), domain="https://example.com/shop")
    assert out["checks"]["domain"]["status"] == "registered" and out["checks"]["domain"]["age_days"] > 11000
    assert out["verdict"] == "not_found", "a domain alone identifies no company"
    assert "does not prove a company" in out["checks"]["domain"]["note"]
    young = json.loads(json.dumps(old))
    import datetime as dt
    recent = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for event in young["events"]:
        if event["eventAction"] == "registration":
            event["eventDate"] = recent
    upstream.on("GET", "https://rdap.verisign.com/com/v1/domain/fresh-example.com", json={**young, "ldhName": "FRESH-EXAMPLE.COM"})
    out = counterparty.verify(sanctions=Lists(), domain="fresh-example.com")
    assert [w["code"] for w in out["warnings"]] == ["domain_new"] and out["verdict"] == "attention"


def test_input_that_names_nothing_or_half_of_a_register_number_is_refused():
    with pytest.raises(ValueError, match="name the counterparty"):
        counterparty.verify(sanctions=Lists())
    with pytest.raises(ValueError, match="name the counterparty"):
        counterparty.verify(sanctions=Lists(), country="NO")
    with pytest.raises(ValueError, match="needs country"):
        counterparty.verify(sanctions=Lists(), company_number="923609016")


def test_only_malformed_identifiers_is_a_refused_input_not_an_empty_card(upstream):
    with pytest.raises(ValueError, match="not a valid LEI"):
        counterparty.verify(sanctions=Lists(), lei="7LTWFZYICNSX8D621K87")
    with pytest.raises(ValueError, match="not a VIES member state"):
        counterparty.verify(sanctions=Lists(), vat="US123456789")
    assert upstream.calls == [], "nothing was asked"


def test_a_malformed_lei_is_a_warning_on_the_card_when_something_else_was_given(upstream):
    upstream.on("POST", VIES, json=_vies())
    upstream.on("GET", registries.FR_SEARCH, body=(FIX / "fr_search_552032534.json").read_bytes())
    out = counterparty.verify(sanctions=Lists(), lei="7LTWFZYICNSX8D621K87", vat="FR27552032534")
    assert out["checks"]["lei"]["status"] == "invalid_input"
    assert ("lei_malformed", "attention") in [(w["code"], w["level"]) for w in out["warnings"]]
    assert out["verdict"] == "attention"


def test_the_card_passes_a_hub_safety_gate_with_its_register_numbers(upstream):
    """The reason company_number is the key: nine digits under `number` read as an SSN."""
    gate = pytest.importorskip("aimarket_hub.safety_gate")
    upstream.on("GET", f"{registries.BRREG}/923609016", body=(FIX / "brreg_923609016.json").read_bytes())
    card = counterparty.verify(sanctions=Lists(), company_number="923609016", country="NO")
    assert card["verdict"] == "confirmed" and card["entity"]["company_number"] == "923609016"
    g = gate.default_safety_gate()
    assert g.pre_invoke_check({"company_number": "923609016", "country": "NO"}).passed
    verdict = g.post_response_check(card)
    assert verdict.passed, (verdict.category, verdict.reason)
    assert g.post_response_check(registries.lookup("NO", number="923609016")).passed
