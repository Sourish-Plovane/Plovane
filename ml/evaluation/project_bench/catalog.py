"""General-purpose helpers a real project needs, each with a reference version and tests.

Every helper here is something people ask coding agents for again and again. Each one carries:

- ``query``: how a person would ask for it (what the agent sends to search_helpers);
- ``python`` and ``javascript``: a plain reference version, what an agent writing it by hand would produce;
  TypeScript is the JavaScript version with types added (:func:`typescript`);
- ``cases``: calls and the answers they must give, in JSON so one set checks every language.

The cases are the judge of reuse: library code only counts as a reuse when it passes them as it is
(:mod:`ml.evaluation.project_bench.verify`). Nobody picks which search result was "right".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Helper:
    """One helper need: how it is asked for, how it is written by hand, and how it is checked."""

    key: str
    query: str
    py_name: str
    js_name: str
    python: str
    javascript: str
    cases: tuple[tuple[tuple[Any, ...], Any], ...]
    uses: tuple[str, ...] = field(default_factory=tuple)
    """Field kinds that make a project need this helper (see generator.FIELD_KINDS); empty = any project."""


# Input: name (str), py (str), js (str)
# Output: tuple[str, str]
# Processing: Strip the shared indentation of two code snippets.
# Changed by: Claude Code
# Date: 2026-12-21
def _code(py: str, js: str) -> tuple[str, str]:
    import textwrap

    return textwrap.dedent(py).strip() + "\n", textwrap.dedent(js).strip() + "\n"


# Input: key, query, names (tuple[str, str]), py, js, cases, uses
# Output: Helper
# Processing: Build one catalogue entry.
# Changed by: Claude Code
# Date: 2026-12-21
def _h(key: str, query: str, names: tuple[str, str], py: str, js: str, cases: list, uses: tuple[str, ...] = ()) -> Helper:
    p, j = _code(py, js)
    return Helper(key, query, names[0], names[1], p, j, tuple((tuple(a), b) for a, b in cases), uses)


HELPERS: tuple[Helper, ...] = (
    _h("slugify", "turn a title into a URL slug", ("slugify", "slugify"), r'''
        import re
        import unicodedata

        def slugify(text):
            text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
            text = re.sub(r"[^\w\s-]", "", text).strip().lower()
            return re.sub(r"[-\s_]+", "-", text).strip("-")
        ''', r'''
        function slugify(text) {
          return String(text).normalize('NFKD').replace(/[\u0300-\u036f]/g, '')
            .replace(/[^\w\s-]/g, '').trim().toLowerCase().replace(/[-\s_]+/g, '-').replace(/^-+|-+$/g, '');
        }
        ''', [(("Hello World!",), "hello-world"), (("  Crème brûlée  recipe ",), "creme-brulee-recipe"),
              (("a--b__c",), "a-b-c")], ("title",)),
    _h("chunk", "split a list into chunks of size n", ("chunk", "chunk"), '''
        def chunk(items, size):
            return [items[i:i + size] for i in range(0, len(items), size)]
        ''', '''
        function chunk(items, size) {
          const out = [];
          for (let i = 0; i < items.length; i += size) out.push(items.slice(i, i + size));
          return out;
        }
        ''', [(([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]]), (([], 3), []), (([1, 2], 5), [[1, 2]])]),
    _h("deep_merge", "deep merge two nested dictionaries", ("deep_merge", "deepMerge"), '''
        def deep_merge(base, override):
            result = dict(base)
            for key, value in override.items():
                if isinstance(value, dict) and isinstance(result.get(key), dict):
                    result[key] = deep_merge(result[key], value)
                else:
                    result[key] = value
            return result
        ''', '''
        function deepMerge(base, override) {
          const result = { ...base };
          for (const [key, value] of Object.entries(override)) {
            const isObj = v => v && typeof v === 'object' && !Array.isArray(v);
            result[key] = isObj(value) && isObj(result[key]) ? deepMerge(result[key], value) : value;
          }
          return result;
        }
        ''', [(({"a": 1, "b": {"c": 2, "d": 3}}, {"b": {"c": 9}, "e": 5}), {"a": 1, "b": {"c": 9, "d": 3}, "e": 5}),
              (({"a": [1]}, {"a": [2]}), {"a": [2]})]),
    _h("human_size", "format a byte count as a human readable size like 1.5 MB", ("human_size", "humanSize"), '''
        def human_size(num_bytes):
            units = ["B", "KB", "MB", "GB", "TB"]
            size = float(num_bytes)
            for unit in units:
                if size < 1024 or unit == units[-1]:
                    return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
                size /= 1024
        ''', '''
        function humanSize(numBytes) {
          const units = ['B', 'KB', 'MB', 'GB', 'TB'];
          let size = Number(numBytes);
          for (const unit of units) {
            if (size < 1024 || unit === units[units.length - 1]) return unit === 'B' ? `${Math.trunc(size)} B` : `${size.toFixed(1)} ${unit}`;
            size /= 1024;
          }
        }
        ''', [((512,), "512 B"), ((1536,), "1.5 KB"), ((1572864,), "1.5 MB")], ("size",)),
    _h("levenshtein", "compute the Levenshtein edit distance between two strings", ("levenshtein", "levenshtein"), '''
        def levenshtein(a, b):
            prev = list(range(len(b) + 1))
            for i, ca in enumerate(a, 1):
                cur = [i]
                for j, cb in enumerate(b, 1):
                    cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
                prev = cur
            return prev[-1]
        ''', '''
        function levenshtein(a, b) {
          let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
          for (let i = 1; i <= a.length; i++) {
            const cur = [i];
            for (let j = 1; j <= b.length; j++) cur.push(Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)));
            prev = cur;
          }
          return prev[b.length];
        }
        ''', [(("kitten", "sitting"), 3), (("", "abc"), 3), (("same", "same"), 0)], ("name",)),
    _h("is_valid_email", "check whether a string is a valid email address", ("is_valid_email", "isValidEmail"), r'''
        import re

        EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

        def is_valid_email(value):
            return bool(EMAIL.match(value or ""))
        ''', r'''
        function isValidEmail(value) {
          return /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/.test(String(value || ''));
        }
        ''', [(("ada@example.com",), True), (("not-an-email",), False), (("a@b",), False), (("x.y+z@mail.co.uk",), True)],
       ("email",)),
    _h("camel_to_snake", "convert a camelCase string to snake_case", ("camel_to_snake", "camelToSnake"), r'''
        import re

        def camel_to_snake(name):
            name = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
            return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()
        ''', r'''
        function camelToSnake(name) {
          return name.replace(/(.)([A-Z][a-z]+)/g, '$1_$2').replace(/([a-z0-9])([A-Z])/g, '$1_$2').toLowerCase();
        }
        ''', [(("camelCaseString",), "camel_case_string"), (("HTTPServerError",), "http_server_error"), (("plain",), "plain")]),
    _h("snake_to_camel", "convert a snake_case string to camelCase", ("snake_to_camel", "snakeToCamel"), '''
        def snake_to_camel(name):
            head, *rest = name.split("_")
            return head + "".join(part.title() for part in rest)
        ''', '''
        function snakeToCamel(name) {
          return name.replace(/_([a-z0-9])/g, (_, c) => c.toUpperCase());
        }
        ''', [(("snake_case_string",), "snakeCaseString"), (("plain",), "plain")]),
    _h("truncate", "truncate a string to a maximum length and add an ellipsis", ("truncate", "truncate"), '''
        def truncate(text, limit, suffix="..."):
            if len(text) <= limit:
                return text
            return text[: max(0, limit - len(suffix))].rstrip() + suffix
        ''', '''
        function truncate(text, limit, suffix = '...') {
          if (text.length <= limit) return text;
          return text.slice(0, Math.max(0, limit - suffix.length)).trimEnd() + suffix;
        }
        ''', [(("Hello world", 20), "Hello world"), (("Hello wonderful world", 12), "Hello won...")], ("text",)),
    _h("unique", "remove duplicates from a list while keeping the order", ("unique", "unique"), '''
        def unique(items):
            seen = set()
            out = []
            for item in items:
                if item not in seen:
                    seen.add(item)
                    out.append(item)
            return out
        ''', '''
        function unique(items) {
          return [...new Set(items)];
        }
        ''', [(([3, 1, 3, 2, 1],), [3, 1, 2]), (([],), [])], ("tags",)),
    _h("group_by", "group a list of records by the value of a key", ("group_by", "groupBy"), '''
        def group_by(items, key):
            groups = {}
            for item in items:
                groups.setdefault(item[key], []).append(item)
            return groups
        ''', '''
        function groupBy(items, key) {
          const groups = {};
          for (const item of items) (groups[item[key]] ||= []).push(item);
          return groups;
        }
        ''', [(([{"t": "a", "v": 1}, {"t": "b", "v": 2}, {"t": "a", "v": 3}], "t"),
               {"a": [{"t": "a", "v": 1}, {"t": "a", "v": 3}], "b": [{"t": "b", "v": 2}]})], ("status",)),
    _h("pick", "pick only some keys from a dictionary", ("pick", "pick"), '''
        def pick(record, keys):
            return {key: record[key] for key in keys if key in record}
        ''', '''
        function pick(record, keys) {
          return Object.fromEntries(keys.filter(k => k in record).map(k => [k, record[k]]));
        }
        ''', [(({"a": 1, "b": 2, "c": 3}, ["a", "c", "z"]), {"a": 1, "c": 3})]),
    _h("omit", "remove some keys from a dictionary", ("omit", "omit"), '''
        def omit(record, keys):
            drop = set(keys)
            return {key: value for key, value in record.items() if key not in drop}
        ''', '''
        function omit(record, keys) {
          return Object.fromEntries(Object.entries(record).filter(([k]) => !keys.includes(k)));
        }
        ''', [(({"a": 1, "b": 2, "password": 3}, ["password"]), {"a": 1, "b": 2})], ("password",)),
    _h("clamp", "clamp a number between a minimum and a maximum", ("clamp", "clamp"), '''
        def clamp(value, low, high):
            return max(low, min(high, value))
        ''', '''
        function clamp(value, low, high) {
          return Math.max(low, Math.min(high, value));
        }
        ''', [((5, 0, 10), 5), ((-3, 0, 10), 0), ((42, 0, 10), 10)], ("rating",)),
    _h("parse_duration", "parse a duration string like 1h30m into seconds", ("parse_duration", "parseDuration"), r'''
        import re

        def parse_duration(text):
            units = {"d": 86400, "h": 3600, "m": 60, "s": 1}
            parts = re.findall(r"(\d+)\s*([dhms])", text.lower())
            if not parts:
                raise ValueError(f"bad duration: {text!r}")
            return sum(int(n) * units[u] for n, u in parts)
        ''', r'''
        function parseDuration(text) {
          const units = { d: 86400, h: 3600, m: 60, s: 1 };
          const parts = [...String(text).toLowerCase().matchAll(/(\d+)\s*([dhms])/g)];
          if (!parts.length) throw new Error(`bad duration: ${text}`);
          return parts.reduce((sum, [, n, u]) => sum + Number(n) * units[u], 0);
        }
        ''', [(("1h30m",), 5400), (("2d",), 172800), (("45s",), 45)], ("duration",)),
    _h("format_duration", "format a number of seconds as a duration like 1h 5m", ("format_duration", "formatDuration"), '''
        def format_duration(seconds):
            seconds = int(seconds)
            parts = []
            for label, size in (("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
                count, seconds = divmod(seconds, size)
                if count:
                    parts.append(f"{count}{label}")
            return " ".join(parts) or "0s"
        ''', '''
        function formatDuration(seconds) {
          let rest = Math.trunc(seconds);
          const parts = [];
          for (const [label, size] of [['d', 86400], ['h', 3600], ['m', 60], ['s', 1]]) {
            const count = Math.floor(rest / size);
            rest -= count * size;
            if (count) parts.push(`${count}${label}`);
          }
          return parts.join(' ') || '0s';
        }
        ''', [((3900,), "1h 5m"), ((0,), "0s"), ((90061,), "1d 1h 1m 1s")], ("duration",)),
    _h("median", "compute the median of a list of numbers", ("median", "median"), '''
        def median(values):
            ordered = sorted(values)
            n = len(ordered)
            if n == 0:
                raise ValueError("median of empty list")
            mid = n // 2
            return ordered[mid] if n % 2 else (ordered[mid - 1] + ordered[mid]) / 2
        ''', '''
        function median(values) {
          const s = [...values].sort((a, b) => a - b);
          if (!s.length) throw new Error('median of empty list');
          const mid = Math.floor(s.length / 2);
          return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
        }
        ''', [(([3, 1, 2],), 2), (([4, 1, 3, 2],), 2.5)], ("price", "rating")),
    _h("luhn", "validate a credit card number with the Luhn checksum", ("luhn_valid", "luhnValid"), '''
        def luhn_valid(number):
            digits = [int(c) for c in str(number) if c.isdigit()]
            if len(digits) < 2:
                return False
            total = 0
            for i, d in enumerate(reversed(digits)):
                if i % 2:
                    d *= 2
                    if d > 9:
                        d -= 9
                total += d
            return total % 10 == 0
        ''', '''
        function luhnValid(number) {
          const digits = String(number).replace(/\\D/g, '').split('').map(Number);
          if (digits.length < 2) return false;
          let total = 0;
          digits.reverse().forEach((d, i) => { if (i % 2) { d *= 2; if (d > 9) d -= 9; } total += d; });
          return total % 10 === 0;
        }
        ''', [(("4539 1488 0343 6467",), True), (("1234 5678 9012 3456",), False)], ("card",)),
    _h("hex_to_rgb", "convert a hex color code to an RGB tuple", ("hex_to_rgb", "hexToRgb"), '''
        def hex_to_rgb(value):
            value = value.lstrip("#")
            if len(value) == 3:
                value = "".join(c * 2 for c in value)
            return [int(value[i:i + 2], 16) for i in (0, 2, 4)]
        ''', '''
        function hexToRgb(value) {
          let v = value.replace(/^#/, '');
          if (v.length === 3) v = v.split('').map(c => c + c).join('');
          return [0, 2, 4].map(i => parseInt(v.slice(i, i + 2), 16));
        }
        ''', [(("#ff8800",), [255, 136, 0]), (("#fff",), [255, 255, 255])], ("color",)),
    _h("escape_html", "escape HTML special characters in a string", ("escape_html", "escapeHtml"), '''
        def escape_html(text):
            table = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}
            return "".join(table.get(c, c) for c in text)
        ''', '''
        function escapeHtml(text) {
          const table = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
          return String(text).replace(/[&<>"']/g, c => table[c]);
        }
        ''', [(('<a href="x">Tom & Jerry\'s</a>',), "&lt;a href=&quot;x&quot;&gt;Tom &amp; Jerry&#39;s&lt;/a&gt;")], ("text",)),
    _h("strip_tags", "strip HTML tags from a string", ("strip_tags", "stripTags"), r'''
        import re

        def strip_tags(html):
            return re.sub(r"<[^>]+>", "", html)
        ''', r'''
        function stripTags(html) {
          return String(html).replace(/<[^>]+>/g, '');
        }
        ''', [(("<p>Hello <b>world</b></p>",), "Hello world")], ("text",)),
    _h("deep_get", "get a value from a nested dictionary by a dotted path like a.b.c", ("deep_get", "deepGet"), '''
        def deep_get(data, path, default=None):
            current = data
            for part in path.split("."):
                if isinstance(current, dict) and part in current:
                    current = current[part]
                elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
                    current = current[int(part)]
                else:
                    return default
            return current
        ''', '''
        function deepGet(data, path, fallback = null) {
          let current = data;
          for (const part of path.split('.')) {
            if (current != null && typeof current === 'object' && part in current) current = current[part];
            else return fallback;
          }
          return current;
        }
        ''', [(({"a": {"b": {"c": 7}}}, "a.b.c"), 7), (({"a": {}}, "a.x.y"), None), (({"a": [5, 6]}, "a.1"), 6)]),
    _h("flatten_dict", "flatten a nested dictionary into dotted keys", ("flatten_dict", "flattenDict"), '''
        def flatten_dict(data, prefix=""):
            out = {}
            for key, value in data.items():
                full = f"{prefix}.{key}" if prefix else key
                if isinstance(value, dict) and value:
                    out.update(flatten_dict(value, full))
                else:
                    out[full] = value
            return out
        ''', '''
        function flattenDict(data, prefix = '') {
          const out = {};
          for (const [key, value] of Object.entries(data)) {
            const full = prefix ? `${prefix}.${key}` : key;
            if (value && typeof value === 'object' && !Array.isArray(value) && Object.keys(value).length) Object.assign(out, flattenDict(value, full));
            else out[full] = value;
          }
          return out;
        }
        ''', [(({"a": 1, "b": {"c": 2, "d": {"e": 3}}},), {"a": 1, "b.c": 2, "b.d.e": 3})]),
    _h("parse_query", "parse a URL query string into a dictionary", ("parse_query", "parseQuery"), '''
        from urllib.parse import parse_qsl

        def parse_query(query):
            return dict(parse_qsl(query.lstrip("?"), keep_blank_values=True))
        ''', '''
        function parseQuery(query) {
          return Object.fromEntries(new URLSearchParams(String(query).replace(/^\\?/, '')));
        }
        ''', [(("?page=2&q=red%20shoes&empty=",), {"page": "2", "q": "red shoes", "empty": ""})]),
    _h("build_query", "build a URL query string from a dictionary", ("build_query", "buildQuery"), '''
        from urllib.parse import urlencode

        def build_query(params):
            return urlencode({k: v for k, v in params.items() if v is not None})
        ''', '''
        function buildQuery(params) {
          return new URLSearchParams(Object.entries(params).filter(([, v]) => v != null)).toString();
        }
        ''', [(({"page": 2, "q": "red", "skip": None},), "page=2&q=red")]),
    _h("semver_compare", "compare two semantic version strings", ("compare_versions", "compareVersions"), '''
        def compare_versions(a, b):
            pa = [int(x) for x in a.lstrip("v").split(".")]
            pb = [int(x) for x in b.lstrip("v").split(".")]
            width = max(len(pa), len(pb))
            pa += [0] * (width - len(pa))
            pb += [0] * (width - len(pb))
            return (pa > pb) - (pa < pb)
        ''', '''
        function compareVersions(a, b) {
          const pa = a.replace(/^v/, '').split('.').map(Number), pb = b.replace(/^v/, '').split('.').map(Number);
          for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
            const d = (pa[i] || 0) - (pb[i] || 0);
            if (d) return d > 0 ? 1 : -1;
          }
          return 0;
        }
        ''', [(("1.2.10", "1.2.9"), 1), (("v2.0", "2.0.0"), 0), (("0.9.1", "1.0.0"), -1)], ("version",)),
    _h("is_ipv4", "check whether a string is a valid IPv4 address", ("is_ipv4", "isIpv4"), '''
        def is_ipv4(value):
            parts = value.split(".")
            if len(parts) != 4:
                return False
            for part in parts:
                if not part.isdigit() or int(part) > 255 or (len(part) > 1 and part[0] == "0"):
                    return False
            return True
        ''', '''
        function isIpv4(value) {
          const parts = String(value).split('.');
          return parts.length === 4 && parts.every(p => /^\\d+$/.test(p) && Number(p) <= 255 && !(p.length > 1 && p[0] === '0'));
        }
        ''', [(("192.168.0.1",), True), (("256.1.1.1",), False), (("1.2.3",), False), (("01.2.3.4",), False)], ("ip",)),
    _h("roman", "convert an integer to a Roman numeral", ("to_roman", "toRoman"), '''
        def to_roman(number):
            table = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
                     (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
            out = ""
            for value, letters in table:
                while number >= value:
                    out += letters
                    number -= value
            return out
        ''', '''
        function toRoman(number) {
          const table = [[1000, 'M'], [900, 'CM'], [500, 'D'], [400, 'CD'], [100, 'C'], [90, 'XC'],
            [50, 'L'], [40, 'XL'], [10, 'X'], [9, 'IX'], [5, 'V'], [4, 'IV'], [1, 'I']];
          let out = '';
          for (const [value, letters] of table) while (number >= value) { out += letters; number -= value; }
          return out;
        }
        ''', [((1994,), "MCMXCIV"), ((4,), "IV")], ("edition",)),
    _h("word_count", "count the words in a piece of text", ("word_count", "wordCount"), r'''
        import re

        def word_count(text):
            return len(re.findall(r"\b\w+\b", text))
        ''', r'''
        function wordCount(text) {
          return (String(text).match(/\b\w+\b/g) || []).length;
        }
        ''', [(("Hello, world! This is   fine.",), 5), (("",), 0)], ("text",)),
    _h("title_case", "capitalize the first letter of every word in a string", ("title_case", "titleCase"), '''
        def title_case(text):
            return " ".join(word[:1].upper() + word[1:].lower() for word in text.split(" "))
        ''', '''
        function titleCase(text) {
          return String(text).split(' ').map(w => w.slice(0, 1).toUpperCase() + w.slice(1).toLowerCase()).join(' ');
        }
        ''', [(("the quick BROWN fox",), "The Quick Brown Fox")], ("name", "title")),
    _h("invert_dict", "swap the keys and values of a dictionary", ("invert_dict", "invertDict"), '''
        def invert_dict(data):
            return {value: key for key, value in data.items()}
        ''', '''
        function invertDict(data) {
          return Object.fromEntries(Object.entries(data).map(([k, v]) => [v, k]));
        }
        ''', [(({"a": "x", "b": "y"},), {"x": "a", "y": "b"})], ("status",)),
    _h("count_by", "count how many items in a list have each value of a key", ("count_by", "countBy"), '''
        def count_by(items, key):
            counts = {}
            for item in items:
                counts[item[key]] = counts.get(item[key], 0) + 1
            return counts
        ''', '''
        function countBy(items, key) {
          const counts = {};
          for (const item of items) counts[item[key]] = (counts[item[key]] || 0) + 1;
          return counts;
        }
        ''', [(([{"s": "open"}, {"s": "done"}, {"s": "open"}], "s"), {"open": 2, "done": 1})], ("status",)),
    _h("percent", "format a ratio as a percentage string with one decimal", ("format_percent", "formatPercent"), '''
        def format_percent(part, whole):
            if not whole:
                return "0.0%"
            return f"{100 * part / whole:.1f}%"
        ''', '''
        function formatPercent(part, whole) {
          if (!whole) return '0.0%';
          return `${(100 * part / whole).toFixed(1)}%`;
        }
        ''', [((1, 3), "33.3%"), ((5, 0), "0.0%")], ("quantity",)),
    _h("mask_email", "mask an email address for display like j***@example.com", ("mask_email", "maskEmail"), '''
        def mask_email(email):
            name, _, domain = email.partition("@")
            if not domain:
                return email
            return f"{name[:1]}***@{domain}"
        ''', '''
        function maskEmail(email) {
          const at = email.indexOf('@');
          if (at < 0) return email;
          return `${email.slice(0, 1)}***@${email.slice(at + 1)}`;
        }
        ''', [(("jane.doe@example.com",), "j***@example.com"), (("nobody",), "nobody")], ("email",)),
    _h("parse_csv_line", "split one CSV line into fields, handling quoted commas", ("parse_csv_line", "parseCsvLine"), '''
        def parse_csv_line(line):
            fields, current, quoted, i = [], "", False, 0
            while i < len(line):
                c = line[i]
                if quoted:
                    if c == '"' and i + 1 < len(line) and line[i + 1] == '"':
                        current += '"'
                        i += 1
                    elif c == '"':
                        quoted = False
                    else:
                        current += c
                elif c == '"':
                    quoted = True
                elif c == ",":
                    fields.append(current)
                    current = ""
                else:
                    current += c
                i += 1
            fields.append(current)
            return fields
        ''', '''
        function parseCsvLine(line) {
          const fields = [];
          let current = '', quoted = false;
          for (let i = 0; i < line.length; i++) {
            const c = line[i];
            if (quoted) {
              if (c === '"' && line[i + 1] === '"') { current += '"'; i++; }
              else if (c === '"') quoted = false;
              else current += c;
            } else if (c === '"') quoted = true;
            else if (c === ',') { fields.push(current); current = ''; }
            else current += c;
          }
          fields.push(current);
          return fields;
        }
        ''', [(('a,"b,c",d',), ["a", "b,c", "d"]), (('"say ""hi""",2',), ['say "hi"', "2"])], ("import",)),
)
"""The catalogue: 35 helpers, each needed by projects whose fields use it (or by any project)."""

BY_KEY = {h.key: h for h in HELPERS}

_TS_PARAM = re.compile(r"function (\w+)\(([^)]*)\)")


# Input: helper (Helper)
# Output: str
# Processing: The TypeScript version: the JavaScript one with every parameter and the return typed loosely.
# Changed by: Claude Code
# Date: 2026-12-21
def typescript(helper: Helper) -> str:
    # Input: match (re.Match)
    # Output: str
    # Processing: One function header with its parameters typed.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def typed(match: re.Match) -> str:
        params = []
        for part in [p.strip() for p in match.group(2).split(",") if p.strip()]:
            name, eq, default = part.partition("=")
            params.append(f"{name.strip()}: any{(' = ' + default.strip()) if eq else ''}")
        return f"function {match.group(1)}({', '.join(params)}): any"

    return _TS_PARAM.sub(typed, helper.javascript)


# Input: helper (Helper), language (str)
# Output: tuple[str, str]
# Processing: The hand-written reference code and the function name for one language.
# Changed by: Claude Code
# Date: 2026-12-21
def reference(helper: Helper, language: str) -> tuple[str, str]:
    if language == "python":
        return helper.python, helper.py_name
    if language == "typescript":
        return typescript(helper), helper.js_name
    return helper.javascript, helper.js_name
