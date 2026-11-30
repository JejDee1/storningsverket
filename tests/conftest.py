"""Test isolation.

- Never use a real aisstream.io key from the environment.
- The launcher test sets STV_CONFIG / STV_DATA_DIR in os.environ; clear them so
  later tests use their own temporary directory.
"""

import pytest


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch):
    for name in ("AISSTREAM_API_KEY", "STV_AISSTREAM_KEY", "STV_CONFIG", "STV_DATA_DIR", "STV_KEYS_FILE",
                 "BARENTSWATCH_CLIENT_ID", "BARENTSWATCH_CLIENT_SECRET", "AISHUB_USERNAME"):
        monkeypatch.delenv(name, raising=False)
    from storningsverket import keystore

    keystore.clear_cache()
    yield
    keystore.clear_cache()
