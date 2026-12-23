"""How long source files are in real projects: the target for the generator's ``realistic`` profile.

The default profile writes every file short (all under 80 lines), which real code bases are not. This module
measures line counts of .py/.js/.ts files in real, locally installed open-source projects and records the
percentiles, so the realistic profile can be checked against them (``ml/tests/test_project_bench.py``).

Measured on 2026-12-21 (``python -m ml.evaluation.project_bench.sizes`` re-measures):

- Python libraries in site-packages: requests, flask, click, werkzeug, jinja2, urllib3 (167 files);
- this repository's own backend/ (Python, tests included) and frontend/ (JavaScript, vendored code excluded);
- npm packages under frontend/desktop/node_modules (got's dependencies: semver, debug, fs-extra, keyv, yauzl,
  http2-wrapper, ...; 101 files). The react / react-dom packages in node_modules are left out: they ship only
  bundled builds, not the files people write.

A file counts when it has at least 3 lines (empty package markers are left out on both sides). Type declaration
files (.d.ts), minified files and nested node_modules are left out. Nothing here is tuned to Plovane: the
numbers are what these projects are.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

MIN_FILE_LINES = 3
"""Files shorter than this (package markers) are not counted, in real projects or generated ones."""

MEASURED_PERCENTILES = {10: 24, 25: 79, 50: 172, 75: 385, 90: 684, 95: 1034, 99: 1549}
"""Line-count percentiles of all measured files pooled (see the module docstring), nearest-rank."""

MEASURED_FILES = 462
"""How many files the percentiles above come from."""

SITE_PACKAGES = "/opt/miniconda3/lib/python3.11/site-packages"
PY_LIBRARIES = ("requests", "flask", "click", "werkzeug", "jinja2", "urllib3")
NPM_PACKAGES = ("got", "semver", "debug", "fs-extra", "global-agent", "roarr", "keyv", "http2-wrapper", "yauzl",
                "extract-zip", "cacheable-request", "@electron/get", "graceful-fs", "normalize-url",
                "serialize-error", "matcher", "sumchecker", "define-properties", "jsonfile", "http-cache-semantics",
                "responselike", "p-cancelable", "quick-lru")
SKIP = ("__pycache__", "/.venv", "/node_modules/", "/vendor/", ".min.", ".d.ts", "/dist/browser")


# Input: values (list[int]), q (float)
# Output: int
# Processing: Nearest-rank percentile of a list of numbers.
# Changed by: Claude
# Date: 2026-12-21
def percentile(values: list[int], q: float) -> int:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q / 100 * (len(ordered) - 1))))]


# Input: text (str)
# Output: int
# Processing: Number of lines in a file's text.
# Changed by: Claude
# Date: 2026-12-21
def line_count(text: str) -> int:
    return len(text.splitlines())


# Input: root (Path), extensions (tuple[str, ...])
# Output: list[int]
# Processing: Line counts of the source files under a folder, leaving out generated, vendored and empty files.
# Changed by: Claude
# Date: 2026-12-21
def count_lines(root: Path, extensions: tuple[str, ...]) -> list[int]:
    counts = []
    for path in sorted(root.rglob("*")):
        inside = "/" + str(path.relative_to(root))
        if not path.is_file() or not path.name.endswith(extensions) or any(s in inside for s in SKIP):
            continue
        if "/test" in inside and "node_modules" in str(root):
            continue  # npm packages: the published code only
        lines = line_count(path.read_text(errors="ignore"))
        if lines >= MIN_FILE_LINES:
            counts.append(lines)
    return counts


# Input: repo (Path)
# Output: dict[str, list[int]]
# Processing: Line counts per measured project (Python libraries, this repo's backend and frontend, npm packages).
# Changed by: Claude
# Date: 2026-12-21
def measure(repo: Path) -> dict[str, list[int]]:
    found: dict[str, list[int]] = {}
    for name in PY_LIBRARIES:
        if (Path(SITE_PACKAGES) / name).exists():
            found[f"py:{name}"] = count_lines(Path(SITE_PACKAGES) / name, (".py",))
    if (repo / "backend").exists():
        found["py:plovane-backend"] = count_lines(repo / "backend", (".py",))
    if (repo / "frontend").exists():
        found["js:plovane-frontend"] = count_lines(repo / "frontend", (".js", ".ts", ".mjs"))
    modules = repo / "frontend/desktop/node_modules"
    for name in NPM_PACKAGES:
        if (modules / name).exists():
            found[f"npm:{name}"] = count_lines(modules / name, (".js", ".ts", ".mjs", ".cjs"))
    return {k: v for k, v in found.items() if v}


# Input: counts (list[int])
# Output: dict[int, int]
# Processing: The percentiles this module records, for a list of line counts.
# Changed by: Claude
# Date: 2026-12-21
def profile(counts: list[int]) -> dict[int, int]:
    return {q: percentile(counts, q) for q in MEASURED_PERCENTILES}


if __name__ == "__main__":
    measured = measure(Path(os.environ.get("PLOVANE_REPO", Path(__file__).resolve().parents[3])))
    pooled = [n for counts in measured.values() for n in counts]
    for name, counts in measured.items():
        print(f"{name:28s} files={len(counts):4d} median={percentile(counts, 50):5d} max={max(counts)}")
    print(json.dumps({"files": len(pooled), "percentiles": profile(pooled)}))
