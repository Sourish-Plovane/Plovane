"""The HTTP backend for Plovane's models (Flask, as the handbook's cloud server).

    python -m ml.serving.service.app                     # 127.0.0.1:8600, development
    gunicorn -w 2 -b 0.0.0.0:8600 'ml.serving.service.app:create_app()'   # production

Each worker process loads its own copy of the models (about 2 GB): the
cross-encoder flips train/eval mode while scoring, so one model must never
serve two threads at once. Run gunicorn with sync workers, not threads.

Routes:

    POST /v1/recommend      §8.1 in, §8.2 out (see contract.py)
    POST /v1/feedback       {query_id, block_id, outcome: accepted|rejected, user_id?}
    POST /v1/adopt          {entry, user} -> {adopters, promoted}: one person used code that came from outside
    POST /v1/adoption       {entries: [...], user?} -> {counts: {entry: {adopters, mine}}}
    POST /v1/check-file     {filename, code} -> each function: in_library / similar_exists / new
    POST /v1/find-helpers   {filename, code} -> standalone helpers in the file
    POST /v1/rerank         {query, candidates: [{name, code, ...}], language?}
    GET  /v1/blocks/<id>    one library entry, code included, with its citation
    GET  /v1/library/sources            where the library's code came from: link, commit, licence, entry count
    POST /v1/library/discover           {where: github|gitlab|huggingface|npm, query, language?, kind?, limit?}
    POST /v1/library/add                {sources: ["pypi:tenacity", "hf:spaces/o/n", ...], per_source?, refresh?, dry_run?}
    POST /v1/library/remove             {sources: [...]}
                            add and remove change the library: they are allowed from this machine only,
                            or with X-Plovane-Admin-Token when PLOVANE_ADMIN_TOKEN is set
    GET  /v1/models         the model registry plus what this process has loaded
    GET  /healthz           the process is up
    GET  /readyz            the models are loaded and rank a known pair correctly
"""

from __future__ import annotations

import argparse
import hmac
import os
import time
from collections.abc import Callable
from typing import Any

from flask import Flask, jsonify, request

from ml.serving import registry
from ml.ingest import connectors, library
from ml.serving.engine import Engine, get_engine, reload_engine
from ml.serving.service.contract import (
    ContractError,
    error_body,
    request_from_handbook,
    response_to_handbook,
)
from ml.serving.service.diagram import generate as generate_diagram
from ml.serving.adoption import PROMOTE_AT, AdoptionStore
from ml.serving.service.store import FeedbackStore

MAX_BODY_BYTES = 2 * 1024 * 1024
"""A source file or a request bigger than this is refused (413)."""


# Input: engine_factory (Callable[[], Engine] | None), store (FeedbackStore | None), on_library_change (Callable | None)
# Output: Flask
# Processing: Build the Flask app with its routes.
# Changed by: Claude Code
# Date: 2026-12-11
def create_app(
    engine_factory: Callable[[], Engine] | None = None, store: FeedbackStore | None = None,
    on_library_change: Callable[[], None] | None = None,
) -> Flask:
    """``engine_factory`` defaults to the shared lazily-loaded engine; tests
    pass one built on the hashing placeholder so they need no torch.
    ``on_library_change`` runs after sources are added or removed; by default
    it drops the shared engine so the next request loads the new library."""
    app = Flask("plovane-models")
    app.config["MAX_CONTENT_LENGTH"] = MAX_BODY_BYTES
    engine_of = engine_factory or get_engine
    feedback = store or FeedbackStore()
    adoptions = AdoptionStore(feedback.directory / "adoptions.jsonl")
    library_changed = on_library_change or (reload_engine if engine_factory is None else (lambda: None))

    # Input: none
    # Output: bool
    # Processing: Whether this request may change the library: the admin token when one is set, otherwise only from this machine.
    # Changed by: Claude Code
    # Date: 2026-12-11
    def may_change_library() -> bool:
        token = os.environ.get("PLOVANE_ADMIN_TOKEN")
        if token:
            return hmac.compare_digest(request.headers.get("X-Plovane-Admin-Token", ""), token)
        return request.remote_addr in ("127.0.0.1", "::1")

    # Input: raw (dict[str, Any])
    # Output: list[str]
    # Processing: The source specs from a body, or a ContractError.
    # Changed by: Claude Code
    # Date: 2026-12-11
    def specs_of(raw: dict[str, Any]) -> list[str]:
        specs = raw.get("sources")
        if isinstance(specs, str):
            specs = [specs]
        if not isinstance(specs, list) or not specs or not all(isinstance(s, str) for s in specs):
            raise ContractError('sources must be a list of specs, such as ["pypi:tenacity", "github:owner/repo"]')
        if len(specs) > 25:
            raise ContractError("at most 25 sources per call")
        return specs

    # Input: none
    # Output: dict[str, Any]
    # Processing: The JSON body, or a ContractError when there is none.
    # Changed by: Sourish
    # Date: 2026-10-22
    def body() -> dict[str, Any]:
        raw = request.get_json(silent=True)
        if not isinstance(raw, dict):
            raise ContractError("send a JSON object with Content-Type: application/json")
        return raw

    # Input: raw (dict[str, Any])
    # Output: tuple[str, str]
    # Processing: The filename and code from a file-carrying body.
    # Changed by: Sourish
    # Date: 2026-10-22
    def file_fields(raw: dict[str, Any]) -> tuple[str, str]:
        filename, code = raw.get("filename"), raw.get("code")
        if not isinstance(filename, str) or not isinstance(code, str):
            raise ContractError("filename and code are required strings")
        return code, filename

    # Input: exc (ContractError)
    # Output: tuple
    # Processing: 400 with the error object.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.errorhandler(ContractError)
    def bad_request(exc: ContractError):
        raw = request.get_json(silent=True)
        request_id = raw.get("request_id") if isinstance(raw, dict) else None
        return jsonify(error_body(request_id, exc.code, str(exc))), 400

    # Input: exc (Exception)
    # Output: tuple
    # Processing: 413 for an oversized body.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.errorhandler(413)
    def too_large(exc: Exception):
        return jsonify(error_body(None, "PAYLOAD_TOO_LARGE", f"limit is {MAX_BODY_BYTES} bytes")), 413

    # Input: exc (RuntimeError)
    # Output: tuple
    # Processing: 503 when the models cannot be loaded.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.errorhandler(RuntimeError)
    def unavailable(exc: RuntimeError):
        return jsonify(error_body(None, "MODEL_UNAVAILABLE", str(exc))), 503

    # Input: none
    # Output: Response
    # Processing: §8.1 -> pipeline -> §8.2, logging what was served.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.post("/v1/recommend")
    def recommend():
        raw = body()
        req = request_from_handbook(raw)
        response, log = engine_of().recommend(req)
        feedback.record_recommendation(
            log, {"request_id": raw.get("request_id"), "project_id": raw.get("project_id")}
        )
        return jsonify(response_to_handbook(raw.get("request_id"), response))

    # Input: none
    # Output: Response
    # Processing: Record a user's accept or reject of a served block.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.post("/v1/feedback")
    def record_feedback():
        raw = body()
        try:
            row = feedback.record_feedback(
                str(raw.get("query_id")), str(raw.get("block_id")),
                str(raw.get("outcome")), raw.get("user_id"),
            )
        except ValueError as exc:
            raise ContractError(str(exc)) from None
        except KeyError as exc:
            return jsonify(error_body(None, "NOT_FOUND", exc.args[0])), 404
        return jsonify({"recorded": row})

    # Input: none
    # Output: Response
    # Processing: Record that one person used an adopted entry; return how many different people have and whether it is promoted.
    # Changed by: Claude Code
    # Date: 2026-12-16
    @app.post("/v1/adopt")
    def adopt():
        raw = body()
        entry, user = raw.get("entry"), raw.get("user")
        if not isinstance(entry, str) or not entry or not isinstance(user, str) or not user:
            raise ContractError("entry and user are required strings")
        count = adoptions.record(entry, user)
        return jsonify({"entry": entry, "adopters": count, "promoted": count >= PROMOTE_AT})

    # Input: none
    # Output: Response
    # Processing: Adopter counts for a list of entries, and whether the asking person is one of the adopters.
    # Changed by: Claude Code
    # Date: 2026-12-16
    @app.post("/v1/adoption")
    def adoption():
        raw = body()
        entries = raw.get("entries")
        if not isinstance(entries, list) or not all(isinstance(e, str) for e in entries) or len(entries) > 200:
            raise ContractError("entries must be a list of at most 200 entry ids")
        user = raw.get("user") if isinstance(raw.get("user"), str) else None
        return jsonify({"counts": adoptions.counts(entries, user), "promote_at": PROMOTE_AT})

    # Input: none
    # Output: Response
    # Processing: Queue code a person chose to publish from their own library; it joins the public library once verified.
    # Changed by: Claude Code
    # Date: 2026-12-16
    @app.post("/v1/publish")
    def publish():
        import json as _json

        submission = body().get("submission")
        needed = ("id", "name", "language", "code", "license_spdx", "owner_id")
        if not isinstance(submission, dict) or not all(isinstance(submission.get(k), str) and submission[k]
                                                       for k in needed):
            raise ContractError(f"submission needs {', '.join(needed)}")
        if len(submission["code"]) > 50_000:
            raise ContractError("submission code is over 50,000 characters")
        row = {**submission, "status": "pending_verification", "received_at": time.time()}
        with (feedback.directory / "submissions.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(_json.dumps(row) + "\n")
        return jsonify({"queued": True, "entry": submission["id"], "status": "pending_verification"})

    # Input: none
    # Output: Response
    # Processing: Which functions in a file the library already has.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.post("/v1/check-file")
    def check_file():
        code, filename = file_fields(body())
        return jsonify(engine_of().check_file(code, filename))

    # Input: none
    # Output: Response
    # Processing: The standalone helpers in a file; needs no model.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.post("/v1/find-helpers")
    def find_helpers_route():
        from ml.ingest.find_helpers import find_helpers

        code, filename = file_fields(body())
        return jsonify(find_helpers(code, filename))

    # Input: none
    # Output: Response
    # Processing: Cross-encoder scores for the caller's own snippets.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.post("/v1/rerank")
    def rerank():
        raw = body()
        query, candidates = raw.get("query"), raw.get("candidates")
        if not isinstance(query, str) or not isinstance(candidates, list) or not candidates:
            raise ContractError("query (string) and candidates (non-empty list) are required")
        if not all(isinstance(c, dict) for c in candidates):
            raise ContractError("each candidate must be an object with name and code")
        return jsonify(engine_of().rerank(query, candidates, language=raw.get("language")))

    # Input: block_id (str)
    # Output: Response
    # Processing: One library entry, or 404 with close ids.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.get("/v1/blocks/<path:block_id>")
    def get_block(block_id: str):
        found = engine_of().get(block_id)
        return jsonify(found), 404 if "error" in found else 200

    # Input: none
    # Output: Response
    # Processing: The library's sources, each with its link, pinned commit, licence and entry count.
    # Changed by: Claude Code
    # Date: 2026-12-11
    @app.get("/v1/library/sources")
    def library_sources():
        rows = library.list_sources()
        return jsonify({"sources": rows, "entries": sum(r["entries"] or 0 for r in rows)})

    # Input: none
    # Output: Response
    # Processing: Search GitHub, GitLab, Hugging Face or npm for sources; nothing is downloaded.
    # Changed by: Claude Code
    # Date: 2026-12-11
    @app.post("/v1/library/discover")
    def library_discover():
        raw = body()
        where, query = raw.get("where"), raw.get("query")
        if not isinstance(where, str) or not isinstance(query, str) or not query.strip():
            raise ContractError(f"where (one of {', '.join(connectors.WHERE)}) and query are required")
        try:
            found = connectors.discover(
                where, query, language=raw.get("language"), limit=int(raw.get("limit") or 10),
                kind=str(raw.get("kind") or "spaces"),
            )
        except connectors.ConnectorError as exc:
            return jsonify(error_body(None, "SOURCE_UNAVAILABLE", str(exc))), 502
        return jsonify({"results": [f.as_dict() for f in found]})

    # Input: none
    # Output: Response
    # Processing: Add sources to the library with their citations, then reload the models' library.
    # Changed by: Claude Code
    # Date: 2026-12-11
    @app.post("/v1/library/add")
    def library_add():
        if not may_change_library():
            return jsonify(error_body(None, "FORBIDDEN", "changing the library needs X-Plovane-Admin-Token")), 403
        raw = body()
        report = library.add(
            specs_of(raw), per_source=int(raw.get("per_source") or library.PER_SOURCE),
            refresh=bool(raw.get("refresh")), dry_run=bool(raw.get("dry_run")),
        )
        if report["added"] and not report["dry_run"]:
            library_changed()
        return jsonify(report)

    # Input: none
    # Output: Response
    # Processing: Remove sources and every entry that came from them, then reload the models' library.
    # Changed by: Claude Code
    # Date: 2026-12-11
    @app.post("/v1/library/remove")
    def library_remove():
        if not may_change_library():
            return jsonify(error_body(None, "FORBIDDEN", "changing the library needs X-Plovane-Admin-Token")), 403
        report = library.remove(specs_of(body()))
        if report["removed"]:
            library_changed()
        return jsonify(report)

    # Input: none
    # Output: Response
    # Processing: The registry, plus what this process has loaded.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.get("/v1/models")
    def models():
        return jsonify({"models": registry.as_json(), "loaded": engine_of().status()})

    # Input: none
    # Output: Response
    # Processing: Liveness: answers without loading anything.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.get("/healthz")
    def healthz():
        return jsonify({"ok": True})

    # Input: none
    # Output: Response
    # Processing: §9.1 project in, §5.4 diagram out. B10 for connection 8.
    # Changed by: Sourish
    # Date: 2026-10-31
    @app.post("/v1/diagram/generate")
    def diagram_generate():
        raw = body()
        try:
            return jsonify(generate_diagram(raw))
        except ValueError as exc:
            raise ContractError(str(exc)) from None

    # Input: none
    # Output: Response
    # Processing: Readiness: models loaded and ranking a known pair right.
    # Changed by: Sourish
    # Date: 2026-10-22
    @app.get("/readyz")
    def readyz():
        engine = engine_of()
        ready, detail = engine.self_check()
        return jsonify({"ready": ready, "detail": detail}), 200 if ready else 503

    return app


# Input: argv (list[str] | None)
# Output: None
# Processing: Run the development server.
# Changed by: Sourish
# Date: 2026-10-22
def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Plovane model backend (development server)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8600)
    args = parser.parse_args(argv)
    # threaded=False: one request at a time per process (see module docstring).
    create_app().run(host=args.host, port=args.port, threaded=False)


if __name__ == "__main__":
    main()
