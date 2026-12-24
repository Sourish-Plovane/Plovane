"""Run a helper's code against its test cases, whatever wrote it: the reference, or the library.

Each check runs in its own process with a time limit, in a fresh temporary folder, so library code
cannot touch the project or hang the benchmark. A check passes only when every case gives the expected
answer as JSON (so a Python tuple equals a JavaScript array, and None equals null).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

TIMEOUT = 15
"""Seconds one check may take."""

_PY_HARNESS = r'''
import json, runpy, sys
cases = json.loads(sys.argv[2])
space = runpy.run_path(sys.argv[1])
fn = space.get(sys.argv[3])
if not callable(fn):
    print(json.dumps({"ok": False, "why": "no function " + sys.argv[3]})); sys.exit(0)
for args, want in cases:
    try:
        got = json.loads(json.dumps(fn(*args), default=list))
    except Exception as exc:
        print(json.dumps({"ok": False, "why": f"{type(exc).__name__}: {exc}"[:200]})); sys.exit(0)
    if got != want:
        print(json.dumps({"ok": False, "why": f"{args!r} gave {got!r}, want {want!r}"[:200]})); sys.exit(0)
print(json.dumps({"ok": True}))
'''

_JS_HARNESS = '''
;(async () => {
  const cases = %(cases)s, name = %(name)s;
  let fn;
  try { fn = eval(name); } catch (e) { fn = undefined; }
  if (typeof fn !== 'function') { console.log(JSON.stringify({ ok: false, why: 'no function ' + name })); return; }
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b) || (typeof a === 'number' && a === b);
  const norm = v => v === undefined ? null : JSON.parse(JSON.stringify(v ?? null));
  for (const [args, want] of cases) {
    let got;
    try { got = norm(await fn(...args)); } catch (e) { console.log(JSON.stringify({ ok: false, why: String(e).slice(0, 200) })); return; }
    if (!same(got, want) && !(typeof want === 'object' && JSON.stringify(sortKeys(got)) === JSON.stringify(sortKeys(want)))) {
      console.log(JSON.stringify({ ok: false, why: JSON.stringify(args) + ' gave ' + JSON.stringify(got) + ', want ' + JSON.stringify(want) }));
      return;
    }
  }
  console.log(JSON.stringify({ ok: true }));
  function sortKeys(v) { if (Array.isArray(v)) return v.map(sortKeys); if (v && typeof v === 'object') return Object.fromEntries(Object.keys(v).sort().map(k => [k, sortKeys(v[k])])); return v; }
})();
'''


# Input: code (str), name (str), language (str), cases (sequence of (args, expected))
# Output: dict[str, Any]
# Processing: Run the code and call `name` with each case's arguments; {"ok": bool, "why": str}.
# Changed by: Claude Code
# Date: 2026-12-21
def check(code: str, name: str, language: str, cases) -> dict[str, Any]:
    plain = [[list(args), want] for args, want in cases]
    env = {k: v for k, v in os.environ.items() if not k.endswith(("_API_KEY", "_TOKEN"))}
    with tempfile.TemporaryDirectory(prefix="plovane-verify-") as folder:
        root = Path(folder)
        if language == "python":
            src = root / "helper.py"
            src.write_text(code)
            (root / "harness.py").write_text(_PY_HARNESS)
            cmd = [sys.executable, "-I", str(root / "harness.py"), str(src), json.dumps(plain), name]
            return _run(cmd, root, env)
        # JavaScript or TypeScript: an ES module first (library code often uses export/import), then CommonJS.
        body = code.replace("export default ", "").replace("export ", "")
        harness = _JS_HARNESS % {"cases": json.dumps(plain), "name": json.dumps(name)}
        suffixes = (".mts", ".cts") if language == "typescript" else (".mjs", ".cjs")
        result: dict[str, Any] = {"ok": False, "why": "not run"}
        for suffix in suffixes:
            src = root / f"helper{suffix}"
            src.write_text(body + "\n" + harness)
            result = _run(["node", "--no-warnings", str(src)], root, env)
            if result["ok"] or "SyntaxError" not in result.get("why", "") and "require is not defined" not in result.get("why", ""):
                return result
        return result


# Input: cmd (list[str]), cwd (Path), env (dict)
# Output: dict[str, Any]
# Processing: Run one check process and read its one-line JSON verdict.
# Changed by: Claude Code
# Date: 2026-12-21
def _run(cmd: list[str], cwd: Path, env: dict) -> dict[str, Any]:
    try:
        done = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return {"ok": False, "why": "timed out"}
    lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
    if not lines:
        return {"ok": False, "why": (done.stderr.strip().splitlines() or ["no output"])[-1][:200]}
    try:
        return json.loads(lines[-1])
    except json.JSONDecodeError:
        return {"ok": False, "why": "unreadable verdict"}
