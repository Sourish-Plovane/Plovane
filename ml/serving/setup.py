"""Get this machine ready to run the MCP server, then load it once.

    GITHUB_TOKEN=... python -m ml.serving.setup

1. Base encoder and trained cross-encoder (ml/training/setup_cross_encoder.py,
   which verifies both hashes and checks the model ranks correctly).
2. The library, ml/data/entries.jsonl. It is gitignored, so a fresh clone
   rebuilds it from the repositories and commits ml/data/sources.json pins.
3. Loads the engine, which computes and caches the library embeddings so the
   first real tool call is not the slow one.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from ml.config import DATA_DIR, ML_ROOT  # noqa: E402  (after the path insert)


# Input: none
# Output: None
# Processing: Rebuild ml/data/entries.jsonl from the sources in ml/data/sources.json, each at its pinned commit.
# Changed by: Claude Code
# Date: 2026-12-11
def rebuild_library() -> None:
    """GitHub, GitLab and Hugging Face sources alike (ml/ingest/library.py)."""
    from ml.ingest.library import rebuild

    report = rebuild(log=lambda line: print(f"    {line}"))
    print(f"OK  library           rebuilt {report['written']} entries")
    for problem in report["failed"]:
        print(f"    could not fetch {problem}")


# Input: none
# Output: int
# Processing: CLI entry point.
# Changed by: Sourish
# Date: 2026-10-18
def main() -> int:
    models = subprocess.run([sys.executable, str(ML_ROOT / "training" / "setup_cross_encoder.py")])
    if models.returncode != 0:
        return models.returncode
    if (DATA_DIR / "entries.jsonl").exists():
        print("OK  library           ml/data/entries.jsonl")
    else:
        rebuild_library()

    from ml.serving.engine import Engine

    engine = Engine.load()
    status = engine.status()
    print(f"OK  engine loaded in {status['load_seconds']}s on {status['device']}: "
          f"{status['library_entries']} entries, cross-encoder {status['cross_encoder']}")
    for note in status["notes"]:
        print(f"    {note}")
    print("Ready. Register it with:  claude mcp add plovane -- "
          f"{sys.executable} -m backend.mcp_server  (run from {ROOT})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
