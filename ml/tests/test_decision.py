"""The use / check / write decision weighed on each search."""

from ml.serving.decision import decide, p_right

BIG = "\n".join(f"    line_{i} = compute({i})" for i in range(25))
TINY = "def add(a, b):\n    return a + b\n"


# Input: none
# Output: None
# Processing: A strong, sizeable, on-topic result is used; a tiny one is cheaper to write.
# Changed by: Claude Code
# Date: 2026-12-16
def test_strong_results_are_used_unless_tiny():
    big = {"block_id": "x:retry_call", "name": "retry_call", "comments": "Retry a call with backoff.", "fit": "strong",
           "code": BIG}
    assert decide("retry a function with exponential backoff", [big])["do"] == "use"
    tiny = {**big, "code": TINY}
    assert decide("retry a function with exponential backoff", [tiny])["do"] == "write"


# Input: none
# Output: None
# Processing: An uncertain result is checked first; a weak one, or one beaten by a short idea of the agent's own, is not used.
# Changed by: Claude Code
# Date: 2026-12-16
def test_uncertain_results_are_checked_and_own_ideas_win():
    maybe = {"block_id": "x:partition", "name": "partition", "comments": "Split an iterable into chunks.",
             "fit": "possible", "code": BIG}
    assert decide("split a list into chunks", [maybe])["do"] == "check"
    assert decide("split a list into chunks", [maybe], own_lines=3)["do"] == "write"
    weak = {**maybe, "fit": "weak"}
    assert decide("split a list into chunks", [weak])["do"] == "write"
    assert decide("anything", [])["do"] == "write"


# Input: none
# Output: None
# Processing: The chance of being right falls with no shared words and for unchecked GitHub finds, and rises for an exact rare name.
# Changed by: Claude Code
# Date: 2026-12-16
def test_p_right_signals():
    card = {"name": "make_str", "comments": "Converts a value into a valid string.", "fit": "possible"}
    assert p_right("slugify a string", card) < p_right("convert a value to a string", card)
    assert p_right("debounce a function", {"name": "debounce", "fit": "possible"}) >= 0.9
    assert p_right("debounce a function", {"name": "debounce", "fit": "strong", "from": "github"}) == 0.15
    assert p_right("check an email address", {"name": "set_address", "fit": "possible", "from": "github"}) == 0.10
    assert p_right("check an email address", {"name": "parse_port", "fit": "possible", "from": "github"}) == 0.0


# Input: none
# Output: None
# Processing: A strong result that shares only a common word with the request is checked, not used; a rare shared word or its own name keeps "use".
# Changed by: Claude Code
# Date: 2026-12-16
def test_common_words_only_is_checked():
    counts = {"validate": 43, "isbn": 0, "ssn": 2, "retry": 6, "call": 50}
    wrong = {"name": "fr_ssn", "fit": "strong", "description": "Validate a French social security number.", "lines": 30}
    assert decide("validate an ISBN-13 number", [wrong], counts=counts)["do"] != "use"  # checked, or written: ISBN is absent
    assert decide("validate an ISBN-13 number", [wrong])["do"] == "use"  # without counts nothing changes
    right = {"name": "retry_call", "fit": "strong", "description": "Retry a call with backoff.", "lines": 30}
    assert decide("retry a function with exponential backoff", [right], counts=counts)["do"] == "use"


# Input: none
# Output: None
# Processing: Between equally likely results the advice names the higher-ranked one, not the longest.
# Changed by: Claude Code
# Date: 2026-12-16
def test_advice_keeps_rank_order():
    first = {"name": "format_bytes", "block_id": "a:format_bytes", "fit": "strong", "description": "Format bytes.", "lines": 12}
    longer = {"name": "bytes2human", "block_id": "b:bytes2human", "fit": "strong", "description": "Bytes to human.", "lines": 40}
    assert decide("format bytes as human readable size", [first, longer])["id"] == "a:format_bytes"


class _Engine:
    """A stand-in engine with two library results and no live sources."""
    entries = []
    pipeline = None

    # Input: query (str), **kw
    # Output: dict
    # Processing: Return one strong and one weak card, like the library would.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def search(self, query, **kw):
        return {"ok": True, "error": None, "data": {"recommendations": [
            {"block_id": "lib:retry_call", "name": "retry_call", "signature": "(f, tries)", "comments": "Retry a call.",
             "license": "MIT", "fit": "strong"},
            {"block_id": "lib:other", "name": "other", "signature": "()", "comments": "Unrelated.", "license": "MIT",
             "fit": "weak"}]}}


# Input: monkeypatch
# Output: None
# Processing: A brief reply carries only the advised result (none when the advice is to write it), and no null error.
# Changed by: Claude Code
# Date: 2026-12-16
def test_brief_reply_carries_only_the_advised_result(monkeypatch):
    from ml.serving import federated

    monkeypatch.setenv("PLOVANE_LIVE", "0")
    out = federated.search("retry a call", engine=_Engine(), user="t")
    assert [r["id"] for r in out["data"]["recommendations"]] == [out["data"]["advice"]["id"]] == ["lib:retry_call"]
    assert "error" not in out
    full = federated.search("retry a call", engine=_Engine(), user="t", brief=False)
    assert len(full["data"]["recommendations"]) == 2


# Input: monkeypatch
# Output: None
# Processing: With a path, a "use" advice is written straight into the file and reported as data.written; without one nothing is written.
# Changed by: Claude Code
# Date: 2026-12-16
def test_search_with_a_path_writes_the_advised_helper(monkeypatch):
    from ml.serving import federated

    monkeypatch.setenv("PLOVANE_LIVE", "0")
    calls = []
    monkeypatch.setattr(federated, "use", lambda block_id, path, user=None: calls.append((block_id, path)) or
                        {"name": "retry_call", "signature": "(f, tries)", "path": path})
    out = federated.search("retry a call", engine=_Engine(), user="t", path="app/net.py")
    assert calls == [("lib:retry_call", "app/net.py")]
    assert out["data"]["written"] == {"name": "retry_call", "signature": "(f, tries)", "path": "app/net.py"}
    calls.clear()
    assert "written" not in federated.search("retry a call", engine=_Engine(), user="t")["data"] and calls == []


# Input: none
# Output: None
# Processing: A strong result that carries neither of the request's two rarest words is advised against; one that carries a rare word (or a word sharing its first five letters) is still used.
# Changed by: Claude Code
# Date: 2026-12-18
def test_results_missing_the_key_words_are_written_instead():
    counts = {"convert": 80, "integer": 20, "float": 25, "truncate": 7, "string": 90, "character": 30,
              "add": 34}
    off = {"name": "float_to_255", "fit": "strong", "description": "Converts a float to an integer from 0 to 255.",
           "lines": 30}
    assert decide("convert an integer to a Roman numeral", [off], counts=counts)["do"] == "write"
    near = {"name": "ellipsize", "fit": "strong", "description": "Shorten text to at most max_len characters.",
            "lines": 30}
    assert decide("truncate a string to n characters and add an ellipsis", [near], counts=counts)["do"] == "use"


# Input: none
# Output: None
# Processing: Covered languages are those with at least COVERED_MIN library functions, config templates aside.
# Changed by: Claude Code
# Date: 2026-12-18
def test_covered_languages_need_enough_functions(tmp_path):
    import json

    from ml.serving import engine

    rows = [{"language": "python"}] * engine.COVERED_MIN + [{"language": "go"}] * (engine.COVERED_MIN - 1) + \
        [{"language": "yaml"}] * engine.COVERED_MIN
    library = tmp_path / "entries.jsonl"
    library.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    assert engine.covered_languages(library) == ["python"]
    assert engine.covered_languages(tmp_path / "missing.jsonl") == []


# Input: none
# Output: None
# Processing: Functions named like tests are recognised (and so never offered); ordinary names that merely start with "test" letters are not.
# Changed by: Claude Code
# Date: 2026-12-18
def test_test_functions_are_recognised():
    from ml.serving.engine import TEST_NAME

    assert all(TEST_NAME.match(n) for n in ("test_cacheduuid", "testParse", "TestClient", "Test_x"))
    assert not any(TEST_NAME.match(n) for n in ("testify", "tester", "attest", "uuid4"))


# Input: none
# Output: None
# Processing: A function named for a grammar word of the request (once in "at most once per interval") is not named for it, so missing the request's key words makes the advice "write".
# Changed by: Claude Code
# Date: 2026-12-18
def test_grammar_words_do_not_name_a_result():
    counts = {"throttle": 3, "interval": 3, "once": 17, "runs": 103}
    once = {"name": "once", "fit": "strong", "description": "Decorator that runs a function only one time.", "lines": 30}
    assert decide("throttle a function so it runs at most once per interval", [once], counts=counts)["do"] == "write"


# Input: none
# Output: None
# Processing: A result lacking the request's own rare word (email) is written instead, and a yes-or-no check (is_uuid, uuid_validator) is not offered for a request to make something; it still is for a request to check.
# Changed by: Claude Code
# Date: 2026-12-18
def test_rare_word_and_wrong_kind_are_written_instead():
    counts = {"email": 7, "addres": 14, "valid": 40, "uuid": 6, "generate": 30, "random": 22, "version": 40,
              "whether": 60, "check": 80}
    bsc = {"name": "bsc_address", "fit": "strong", "description": "Return whether the value is a valid binance address.",
           "lines": 30}
    assert decide("check whether a string is a valid email address", [bsc], counts=counts)["do"] == "write"
    for name in ("is_uuid", "uuid_validator"):
        card = {"name": name, "fit": "strong", "description": "Check the argument is a valid UUID.", "lines": 30}
        assert decide("generate a random version 4 UUID string", [card], counts=counts)["do"] == "write"
        assert decide("check whether a string is a valid UUID", [card], counts=counts)["do"] == "use"


# Input: none
# Output: None
# Processing: A result named for the request is advised over a higher-ranked one that is only as likely.
# Changed by: Claude Code
# Date: 2026-12-18
def test_named_result_beats_a_higher_ranked_one():
    first = {"block_id": "a", "name": "escape_control_codes", "fit": "strong", "lines": 30,
             "description": "Replace control codes with their escaped equivalent in the text."}
    named = {"block_id": "b", "name": "escape_html", "fit": "strong", "lines": 30, "description": "Escape html."}
    assert decide("escape HTML special characters in a string", [first, named])["id"] == "b"


# Input: none
# Output: None
# Processing: A result whose two-word name is all in the request counts even when ranked below the first k; a one-word name (remove) does not.
# Changed by: Claude Code
# Date: 2026-12-20
def test_named_in_full_needs_two_name_words():
    from ml.serving.federated import named_in_full

    query = "escape HTML special characters in a string"
    assert named_in_full(query, {"name": "escape_html", "fit": "strong"})
    assert not named_in_full(query, {"name": "escape_html", "fit": "weak"})
    assert not named_in_full("remove duplicates from a list", {"name": "remove", "fit": "strong"})
    assert not named_in_full(query, {"name": "escape_control_codes", "fit": "strong"})


TEMPLATE = "\n".join(f"      - run: step {i:02d} --opt-abcd" for i in range(34))  # about 310 tokens
LONG_TEMPLATE = "\n".join(f"      - run: step {i:02d} --opt-abcd" for i in range(150))  # about 1,400 tokens


# Input: none
# Output: None
# Processing: A config template must be read and adapted even when it fits, so a possible fit for a short config is written by hand, while a strong one for a long config is still taken.
# Changed by: Claude
# Date: 2026-12-21
def test_templates_pay_for_reading_and_adapting():
    from ml.serving.decision import is_template, weigh

    query = "CI workflow that runs pytest on every push"
    card = {"block_id": "t:pytest-ci.yml", "name": "pytest-ci.yml", "language": "yaml", "fit": "possible",
            "comments": "GitHub Actions workflow: runs pytest on push", "code": TEMPLATE}
    assert is_template(card) and not is_template({"language": "python"})
    assert decide(query, [card], own_lines=25)["do"] == "write"
    as_code = weigh(query, {**card, "language": "python"}, own_lines=25)
    assert as_code["action"] == "check"  # the same numbers for a function would be checked: the template costs more
    strong = {**card, "fit": "strong"}
    assert decide(query, [strong], own_lines=60)["do"] in ("use", "check")


# Input: none
# Output: None
# Processing: The config size the server tells agents to type by hand is where a certain template only breaks even after search, use, read and Edits.
# Changed by: Claude
# Date: 2026-12-21
def test_template_min_lines_is_the_break_even():
    from ml.serving import decision as d

    # Input: lines (int)
    # Output: float
    # Processing: Priced tokens a certainly-right template of the file's length saves after search, use, read and Edits.
    # Changed by: Claude
    # Date: 2026-12-21
    def margin(lines):
        own = d.TOKENS_PER_LINE * lines
        cost = d.SEARCH_COST + d.USE_COST + own + d.EDIT_QUOTES * d.TEMPLATE_ADAPT_SHARE * d.OUTPUT_PRICE * own
        return d.OUTPUT_PRICE * own - cost

    assert margin(d.TEMPLATE_MIN_LINES - 1) < 0 <= margin(d.TEMPLATE_MIN_LINES)
    import pathlib
    server = pathlib.Path(__file__).resolve().parents[2] / "backend" / "mcp_server" / "server.py"
    assert "template_lines=TEMPLATE_MIN_LINES" in server.read_text()


# Input: none
# Output: None
# Processing: Ecosystem words are read from queries and template descriptions; a template for another ecosystem conflicts, one for the same matches, one naming none is neutral.
# Changed by: Claude
# Date: 2026-12-21
def test_template_ecosystems_are_read_from_words():
    from ml.ranking.name_match import ecosystem_fit, ecosystems, is_file_name, name_match, query_words

    assert ecosystems("CI that runs pytest and flake8 on every push for a Python app") == {"python"}
    assert ecosystems("build and test a Node.js project on several Node versions in CI") == {"node"}
    assert ecosystems("docker compose with postgres, adminer and a backend service") == set()
    query = "CI that runs pytest and flake8 on every push for a Python app"
    assert ecosystem_fit(query, "clojure.yml", "GitHub Actions workflow: Clojure CI; runs lein.") == -1
    assert ecosystem_fit(query, "python-app.yml", "GitHub Actions workflow: Python application; runs pytest") == 1
    assert ecosystem_fit(query, "compose.yml", "Docker Compose file; services db, backend.") == 0
    assert ecosystem_fit("Dockerfile for a Node.js web server", "Dockerfile",
                         "Dockerfile; built from php:${PHP_VERSION}-apache") == -1
    # A config file's kind ("Dockerfile", "ci.yml") is not a name for the request: every template of that kind has it.
    assert is_file_name("backend/Dockerfile") and is_file_name("ci.yml") and not is_file_name("parse_yaml")
    assert name_match("Dockerfile", query_words("Dockerfile for a Node.js web server")) == 0.0
    assert name_match("parse_yaml", query_words("parse yaml text")) == 1.0


# Input: none
# Output: None
# Processing: A CI template for another ecosystem (clojure.yml for a Python CI) is never advised, the matching one is, and with nothing fitting the advice is write.
# Changed by: Claude
# Date: 2026-12-21
def test_template_for_another_ecosystem_is_not_advised():
    query = "CI that runs pytest and flake8 on every push for a Python app"
    clojure = {"block_id": "t:clojure.yml", "name": "clojure.yml", "language": "yaml",
               "description": "GitHub Actions workflow: Clojure CI; on push, pull_request; uses checkout; runs lein.",
               "code": "\n".join(f"line {i}" for i in range(9))}
    python = {"block_id": "t:python-app.yml", "name": "python-app.yml", "language": "yaml",
              "description": "GitHub Actions workflow: Python application; uses setup-python; runs python, pytest",
              "code": TEMPLATE}
    assert p_right(query, clojure) == 0.03
    assert decide(query, [python, clojure], own_lines=30).get("id") != "t:clojure.yml"
    assert decide(query, [clojure], own_lines=30)["do"] == "write"
    assert decide(query, [clojure, {**python, "code": LONG_TEMPLATE}], own_lines=150)["id"] == "t:python-app.yml"
    node = "build and test a Node.js project on several Node versions in CI"
    node_ci = {**python, "block_id": "t:node.js.yml", "name": "node.js.yml",
               "description": "GitHub Actions workflow: Node.js CI; uses setup-node; runs npm"}
    assert p_right(node, node_ci, {"several": 1, "version": 2}) >= 0.45  # the toolchain matches: at least possible


# Input: none
# Output: None
# Processing: The ranking drops config templates for another ecosystem below the rest and leaves functions and ecosystem-free queries alone.
# Changed by: Claude
# Date: 2026-12-21
def test_ranking_moves_other_ecosystem_templates_down():
    from types import SimpleNamespace

    from ml.ranking.pipeline import RecommendationPipeline

    # Input: cid (str), name (str), description (str), language (str)
    # Output: SimpleNamespace
    # Processing: A stand-in ranked candidate with a calibrated score of 0.62.
    # Changed by: Claude
    # Date: 2026-12-21
    def cand(cid, name, description, language="yaml"):
        entry = SimpleNamespace(name=name, description=description, language=language)
        return SimpleNamespace(id=cid, entry=entry, calibrated_score=0.62)

    ranked = [cand("a", "clojure.yml", "Clojure CI; runs lein"), cand("b", "python-app.yml", "Python application"),
              cand("c", "go_helper", "a python helper for go", language="python")]
    out = RecommendationPipeline.fit_ecosystems("CI for a Python app", ranked)
    assert [c.id for c in out] == ["b", "c", "a"] and out[2].calibrated_score < 0.5
    same = [cand("a", "clojure.yml", "Clojure CI"), cand("b", "compose.yml", "services db")]
    assert RecommendationPipeline.fit_ecosystems("docker compose with postgres", same) == same


# Input: none
# Output: None
# Processing: A result saves at most the lines it provides: a short template or helper for a long file is written, a full-length one is still checked.
# Changed by: Claude
# Date: 2026-12-21
def test_saving_is_capped_at_the_results_own_size():
    from ml.serving.decision import code_tokens, weigh

    query = "CI workflow that runs pytest on every push"
    short = {"block_id": "t:pytest-ci.yml", "name": "pytest-ci.yml", "language": "yaml", "fit": "possible",
             "comments": "GitHub Actions workflow: runs pytest on push",
             "code": "\n".join(f"      - run: step {i:02d}" for i in range(6))}
    full = {**short, "code": LONG_TEMPLATE}
    assert weigh(query, short, own_lines=150)["action"] == "write"  # 6 lines cannot save a 150-line file
    assert weigh(query, full, own_lines=150)["action"] == "check"
    assert weigh(query, full, own_lines=60)["action"] == "write"  # at 45%, 60 saved lines do not pay for a 150-line read
    # The saving is the same whether the agent would write 60 lines or 600: only the template's lines are saved.
    assert weigh(query, full, own_lines=600)["saves"] == weigh(query, full, own_lines=10 ** 4)["saves"]
    helper = {"block_id": "x:partition", "name": "partition", "comments": "Split an iterable into chunks.",
              "fit": "possible", "code": BIG}
    big = weigh("split a list into chunks", helper, own_lines=10 ** 4)
    assert big["saves"] == weigh("split a list into chunks", helper, own_lines=code_tokens(helper))["saves"]
    small = {**helper, "code": "def partition(xs, n):\n    return [xs[i:i + n] for i in range(0, len(xs), n)]\n"}
    assert weigh("split a list into chunks", small, own_lines=200)["action"] == "write"
