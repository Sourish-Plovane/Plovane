"""
Input: frontend/whiteboard/tests/nested-view.test.js
Output: pytest pass/fail
Processing: Runs the node test for zooming into /nested groups (nested-view.js): cached per path, off when the setting is off, 404/400 handled (skipped when node is missing).
Changed by: Claude Code
Date: 2026-12-21
"""
import shutil
import subprocess
from pathlib import Path

import pytest

TEST = Path(__file__).resolve().parents[3] / "frontend" / "whiteboard" / "tests" / "nested-view.test.js"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_nested_view_js():
    done = subprocess.run(["node", str(TEST)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr + done.stdout
