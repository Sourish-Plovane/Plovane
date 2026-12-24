"""
Input: frontend/whiteboard/tests/layout.test.js
Output: pytest pass/fail
Processing: Runs the node test for the whiteboard's layered card layout (layout.js: layers by import direction, fewer crossings, deterministic, cycles) (skipped when node is missing).
Changed by: Claude Code
Date: 2026-12-21
"""
import shutil
import subprocess
from pathlib import Path

import pytest

TEST = Path(__file__).resolve().parents[3] / "frontend" / "whiteboard" / "tests" / "layout.test.js"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_layout_js():
    done = subprocess.run(["node", str(TEST)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr + done.stdout
