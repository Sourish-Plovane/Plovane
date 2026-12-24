"""
Input: frontend/whiteboard/tests/functions-view.test.js
Output: pytest pass/fail
Processing: Runs the node test for the last zoom level (functions-view.js): summaries, function and class cards, call arrows, grouping to 12, the per-file store.
Changed by: Claude
Date: 2026-12-22
"""
import shutil
import subprocess
from pathlib import Path

import pytest

TEST = Path(__file__).resolve().parents[3] / "frontend" / "whiteboard" / "tests" / "functions-view.test.js"


# Input: none
# Output: None
# Processing: Run functions-view.test.js with node and fail on a non-zero exit.
# Changed by: Claude
# Date: 2026-12-22
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_functions_view_js():
    done = subprocess.run(["node", str(TEST)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr + done.stdout
