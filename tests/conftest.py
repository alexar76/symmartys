"""A fake upstream: answers by (method, URL prefix), counts calls, never touches the network."""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest

FIX = Path(__file__).parent / "fixtures"


class Upstream:
    def __init__(self):
        self.routes: list[tuple[str, str, Callable[[str, Any], httpx.Response]]] = []
        self.calls: list[tuple[str, str]] = []
        self.drop = 0

    def on(self, method: str, prefix: str, status: int = 200, body: bytes | str | None = None,
           json: Any = None, headers: dict[str, str] | None = None):
        def handler(url, sent):
            req = httpx.Request(method, url)
            if json is not None:
                return httpx.Response(status, json=json, request=req, headers=headers)
            content = body.encode() if isinstance(body, str) else (body or b"")
            return httpx.Response(status, content=content, request=req, headers=headers)
        self.routes.insert(0, (method, prefix, handler))

    def handle(self, method: str, prefix: str, fn: Callable[[str, Any], httpx.Response]):
        self.routes.insert(0, (method, prefix, fn))

    def stream(self, method, url, headers=None, json=None, content=None, timeout=None,
               follow_redirects=False):
        url = str(url)
        self.calls.append((method, url))
        if self.drop:
            self.drop -= 1
            raise httpx.ConnectError("connection reset", request=httpx.Request(method, url))
        for m, prefix, fn in self.routes:
            if m == method and url.startswith(prefix):
                return contextlib.nullcontext(fn(url, json if json is not None else content))
        return contextlib.nullcontext(httpx.Response(404, request=httpx.Request(method, url)))


@pytest.fixture
def upstream(monkeypatch):
    up = Upstream()
    import symmartys.net as net

    monkeypatch.setattr(net.httpx, "stream", up.stream)
    monkeypatch.setattr(net.time, "sleep", lambda s: None)
    return up


@pytest.fixture(autouse=True)
def empty_caches():
    """Every test starts with nothing remembered (symmartys.cache)."""
    from symmartys import cache

    cache.clear_all()
    yield
    cache.clear_all()


def _answering_functions():
    """(owner, attribute, capability id) of everything that produces an answer a buyer receives."""
    from symmartys import (capture, counterparty, cve, eori, fx, lei, rdap, registries, sanctions, timers, timestamp,
                           vat, workdays)
    return (
        (vat, "check", "symmartys.vat.check@v1"), (lei, "lookup", "symmartys.lei.lookup@v1"),
        (fx.FxService, "rate", "symmartys.fx.rate@v1"),
        (sanctions.SanctionsService, "screen", "symmartys.sanctions.screen@v1"),
        (timestamp, "stamp", "symmartys.timestamp.stamp@v1"), (timestamp, "verify", "symmartys.timestamp.verify@v1"),
        (capture, "capture", "symmartys.web.capture@v1"), (rdap, "lookup", "symmartys.domain.rdap@v1"),
        (registries, "lookup", "symmartys.company.lookup@v1"), (counterparty, "verify", "symmartys.company.verify@v1"),
        (eori, "check", "symmartys.eori.check@v1"), (workdays, "check", "symmartys.calendar.check@v1"),
        (timers.TimerService, "set", "symmartys.timer.set@v1"), (timers.TimerService, "checkin", "symmartys.timer.checkin@v1"),
        (timers.TimerService, "cancel", "symmartys.timer.cancel@v1"), (timers.TimerService, "status", "symmartys.timer.status@v1"),
        (cve, "lookup", "vuln.cve.lookup@v1"),
    )


@pytest.fixture(autouse=True)
def answers_match_their_output_schema(monkeypatch):
    """Every answer any test gets has to satisfy the schema SYMMARTYS publishes for it (output_schemas.py)."""
    import functools

    import jsonschema

    from symmartys.output_schemas import OUTPUT_SCHEMAS

    def checked(fn, capability):
        @functools.wraps(fn)
        def call(*args, **kwargs):
            answer = fn(*args, **kwargs)
            jsonschema.validate(answer, OUTPUT_SCHEMAS[capability])
            return answer
        return call

    for owner, name, capability in _answering_functions():
        monkeypatch.setattr(owner, name, checked(getattr(owner, name), capability))
