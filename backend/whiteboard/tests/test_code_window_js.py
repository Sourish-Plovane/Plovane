"""
Input: frontend/whiteboard/tests/code-window.test.js
Output: pytest pass/fail
Processing: Runs the node test for the code reader's windowing (rows, folds, the row at a scroll position, colour state
  carried over lines above the window; skipped when node is missing).
Changed by: Claude Code
Date: 2026-12-22
"""
import shutil
import subprocess
from pathlib import Path

import pytest

TEST = Path(__file__).resolve().parents[3] / "frontend" / "whiteboard" / "tests" / "code-window.test.js"


# Input: none
# Output: None
# Processing: Run the node test and fail with its output when it fails.
# Changed by: Claude Code
# Date: 2026-12-22
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_code_window_js():
    done = subprocess.run(["node", str(TEST)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr + done.stdout
