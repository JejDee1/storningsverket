"""Test isolation: never use a real aisstream.io key from the environment."""

import pytest


@pytest.fixture(autouse=True)
def _no_real_aisstream_key(monkeypatch):
    monkeypatch.delenv("AISSTREAM_API_KEY", raising=False)
    monkeypatch.delenv("STV_AISSTREAM_KEY", raising=False)
