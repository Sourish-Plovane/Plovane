"""Test-wide settings: no live network sources, and a throwaway Plovane folder instead of the person's own."""

from __future__ import annotations

import os
import tempfile


# Input: config
# Output: None
# Processing: Before any test: turn live sources off and point PLOVANE_HOME at a temporary folder, so tests never search the web or write to ~/.config/plovane.
# Changed by: Claude Code
# Date: 2026-12-16
def pytest_configure(config) -> None:
    os.environ["PLOVANE_LIVE"] = "0"
    os.environ["PLOVANE_HOME"] = tempfile.mkdtemp(prefix="plovane-test-home-")
    os.environ.pop("PLOVANE_LIBRARY_SERVICE", None)
    os.environ.pop("PLOVANE_PERSONAL_LIBRARY", None)
