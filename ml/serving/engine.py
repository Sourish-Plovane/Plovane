"""The models behind the MCP tools and the HTTP service, loaded once and shared.

Loading is lazy: the server answers ``initialize`` at once and pays for the
encoder, the library embeddings and the cross-encoder on the first tool call
that needs them. Library embeddings are cached in ``ml/serving/.cache`` per
entry, keyed by the hash of the text that is embedded, so adding sources to
the library only encodes the new entries (a full encode is about six minutes
on a laptop CPU for ~800 entries).
"""

from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from ml.config import DATA_DIR, ML_ROOT, WEIGHTS_DIR
from ml.ingest.extract import extract, language_for_path
from ml.ingest.find_helpers import find_helpers
from ml.retrieval.query import build_query
from ml.schemas import Candidate, Entry, EntryType, ProjectContext, Request

ROOT = ML_ROOT.parent
LIBRARY = DATA_DIR / "entries.jsonl"
BASE_ENCODER = WEIGHTS_DIR / "unixcoder-base"
CROSS_ENCODER = WEIGHTS_DIR / "cross-encoder-stage2" / "cross_encoder_final.pt"
CROSS_ENCODER_VERSION = "cross-encoder-20261017T142721Z"
CACHE = Path(__file__).resolve().parent / ".cache"
TEST_NAME = re.compile(r"^(test_|test[A-Z]|Test[A-Z_])")
"""A function named like a test (test_cacheduuid): it checks code rather than doing a job, so it is never offered.
Ingest skips test files by path; these came from test functions kept beside the code."""

COVERED_MIN = 300
"""A language is covered when the library holds at least this many of its functions. In Experiment 6 searches lost
tokens in every language below it on all three request sets (C++ with 160 functions: -12% to -29%; Go, Java, Kotlin,
Swift, C#, PHP, C, CUDA: 0 to 60), while Python, JavaScript and TypeScript (480 to 1,330) saved; searching only
those turned the overall result from a loss (-8.1%, -16.0%, +0.3%) to a saving (+3.7%, +2.4%, +7.3%)."""


# Input: path (Path)
# Output: list[str]
# Processing: The code languages the library holds at least COVERED_MIN functions of, most first (config templates aside), read from the library file without loading the models.
# Changed by: Claude Code
# Date: 2026-12-18
def covered_languages(path: Path = LIBRARY) -> list[str]:
    import json

    from ml.ingest.extract import CONFIG_LANGUAGES

    counts: Counter = Counter()
    try:
        with open(path) as handle:
            for line in handle:
                try:
                    counts[json.loads(line).get("language")] += 1
                except ValueError:
                    continue
    except OSError:
        return []
    return [lang for lang, n in counts.most_common() if lang and n >= COVERED_MIN and lang not in CONFIG_LANGUAGES]


SAME_THRESHOLD = 0.92
"""Cosine at which a file's helper counts as already in the library.

The duplicate line from :mod:`ml.reuse.similarity`. Checked on one file
only, so treat it as a starting point: a copy of axios's combineURLs scored
0.994 against the library entry, and a different URL-joining helper scored
0.487 against the same entry."""

SIMILAR_THRESHOLD = 0.75
"""Cosine above which a library entry is worth showing as a neighbour."""


# Input: none
# Output: int
# Processing: How many shortlisted candidates the cross-encoder scores.
# Changed by: Sourish
# Date: 2026-10-18
def rerank_depth(device: str) -> int:
    """How many shortlisted candidates the cross-encoder scores per query.

    100 on a GPU (@1 69.7%, under a second); 20 on CPU (@1 67.1%, a few
    seconds instead of 10-30). ``PLOVANE_RERANK_DEPTH`` overrides both.
    """
    override = os.environ.get("PLOVANE_RERANK_DEPTH")
    if override:
        return max(1, int(override))
    return 100 if device != "cpu" else 20


# Input: device (str)
# Output: int
# Processing: Tokens the cross-encoder reads per pair: 512 on GPU, 256 on CPU (half the time, same @1); PLOVANE_RERANK_TOKENS overrides.
# Changed by: Claude Code
# Date: 2026-12-15
def rerank_tokens(device: str) -> int:
    """How many tokens the cross-encoder reads per query and candidate pair."""
    override = os.environ.get("PLOVANE_RERANK_TOKENS")
    if override:
        return max(64, int(override))
    return 512 if device != "cpu" else 256


# Input: path (Path)
# Output: str
# Processing: Short SHA-256 of a file.
# Changed by: Sourish
# Date: 2026-10-18
def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


# Input: entries (list[Entry]), encode (Callable), store (Path), legacy (Path | None)
# Output: tuple[np.ndarray, int]
# Processing: Library vectors from the per-entry cache, encoding only entries whose embedded text is new; returns them with how many were encoded.
# Changed by: Claude Code
# Date: 2026-12-11
def library_vectors(
    entries: list[Entry], encode: Any, *, store: Path, legacy: Path | None = None
) -> tuple[np.ndarray, int]:
    """``legacy`` is the older whole-file cache (one row per entry, in order);
    when it matches it seeds the store, so upgrading costs no re-encode."""
    from ml.retrieval.embedding import entry_embedding_text

    keys = [hashlib.sha256(entry_embedding_text(e).encode()).hexdigest()[:24] for e in entries]
    known: dict[str, np.ndarray] = {}
    if store.exists():
        with np.load(store) as saved:
            known = dict(zip(saved["keys"].tolist(), saved["vectors"]))
    if legacy is not None and legacy.exists():
        old = np.load(legacy)
        if len(old) == len(keys):
            for key, vector in zip(keys, old):
                known.setdefault(key, vector)
    missing = [i for i, key in enumerate(keys) if key not in known]
    if missing:
        for i, vector in zip(missing, encode([entries[i] for i in missing])):
            known[keys[i]] = vector
    vectors = np.stack([known[key] for key in keys]).astype(np.float32) if keys else np.zeros((0, 768), np.float32)
    if missing or not store.exists():
        store.parent.mkdir(parents=True, exist_ok=True)
        np.savez(store, keys=np.array(keys), vectors=vectors)
    return vectors, len(missing)


# Input: unit (ExtractedUnit)
# Output: Entry
# Processing: A function from the user's file, shaped like a library entry.
# Changed by: Sourish
# Date: 2026-10-18
def unit_as_entry(unit) -> Entry:
    """A function from the user's file, shaped like a library entry so the
    encoders read it exactly as they read the library."""
    return Entry(
        id=f"file:{unit.name}", type=EntryType.HELPER, name=unit.name,
        description=unit.docstring, category="", language=unit.language,
        signature=unit.signature, docstring=unit.docstring, code=unit.code,
    )


# Input: entry (Entry), full (bool)
# Output: dict[str, Any]
# Processing: A library entry as JSON.
# Changed by: Claude Code
# Date: 2026-12-11
def entry_record(entry: Entry, *, full: bool = False) -> dict[str, Any]:
    record = {
        "block_id": entry.id,
        "name": entry.name,
        "language": entry.language,
        "category": entry.category,
        "signature": entry.signature,
        "description": entry.description,
        "license": entry.license,
        "source_permalink": entry.source_permalink,
        "credit": entry.credit,
        "package": entry.package,
    }
    if full:
        record |= {
            "type": entry.type.value,
            "docstring": entry.docstring,
            "dependencies": list(entry.dependencies),
            "tags": list(entry.tags),
            "framework": entry.framework,
            "source_url": entry.source_url,
            "copyright_holder": entry.copyright_holder,
            "attribution_header": entry.attribution_header,
            "code": entry.code,
        }
    return record


BRIEF_SIGNATURE = 70
"""Characters of a signature a brief result shows."""
BRIEF_ABOUT = 90
"""Characters of the one-line summary a brief result shows."""
BRIEF_HOW = (  # the search_helpers tool description carries this; replies do not repeat it"fit strong: use it (right 9 times in 10); possible: check the signature first; weak: write it "
             "yourself. use_helper(id, path) writes one into your file with its licence credit; an 'installed' "
             "result is a package you already have: import it instead")


# Input: text (str | None), limit (int)
# Output: str
# Processing: The first line of the text, whitespace collapsed, cut to the limit.
# Changed by: Claude Code
# Date: 2026-12-16
def one_line(text: str | None, limit: int) -> str:
    line = " ".join((text or "").strip().splitlines()[0].split()) if (text or "").strip() else ""
    return line if len(line) <= limit else line[: limit - 1] + "…"


# Input: envelope (dict[str, Any]), dependencies (list[str] | None)
# Output: dict[str, Any]
# Processing: The search envelope cut to what an agent needs to choose: id, name(signature) and summary, licence; one shared how-to line.
# Changed by: Claude Code
# Date: 2026-12-16
def brief_envelope(envelope: dict[str, Any], dependencies: list[str] | None = None) -> dict[str, Any]:
    data = envelope.get("data") or {}
    have = {d.lower() for d in dependencies or ()}
    recs = []
    for rec in data.get("recommendations", []):
        signature = " ".join((rec.get("signature") or "()").split())
        about = one_line(rec.get("comments") or rec.get("description"), BRIEF_ABOUT)
        row = {"id": rec["block_id"],
               "use": f"{rec.get('name', '')}{one_line(signature, BRIEF_SIGNATURE)}" + (f" — {about}" if about else ""),
               "license": rec.get("license")}
        if rec.get("fit"):
            row["fit"] = rec["fit"]
        package = rec.get("package")
        if package and package.lower() in have:
            row["installed"] = package
        recs.append(row)
    out = {"recommendations": recs}  # what fit and use_helper mean is in the tool's instructions, said once
    return {"ok": envelope.get("ok", True), "data": out, "error": envelope.get("error")}


@dataclass
class Engine:
    """Everything the tools need. Build with :meth:`load`, or pass pieces in
    directly (the tests use the hashing placeholder so they need no torch)."""

    entries: list[Entry]
    embedding_model: Any
    cross_encoder: Any | None = None
    device: str = "cpu"
    load_seconds: float = 0.0
    notes: list[str] = field(default_factory=list)

    # Input: none
    # Output: None
    # Processing: Build retrieval, the pipeline and the duplicate index.
    # Changed by: Sourish
    # Date: 2026-10-18
    def __post_init__(self) -> None:
        from ml.ranking.pipeline import ModelVersions, RecommendationPipeline
        from ml.ranking.stage1 import LinearFeatureRanker
        from ml.ranking.stage3 import FinalRanker, LinearFinalRanker
        from ml.retrieval.keyword import InMemoryBM25Index
        from ml.retrieval.service import RetrievalService
        from ml.retrieval.vector import InMemoryVectorIndex
        from ml.reuse.similarity import LibraryIndex

        self.by_id = {e.id: e for e in self.entries}
        self.retrieval = RetrievalService(
            keyword_index=InMemoryBM25Index(self.entries),
            vector_index=InMemoryVectorIndex(self.entries),
            embedding_model=self.embedding_model,
            entry_store=self.by_id,
        )
        self.pipeline = RecommendationPipeline(
            retrieval=self.retrieval,
            stage1_ranker=LinearFeatureRanker(),
            final_ranker=FinalRanker(model=LinearFinalRanker(), version="hand"),
            cross_encoder=self.cross_encoder,
            stage1_top_k=rerank_depth(self.device) if self.cross_encoder is not None else 100,
            versions=ModelVersions(
                cross_encoder=CROSS_ENCODER_VERSION if self.cross_encoder is not None else "none"
            ),
        )
        from ml.ranking.name_match import template_word_shares, word_counts

        self.pipeline.name_counts = word_counts(self.entries)
        self.pipeline.part_shares = template_word_shares(self.entries)
        self.library_index = LibraryIndex(self.entries)
        # Scoring flips the cross-encoder's train/eval mode, so calls must not
        # overlap (ml/serving/API.md).
        self.lock = threading.Lock()

    # Input: none
    # Output: Engine
    # Processing: Load the library, encoder and cross-encoder from disk.
    # Changed by: Claude Code
    # Date: 2026-12-11
    @classmethod
    def load(cls) -> Engine:
        """Load the real models. Raises with the fix when a file is missing."""
        started = time.time()
        if not LIBRARY.exists():
            raise RuntimeError(
                f"{LIBRARY.relative_to(ROOT)} is missing. Run: python -m ml.serving.setup"
            )
        if not BASE_ENCODER.exists():
            raise RuntimeError("ml/weights/unixcoder-base is missing. Run: python -m ml.serving.setup")

        import torch

        from ml.ingest.dataset import load_dataset
        from ml.retrieval.bi_encoder import CodeBiEncoder

        device = "cuda" if torch.cuda.is_available() else "cpu"
        entries = [e for e in load_dataset(LIBRARY).entries if not TEST_NAME.match(e.name)]
        known = {e.id for e in entries}
        personal = personal_library()
        if personal.exists():
            entries += [e for e in load_dataset(personal).entries if e.id not in known]
        encoder = CodeBiEncoder(str(BASE_ENCODER), dimension=768).to(device)
        encoder.eval()

        notes: list[str] = []

        # Input: batch (list[Entry])
        # Output: np.ndarray
        # Processing: Encode entries with the bi-encoder, without gradients.
        # Changed by: Claude Code
        # Date: 2026-12-11
        def encode(batch: list[Entry]) -> np.ndarray:
            with torch.no_grad():
                return np.asarray(encoder.encode_entries(batch), dtype=np.float32)

        vectors, computed = library_vectors(
            entries, encode, store=CACHE / f"vectors-{BASE_ENCODER.name}.npz",
            legacy=CACHE / f"library-{file_hash(LIBRARY)}.npy",
        )
        if computed:
            notes.append(f"embedded {computed} new library entries and cached them")
        for entry, vector in zip(entries, vectors, strict=True):
            entry.embedding = vector

        cross_encoder = None
        if os.environ.get("PLOVANE_NO_CROSS_ENCODER"):
            notes.append("cross-encoder disabled by PLOVANE_NO_CROSS_ENCODER")
        elif CROSS_ENCODER.exists():
            from ml.ranking.cross_encoder import load_cross_encoder

            cross_encoder = load_cross_encoder(
                CROSS_ENCODER, encoder_name=str(BASE_ENCODER), device=device,
                max_tokens=rerank_tokens(device),
            )
        else:
            notes.append(
                "trained cross-encoder not found: results use retrieval order (@1 52% instead "
                "of 70%). Run: python -m ml.serving.setup"
            )
        return cls(
            entries=entries, embedding_model=encoder, cross_encoder=cross_encoder,
            device=device, load_seconds=time.time() - started, notes=notes,
        )

    # Input: records (list[dict[str, Any]])
    # Output: Engine
    # Processing: A new engine with these records added (embedded now), sharing this engine's models, so adding one entry costs no model reload.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def with_records(self, records: list[dict[str, Any]]) -> Engine:
        from ml.ingest.dataset import entry_from_record

        fresh = [e for e in (entry_from_record(r) for r in records) if e is not None and e.id not in self.by_id]
        if fresh:
            vectors = self.embedding_model.encode_entries(fresh)
            for entry, vector in zip(fresh, vectors, strict=True):
                entry.embedding = np.asarray(vector, dtype=np.float32)
        return Engine(entries=self.entries + fresh, embedding_model=self.embedding_model,
                      cross_encoder=self.cross_encoder, device=self.device, load_seconds=self.load_seconds,
                      notes=self.notes)

    # -- Basic ------------------------------------------------------------------

    # Input: query (str), language (str | None), k (int), dependencies (list[str]), drop_in_only (bool), brief (bool), requester_id (str | None)
    # Output: dict[str, Any]
    # Processing: Search the library with the full B06 pipeline (and the requester's private entries); brief drops code bodies.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def search(
        self, query: str, *, language: str | None = None, k: int = 5,
        dependencies: list[str] | None = None, drop_in_only: bool = False,
        brief: bool = False, requester_id: str | None = None,
    ) -> dict[str, Any]:
        """The §4.1 envelope that ml/serving/API.md documents.

        ``brief`` drops each result's code and keeps what an agent needs to
        choose (name, signature, one line, score, licence): about a fifth of
        the tokens. The chosen one is then fetched with :meth:`get` or put
        straight into a file with :meth:`use`."""
        request = Request(
            query=query,
            project_context=ProjectContext(
                languages=(language.lower(),) if language else (),
                dependencies=tuple(dependencies or ()),
            ),
            k=k,
            drop_in_only=drop_in_only,
            requester_id=requester_id,  # their own private entries are searched too
        )
        response, _ = self.recommend(request)
        envelope = response.to_handbook_response()
        return brief_envelope(envelope, dependencies) if brief else envelope

    # Input: request (Request)
    # Output: tuple[Response, RecommendationLog]
    # Processing: Run the full pipeline once, serialised by the engine lock.
    # Changed by: Sourish
    # Date: 2026-10-22
    def recommend(self, request: Request):
        """The pipeline's response and its server-side log, for callers that
        store the log (the HTTP service) rather than discard it."""
        with self.lock:
            return self.pipeline.recommend(request)

    # Input: block_id (str)
    # Output: dict[str, Any]
    # Processing: One library entry, code included.
    # Changed by: Sourish
    # Date: 2026-10-18
    def get(self, block_id: str) -> dict[str, Any]:
        entry = self.by_id.get(block_id)
        if entry is None:
            close = [i for i in self.by_id if block_id.lower() in i.lower()][:10]
            return {"error": f"no entry {block_id!r}", "did_you_mean": close}
        return entry_record(entry, full=True)

    # Input: block_id (str), path (str), create (bool)
    # Output: dict[str, Any]
    # Processing: Write one entry, attribution first, into a file so the agent need not type it.
    # Changed by: Claude Code
    # Date: 2026-12-15
    def use(self, block_id: str, path: str, *, create: bool = True) -> dict[str, Any]:
        from ml.serving.reuse import insert_helper

        entry = self.by_id.get(block_id)
        if entry is None:
            close = [i for i in self.by_id if block_id.lower() in i.lower()][:10]
            return {"ok": False, "error": f"no entry {block_id!r}", "did_you_mean": close}
        return insert_helper(entry, path, create=create)

    # Input: language (str | None)
    # Output: dict[str, Any]
    # Processing: Library contents by category and language.
    # Changed by: Sourish
    # Date: 2026-10-18
    def categories(self, language: str | None = None) -> dict[str, Any]:
        entries = [e for e in self.entries if language is None or e.language == language.lower()]
        return {
            "total": len(entries),
            "categories": dict(Counter(e.category for e in entries).most_common()),
            "languages": dict(Counter(e.language for e in entries).most_common()),
        }

    # Input: none
    # Output: dict[str, Any]
    # Processing: What is loaded and how good it is.
    # Changed by: Sourish
    # Date: 2026-10-18
    def status(self) -> dict[str, Any]:
        return {
            "library_entries": len(self.entries),
            "embedding_model": type(self.embedding_model).__name__,
            "cross_encoder": CROSS_ENCODER_VERSION if self.cross_encoder is not None else None,
            "device": self.device,
            "rerank_depth": self.pipeline.stage1_top_k if self.cross_encoder is not None else 0,
            "rerank_tokens": self.cross_encoder.max_tokens if self.cross_encoder is not None else 0,
            "load_seconds": round(self.load_seconds, 1),
            "measured_accuracy": (
                {"@1": 0.697, "@3": 0.883, "@10": 0.960} if self.cross_encoder is not None
                else {"@1": 0.520, "@3": 0.697, "@10": 0.814}
            ),
            "certified": False,
            "notes": self.notes,
        }

    # Input: none
    # Output: tuple[bool, str]
    # Processing: Prove the loaded models rank a known right answer first.
    # Changed by: Sourish
    # Date: 2026-10-22
    def self_check(self) -> tuple[bool, str]:
        """The readiness test: a URL-joining query must rank a URL-joining
        helper above a debounce. With no cross-encoder, the library search
        must at least return something. Run once and remembered."""
        if getattr(self, "_self_check", None) is None:
            if self.cross_encoder is not None:
                ranked = self.rerank(
                    "join a base url and a relative path into one url",
                    [
                        {"name": "debounce", "code": "let t; return (...a) => { clearTimeout(t); "
                                                     "t = setTimeout(() => f(...a), wait); };"},
                        {"name": "combineURLs", "code": "return relativeURL ? baseURL.replace(/\\/+$/, '')"
                                                        " + '/' + relativeURL.replace(/^\\/+/, '') : baseURL;"},
                    ],
                    language="javascript",
                )["ranked"]
                ok = ranked[0]["name"] == "combineURLs"
                detail = f"cross-encoder ranked {ranked[0]['name']} first"
            else:
                found = self.search("join two paths", k=1)["data"]["recommendations"]
                ok = bool(found)
                detail = "retrieval only (no cross-encoder); search returned results" if ok else \
                    "retrieval only; search returned nothing"
            self._self_check = (ok, detail)
        return self._self_check

    # -- Complex ----------------------------------------------------------------

    # Input: query (str), candidates (list[dict]), language (str | None)
    # Output: dict[str, Any]
    # Processing: Cross-encoder scores for caller-supplied code.
    # Changed by: Sourish
    # Date: 2026-10-18
    def rerank(self, query: str, candidates: list[dict], *, language: str | None = None) -> dict[str, Any]:
        """Score the caller's own snippets against a query, best first."""
        if self.cross_encoder is None:
            return {"error": "the cross-encoder is not loaded; see model_status"}
        entries = [
            Entry(
                id=c.get("id") or f"candidate:{i}", type=EntryType.HELPER,
                name=c.get("name", f"candidate_{i}"), description=c.get("description", ""),
                category="", language=(c.get("language") or language or "").lower(),
                signature=c.get("signature"), docstring=c.get("docstring", ""), code=c.get("code", ""),
            )
            for i, c in enumerate(candidates)
        ]
        request = Request(query=query, project_context=ProjectContext(
            languages=(language.lower(),) if language else ()))
        with self.lock:
            scores = self.cross_encoder.score_candidates(
                build_query(request).cross_encoder_text, [Candidate(entry=e) for e in entries])
        ranked = sorted(zip(entries, scores), key=lambda pair: -float(pair[1]))
        return {
            "query": query,
            "ranked": [{"id": e.id, "name": e.name, "score": round(float(s), 4)} for e, s in ranked],
            "note": "scores are logits: they order these candidates, they are not probabilities",
        }

    # Input: source (str), path (str)
    # Output: list[tuple[ExtractedUnit, np.ndarray]]
    # Processing: The file's functions with their embeddings.
    # Changed by: Sourish
    # Date: 2026-10-18
    def _embedded_units(self, source: str, path: str):
        units = {u.name: u for u in extract(source, path) if not u.is_template}
        ordered = sorted(units.values(), key=lambda u: u.start_line)
        if not ordered:
            return []
        vectors = self.embedding_model.encode_entries([unit_as_entry(u) for u in ordered])
        return list(zip(ordered, vectors, strict=True))

    # Input: source (str), path (str)
    # Output: dict[str, Any]
    # Processing: Mark each function in a file as in the library or new.
    # Changed by: Sourish
    # Date: 2026-10-18
    def check_file(self, source: str, path: str) -> dict[str, Any]:
        """For each function in the file: is it already in the library?"""
        language = language_for_path(path)
        if language is None:
            return {"file": path, "error": "unsupported file type"}
        helpers = {h["name"] for h in find_helpers(source, path)["helpers"]}
        results = []
        with self.lock:
            embedded = self._embedded_units(source, path)
        for unit, vector in embedded:
            report = self.library_index.compare(vector, language=language)
            best = report.best
            similarity = best.similarity if best else 0.0
            verdict = (
                "in_library" if similarity >= SAME_THRESHOLD
                else "similar_exists" if similarity >= SIMILAR_THRESHOLD
                else "new"
            )
            results.append({
                "name": unit.name,
                "start_line": unit.start_line,
                "standalone_helper": unit.name in helpers,
                "verdict": verdict,
                "best_match": (
                    entry_record(best.entry) | {"similarity": round(similarity, 3)} if best else None
                ),
            })
        return {
            "file": path,
            "language": language,
            "functions": results,
            "thresholds": {"in_library": SAME_THRESHOLD, "similar_exists": SIMILAR_THRESHOLD},
        }

    # Input: source (str), path (str), k (int)
    # Output: dict[str, Any]
    # Processing: Library helpers that fit what a file does.
    # Changed by: Sourish
    # Date: 2026-10-18
    def recommend_for_file(self, source: str, path: str, *, k: int = 5) -> dict[str, Any]:
        """Search the library with a query built from the file itself, and
        leave out whatever the file already contains."""
        language = language_for_path(path)
        if language is None:
            return {"file": path, "error": "unsupported file type"}
        units = [u for u in extract(source, path) if not u.is_template]
        summary = "; ".join(
            f"{u.name}: {u.docstring.splitlines()[0]}" if u.docstring else u.name for u in units[:20]
        )
        imports = sorted({i.split()[1].split(".")[0] for u in units for i in u.required_imports
                          if len(i.split()) > 1})
        query = f"helpers for a file that does: {summary}" if summary else Path(path).stem
        present = {r["best_match"]["block_id"] for r in self.check_file(source, path)["functions"]
                   if r["verdict"] == "in_library"}
        found = self.search(query, language=language, k=k + len(present), dependencies=imports)
        recs = [r for r in found["data"]["recommendations"] if r["block_id"] not in present][:k]
        found["data"]["recommendations"] = recs
        found["data"]["query_used"] = query
        found["data"]["already_in_file"] = sorted(present)
        return found

    # Input: query (str), language (str | None), k (int)
    # Output: dict[str, Any]
    # Processing: Per-stage scores for the top results.
    # Changed by: Sourish
    # Date: 2026-10-18
    def explain(self, query: str, *, language: str | None = None, k: int = 5) -> dict[str, Any]:
        """Why each result ranks where it does: every stage's score and rank."""
        request = Request(query=query, project_context=ProjectContext(
            languages=(language.lower(),) if language else ()))
        with self.lock:
            retrieved = self.retrieval.retrieve(request)
            ordered = self.pipeline.rank_only(request, retrieved.candidates)
        return {
            "query": query,
            "candidates_retrieved": len(retrieved.candidates),
            "results": [
                {
                    "rank": rank,
                    "block_id": c.id,
                    "name": c.entry.name,
                    "bm25_rank": c.bm25_rank,
                    "vector_rank": c.vector_rank,
                    "cosine": round(c.cosine_score, 4),
                    "rrf_rank": c.rrf_rank,
                    "stage1_score": None if c.stage1_score is None else round(c.stage1_score, 4),
                    "cross_encoder_score": (
                        None if c.cross_encoder_score is None else round(c.cross_encoder_score, 4)
                    ),
                    "final_score": None if c.final_score is None else round(c.final_score, 4),
                }
                for rank, c in enumerate(ordered[:k], start=1)
            ],
            "how_to_read": (
                "rrf_rank fuses keyword (bm25) and vector search; the cross-encoder rereads query "
                "and code together; final_score is Stage 3's blend and sets the order"
            ),
        }

    # Input: queries (list[str]), language (str | None), k (int), brief (bool), dependencies (list[str] | None)
    # Output: dict[str, Any]
    # Processing: Several searches in one call.
    # Changed by: Claude Code
    # Date: 2026-12-15
    def batch(self, queries: list[str], *, language: str | None = None, k: int = 3,
              brief: bool = False, dependencies: list[str] | None = None) -> dict[str, Any]:
        out: dict[str, Any] = {
            "results": [
                {"query": q, "recommendations": self.search(
                    q, language=language, k=k, brief=brief, dependencies=dependencies)["data"]["recommendations"]}
                for q in queries
            ]
        }
        return out


_engine: Engine | None = None
_engine_lock = threading.Lock()


# Input: none
# Output: Engine
# Processing: The shared engine, loaded on first use.
# Changed by: Sourish
# Date: 2026-10-18
def get_engine() -> Engine:
    global _engine
    with _engine_lock:
        if _engine is None:
            _engine = Engine.load()
        return _engine


# Input: engine (Engine | None)
# Output: None
# Processing: Replace the shared engine (tests).
# Changed by: Sourish
# Date: 2026-10-18
def set_engine(engine: Engine | None) -> None:
    global _engine
    _engine = engine


# Input: none
# Output: None
# Processing: Drop the loaded engine so the next call loads the library again (after sources were added).
# Changed by: Claude Code
# Date: 2026-12-11
def reload_engine() -> None:
    global _engine
    with _engine_lock:
        _engine = None


# Input: none
# Output: Path
# Processing: This person's private library (PLOVANE_PERSONAL_LIBRARY, or personal_library.jsonl in their Plovane folder).
# Changed by: Claude Code
# Date: 2026-12-16
def personal_library() -> Path:
    from ml.serving.adoption import user_dir

    return Path(os.environ.get("PLOVANE_PERSONAL_LIBRARY") or user_dir() / "personal_library.jsonl")


# Input: records (list[dict[str, Any]])
# Output: None
# Processing: Add records to the shared engine in place of a reload, when it is loaded; otherwise the next load reads them from disk.
# Changed by: Claude Code
# Date: 2026-12-16
def add_to_engine(records: list[dict[str, Any]]) -> None:
    global _engine
    with _engine_lock:
        if _engine is not None:
            _engine = _engine.with_records(records)


__all__ = ["Engine", "add_to_engine", "personal_library", "get_engine", "library_vectors", "reload_engine", "set_engine"]
