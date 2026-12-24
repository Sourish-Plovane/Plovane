"""
Input: frontend/whiteboard/tests/issue-94.browser.js, PLOVANE_BROWSER_TESTS=1
Output: pytest pass/fail
Processing: Runs the Chrome tests for the bugs of issue #94, each on its own server and throwaway project. They take a few minutes, so they run only when PLOVANE_BROWSER_TESTS=1 is set, and are skipped without node, Chrome or Playwright.
Changed by: Claude Code
Date: 2026-12-23
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TEST = Path(__file__).resolve().parents[3] / "frontend" / "whiteboard" / "tests" / "issue-94.browser.js"


@pytest.mark.skipif(os.environ.get("PLOVANE_BROWSER_TESTS") != "1", reason="set PLOVANE_BROWSER_TESTS=1 to run them")
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_issue_94_browser():
    env = {"PLOVANE_PYTHON": sys.executable, **os.environ}
    done = subprocess.run(["node", str(TEST)], capture_output=True, text=True, timeout=1200, env=env)
    if "SKIP:" in done.stdout:
        pytest.skip(done.stdout.strip())
    assert done.returncode == 0, "\n".join(line for line in done.stdout.splitlines() if not line.startswith("PASS")) + done.stderr
