"""AISHub client: bbox query, 1 req/min, credit, errors never leak the username."""

from __future__ import annotations

import time

import httpx

from storningsverket.ais.keyed import AISHUB_CREDIT, AISHUB_URL, fetch_aishub, forget_tokens
from storningsverket.config import load_settings


def _settings(tmp_path, monkeypatch, user="test-user-secret"):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("STV_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AISHUB_USERNAME", user)
    s = load_settings()
    s.ais.aishub = True
    s.coverage.enabled = True
    s.coverage.bbox = [[54.0, 10.0], [59.5, 14.5]]  # Kattegatt–Öresund–södra västkusten
    return s


def test_aishub_parses_mocked_ws(tmp_path, monkeypatch):
    forget_tokens()
    s = _settings(tmp_path, monkeypatch)
    calls = {"n": 0, "params": None}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        calls["params"] = dict(request.url.params)
        body = [
            {"ERROR": False},
            [
                {"MMSI": 265513000, "LATITUDE": 57.7, "LONGITUDE": 11.9, "NAME": "TESTBÅT",
                 "SOG": 8.0, "COG": 180, "HEADING": 181, "TYPE": 70, "CALLSIGN": "SABC", "NAVSTAT": 0},
                {"MMSI": 230001000, "LATITUDE": 80.0, "LONGITUDE": 20.0, "NAME": "UTANFÖR"},  # outside bbox/_in_radius
            ],
        ]
        return httpx.Response(200, json=body)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    rows = fetch_aishub(s, client=client, min_interval=0)
    assert len(rows) == 1 and rows[0]["source"] == "aishub" and rows[0]["name"] == "TESTBÅT"
    assert rows[0]["mmsi"] == "265513000"
    assert calls["params"]["username"] == "test-user-secret"
    assert calls["params"]["format"] == "1" and calls["params"]["output"] == "json"
    assert float(calls["params"]["latmin"]) == 54.0
    assert AISHUB_CREDIT.startswith("Data: AISHub")
    # second call within the minute is served from cache
    fetch_aishub(s, client=client, min_interval=61)
    assert calls["n"] == 1


def test_aishub_error_does_not_include_username(tmp_path, monkeypatch):
    forget_tokens()
    s = _settings(tmp_path, monkeypatch, user="super-secret-user")
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[{"ERROR": True, "ERROR_MESSAGE": "Unknown user super-secret-user"}])
    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        fetch_aishub(s, client=client, min_interval=0)
        raise AssertionError("should have failed")
    except RuntimeError as exc:
        msg = str(exc)
        assert "super-secret-user" not in msg
        assert "AISHub" in msg
