"""Config templates: ones for another ecosystem are left out of replies, and ones covering more of the parts a
request names (services, tools) rank first."""

from types import SimpleNamespace

from ml.ranking.name_match import MIN_PARTS, parts_covered, requested_parts, template_word_shares
from ml.ranking.pipeline import RecommendationPipeline

COMPOSE_QUERY = "docker compose with postgres, adminer and a backend service"
SMALL_COMPOSE = "services:\n  postgres:\n    image: postgres:18\n    ports:\n      - \"5431:5432\"\n"
FULL_COMPOSE = SMALL_COMPOSE + "".join(
    f"  {name}:\n    image: {image}\n    depends_on:\n      - postgres\n    environment:\n      - KEY_{i}=value\n"
    for i, (name, image) in enumerate([("adminer", "adminer"), ("backend", "backend:latest")] * 6))


# Input: cid (str), name (str), description (str), code (str), language (str), score (float)
# Output: SimpleNamespace
# Processing: A stand-in ranked candidate carrying an entry and a calibrated score.
# Changed by: Claude
# Date: 2026-12-21
def cand(cid, name, description, code="", language="yaml", score=0.62):
    entry = SimpleNamespace(name=name, description=description, code=code, language=language)
    return SimpleNamespace(id=cid, entry=entry, calibrated_score=score)


# Input: none
# Output: None
# Processing: The parts of a request are its specific words, without file-kind words or ones most templates carry.
# Changed by: Claude
# Date: 2026-12-21
def test_requested_parts_leave_out_kind_and_common_words():
    parts = requested_parts(COMPOSE_QUERY)
    assert {"adminer", "backend"} <= parts and not parts & {"docker", "compose", "with", "and"}
    shares = {"backend": 0.07, "service": 0.5, "adminer": 0.01}
    assert "backend" not in requested_parts(COMPOSE_QUERY, shares) and "adminer" in requested_parts(COMPOSE_QUERY, shares)
    assert parts_covered(COMPOSE_QUERY, FULL_COMPOSE) > parts_covered(COMPOSE_QUERY, SMALL_COMPOSE) > 0
    assert parts_covered("Dockerfile for a Flask app", "FROM python") == 0.0  # fewer than MIN_PARTS parts: not scored
    assert MIN_PARTS == 2


# Input: none
# Output: None
# Processing: Template word shares count config templates only, by name, description and code.
# Changed by: Claude
# Date: 2026-12-21
def test_template_word_shares_count_templates_only():
    entries = [SimpleNamespace(name="compose.yml", description="", code="adminer", language="yaml"),
               SimpleNamespace(name="Dockerfile", description="", code="FROM node", language="dockerfile"),
               SimpleNamespace(name="adminer_util", description="adminer", code="", language="python")]
    shares = template_word_shares(entries)
    assert shares["adminer"] == 0.5 and shares["node"] == 0.5
    assert template_word_shares([]) == {}


# Input: none
# Output: None
# Processing: A compose file with every requested service outranks a postgres-only one; functions and requests naming one part are left alone.
# Changed by: Claude
# Date: 2026-12-21
def test_cover_parts_puts_the_fuller_template_first():
    pipe = SimpleNamespace(part_shares=None)
    ranked = [cand("small", "docker/docker-compose.yaml", "Docker Compose file; services postgres.", SMALL_COMPOSE),
              cand("full", "compose.yml", "Docker Compose file; services db, adminer, backend.", FULL_COMPOSE, score=0.6199),
              cand("fn", "adminer_backend", "a python helper", language="python", score=0.6198)]
    out = RecommendationPipeline.cover_parts(pipe, COMPOSE_QUERY, ranked)
    assert [c.id for c in out][:2] == ["full", "small"] and out[-1].calibrated_score == 0.6198
    assert out[0].calibrated_score - 0.6199 <= 0.05 + 1e-9  # light: never more than the weight
    one = [cand("a", "Dockerfile", "built from node"), cand("b", "Dockerfile", "built from python", score=0.6)]
    assert RecommendationPipeline.cover_parts(pipe, "Dockerfile for a Flask app", one) == one


# Input: none
# Output: None
# Processing: Templates for another ecosystem are dropped from what is returned; neutral templates, functions and ecosystem-free requests are kept.
# Changed by: Claude
# Date: 2026-12-21
def test_other_ecosystem_templates_are_dropped():
    ranked = [cand("node", "Dockerfile", "Dockerfile; built from node:20"),
              cand("php", "Dockerfile", "Dockerfile; built from php:8-apache", language="dockerfile", score=0.47),
              cand("bare", "Dockerfile", "Dockerfile; built from alpine", language="dockerfile"),
              cand("fn", "php_escape", "a php helper", language="javascript")]
    out = RecommendationPipeline.drop_other_ecosystems("Dockerfile for a Node.js web server", ranked)
    assert [c.id for c in out] == ["node", "bare", "fn"]
    assert RecommendationPipeline.drop_other_ecosystems("docker compose with postgres", ranked) == ranked


# Input: monkeypatch
# Output: None
# Processing: End to end on a placeholder engine: a Node.js Dockerfile search never returns the PHP one, and the full compose file ranks first.
# Changed by: Claude
# Date: 2026-12-21
def test_search_leaves_out_other_ecosystems_and_ranks_coverage(monkeypatch):
    from ml.retrieval.embedding import HashingEmbeddingModel
    from ml.schemas import Entry, EntryType
    from ml.serving.engine import Engine

    monkeypatch.setenv("PLOVANE_LIVE", "0")
    # Input: eid (str), name (str), description (str), code (str), language (str)
    # Output: Entry
    # Processing: A config template entry for the test library.
    # Changed by: Claude
    # Date: 2026-12-21
    def entry(eid, name, description, code, language):
        return Entry(id=eid, type=EntryType.TEMPLATE, name=name, description=description, category="config",
                     language=language, code=code)

    entries = [entry("t:php", "Dockerfile", "Dockerfile; built from php:8-apache", "FROM php:8-apache\n", "dockerfile"),
               entry("t:node", "Dockerfile", "Dockerfile; built from node:20", "FROM node:20\nRUN npm ci\n", "dockerfile"),
               entry("t:small", "docker/docker-compose.yaml", "Docker Compose file; services postgres.", SMALL_COMPOSE, "yaml"),
               entry("t:full", "compose.yml", "Docker Compose file; services db, adminer, backend.", FULL_COMPOSE, "yaml")]
    # Workflows that name none of the services, so postgres, adminer and backend are rare among templates, as in the library.
    entries += [entry(f"t:ci{i}", f"ci-{i}.yml", "GitHub Actions workflow; runs make", "on: push\njobs: {}\n", "yaml")
                for i in range(40)]
    model = HashingEmbeddingModel()
    for e, vector in zip(entries, model.encode_entries(entries)):
        e.embedding = vector
    engine = Engine(entries=entries, embedding_model=model)
    ids = [r["block_id"] for r in engine.search("Dockerfile for a Node.js web server", language="dockerfile", k=5)
           ["data"]["recommendations"]]
    assert "t:php" not in ids and "t:node" in ids
    ids = [r["block_id"] for r in engine.search(COMPOSE_QUERY, language="yaml", k=5)["data"]["recommendations"]]
    assert ids[0] == "t:full"


# Input: none
# Output: None
# Processing: The postgres-only compose cannot save a 40-line compose file, so it is written by hand and never advised over the full compose, which saves more.
# Changed by: Claude
# Date: 2026-12-21
def test_short_compose_is_not_credited_with_the_whole_file():
    from ml.serving.decision import decide, weigh

    card = {"block_id": "t:small", "name": "docker/docker-compose.yaml", "language": "yaml", "fit": "possible",
            "description": "Docker Compose file; services postgres.", "code": SMALL_COMPOSE}
    full = {**card, "block_id": "t:full", "name": "compose.yml", "code": FULL_COMPOSE,
            "description": "Docker Compose file; services db, adminer, backend."}
    assert weigh(COMPOSE_QUERY, card, own_lines=40)["action"] == "write"
    assert decide(COMPOSE_QUERY, [card], own_lines=40)["do"] == "write"
    assert weigh(COMPOSE_QUERY, full, own_lines=40)["saves"] >= weigh(COMPOSE_QUERY, card, own_lines=40)["saves"]
    assert decide(COMPOSE_QUERY, [card, full], own_lines=40).get("id") != "t:small"
