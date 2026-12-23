"""Whiteboard tests never touch the person's real API keys: the secret store is a temporary file store."""

from __future__ import annotations

import pytest


# Input: tmp_path_factory (pytest.TempPathFactory), monkeypatch (pytest.MonkeyPatch)
# Output: None
# Processing: Before each test: the secret store uses a fresh temporary file (never the keychain), the old keys.json path points into it too, and nothing is cached from another test.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
@pytest.fixture(autouse=True)
def private_secret_store(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.whiteboard import llm_agent, secret_store

    folder = tmp_path_factory.mktemp("secrets")
    monkeypatch.setenv("PLOVANE_SECRET_BACKEND", "file")
    monkeypatch.setenv("PLOVANE_SECRET_DIR", str(folder))
    monkeypatch.delenv("PLOVANE_KEYCHAIN", raising=False)
    monkeypatch.setattr(llm_agent, "KEYS_PATH", folder / "legacy-keys.json")
    secret_store.forget_cache()
    yield
    secret_store.forget_cache()
