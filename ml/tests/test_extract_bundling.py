"""Extraction of typed TypeScript, doc-comment examples, relative imports and same-file bundling."""

from ml.ingest.extract import extract


DEBOUNCE = '''export interface DebounceOptions {
  /** Cancel with this. */
  signal?: AbortSignal;
  edges?: Array<'leading' | 'trailing'>;
}

/**
 * Debounce a function.
 * @example
 * function noArgFunc() {
 *   return 1;
 * }
 */
export function debounce<F extends (...args: any[]) => void>(
  func: F,
  ms: number,
  { signal, edges }: DebounceOptions = {}
): (...args: Parameters<F>) => void {
  let timer: ReturnType<typeof setTimeout> | null = null;
  signal?.addEventListener('abort', () => timer && clearTimeout(timer), { once: true });
  return (...args: Parameters<F>) => {
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => func(...args), ms);
  };
}
'''


# Input: none
# Output: None
# Processing: Check a generic, typed TypeScript function is found and a doc-comment example is not.
# Changed by: Claude Code
# Date: 2026-12-15
def test_typed_typescript_found_and_doc_examples_ignored():
    names = [u.name for u in extract(DEBOUNCE, "src/debounce.ts")]
    assert names == ["debounce"]


# Input: none
# Output: None
# Processing: Check bundling brings the file's own interface along and leaves nothing unresolved.
# Changed by: Claude Code
# Date: 2026-12-15
def test_bundling_brings_the_interface():
    plain = extract(DEBOUNCE, "src/debounce.ts")[0]
    assert plain.unresolved_names == ("DebounceOptions",)
    bundled = extract(DEBOUNCE, "src/debounce.ts", bundle=True)[0]
    assert bundled.unresolved_names == () and bundled.code.startswith("export interface DebounceOptions")


# Input: none
# Output: None
# Processing: Check a relative import is not satisfiable and blocks the unit, in TypeScript and Python.
# Changed by: Claude Code
# Date: 2026-12-15
def test_relative_imports_stay_unresolved():
    ts = "import { words } from './words';\n\n/** Kebab. */\nexport function kebab(s: string): string {\n  return words(s).join('-');\n}\n"
    assert extract(ts, "src/kebab.ts", bundle=True)[0].unresolved_names == ("words",)
    py = "from ._legacy import helper\n\n\ndef run(x):\n    \"\"\"Run.\"\"\"\n    return helper(x)\n"
    unit = extract(py, "pkg/run.py", bundle=True)[0]
    assert unit.unresolved_names == ("helper",) and unit.required_imports == ()


# Input: none
# Output: None
# Processing: Check a Python helper gets its module constant and sibling bundled, in file order.
# Changed by: Claude Code
# Date: 2026-12-15
def test_python_bundles_constants_and_siblings():
    src = ("import re\n\nDASH = re.compile(r'-+')\n\n\ndef _clean(s):\n    return s.strip().lower()\n\n\n"
           "def slug(text):\n    \"\"\"Slug.\"\"\"\n    return DASH.sub('-', _clean(text).replace(' ', '-'))\n")
    unit = extract(src, "slug.py", bundle=True)[0]
    assert unit.name == "slug" and unit.unresolved_names == ()
    assert unit.code.index("DASH =") < unit.code.index("def _clean") < unit.code.index("def slug")
    assert unit.required_imports == ("import re",)
