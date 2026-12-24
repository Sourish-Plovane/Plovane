"""The serving pipeline: request in, slim cards out.

Retrieval narrows the library to 1,000, Stage 1 cuts to 100, the cross-encoder
scores those precisely, Stage 3 combines everything and calibrates, the cutoff
decides what is good enough, and MMR removes the near-duplicates. What comes
back is a short ordered list of slim cards and nothing else.

Two rules from the spec are enforced here rather than left to callers. Every
recommendation logs the model version that produced it, so a regression can be
traced and rolled back -- that is :class:`ml.schemas.RecommendationLog`,
returned alongside every response. And the version never reaches the agent.
"""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from ml.config import (
    MMR_LAMBDA,
    MMR_LAMBDA_PLACEHOLDER_EMBEDDING,
    MMR_LAMBDA_SEMANTIC_EMBEDDING,
    RELEVANCE_CUTOFF,
    STAGE1_TOP_K,
)
from ml.ranking.features import FeatureContext, UsageIndex
from ml.ranking.mmr import maximal_marginal_relevance
from ml.ranking.stage1 import FeatureRanker, rank_stage1
from ml.ranking.stage3 import FinalRanker
from ml.retrieval.filters import FilterSpec
from ml.retrieval.service import RetrievalService
from ml.schemas import Candidate, RecommendationLog, Request, Response, SlimCard

NO_MATCH_REASON = "no entry above the relevance cutoff"

UNCALIBRATED_REASON = (
    "scores are uncalibrated: no relevance cutoff was applied, so these are the "
    "best available matches rather than matches known to be good"
)
"""Said out loud when the cutoff could not be enforced.

Without a fitted calibrator a score is an ordering, not a probability, and a
fixed cutoff on it rejects whatever it happens to reject. Applying 0.5 to the
uncalibrated sigmoid on this library passed every one of 100 candidates and
returned three confident results for a query about warp cores. Serving the
list and saying it is unfiltered is honest; serving it while reporting a
cutoff that never fired is not."""
"""Returned instead of a weak match, so the agent writes new code rather than
pasting something it will have to undo."""


NAME_BOOST = 0.0
"""Off. Swept 2026-12-16 on 120 gold queries and 16 common ones: any boost raised the common set's @1
(0.31 -> 0.56 at 0.1) but cut gold @1 (0.64 -> 0.37), because paraphrased queries often share a word with
a wrong entry's name. Kept as a setting for callers whose queries name the function."""
NAME_EXTRA = 5
"""On. Entries named for the query join the cross-encoder's shortlist: gold @1 and @5 0.633 -> 0.642,
common @5 0.56 -> 0.69, at about one extra second a query on CPU."""


# Input: none
# Output: str
# Processing: A unique id tying a response to the agent's later accept or reject.
# Changed by: Sourish
# Date: 2026-10-12
def new_query_id() -> str:
    """A unique id tying a response to the agent's later accept or reject.

    Deliberately wider than the spec's illustrative ``q_7f3a``: four hex
    characters is 65,536 values, and at the spec's projected volume -- roughly
    50 queries per user per day -- ids would start colliding within days.
    A collision does not just confuse a log line; it misattributes an accept
    to the wrong recommendation and poisons the rankers' training data.
    """
    return f"q_{secrets.token_hex(8)}"


CONFIG_LANGUAGES = frozenset({"yaml", "toml", "dockerfile"})
ECOSYSTEM_SHIFT = 0.15
"""Moved off a config template's score when it is built for another ecosystem than the query names (clojure.yml
for a Python CI). Template scores sit near 0.62 (Stage 1 alone orders them), so this drops the template below the
0.5 cutoff: a workflow for the wrong toolchain is not shown at all. There is no bonus for the right ecosystem: it
would lift a Django CI workflow over the compose file a "docker-compose ... for a Django app" asks for. Scores are
not calibrated yet, so the cutoff is not enforced: recommend drops these templates outright (drop_other_ecosystems)."""
COVERAGE_WEIGHT = 0.05
"""Added to a config template's score per share of the parts the request names (services, tools, steps) found in it:
a compose file with postgres, adminer and a backend beats a postgres-only one for a request naming all three. Light
by design: Stage 1 spreads templates by about 1e-4 uncalibrated, so this reorders them, but it is a third of the
ecosystem shift and cannot carry a template for another toolchain back in."""


# Input: request (Request)
# Output: bool
# Processing: Whether the search is only for configuration templates (CI workflows, Dockerfiles, TOML).
# Changed by: Claude Code
# Date: 2026-12-16
def config_only(request: Request) -> bool:
    """The cross-encoder never saw YAML or Dockerfiles: on 6 CI-workflow queries Stage 1 had the right
    template first or second every time and the cross-encoder pushed it to 4th-16th, scoring every
    candidate below zero. Config searches keep Stage 1's order."""
    languages = {lang.lower() for lang in request.project_context.languages}
    return bool(languages) and languages <= CONFIG_LANGUAGES


@dataclass(frozen=True)
class ModelVersions:
    """Which model produced a recommendation. Logged, never sent to the agent."""

    retrieval_embedding: str = "unversioned"
    stage1: str = "unversioned"
    cross_encoder: str = "none"
    stage3: str = "unversioned"
    calibrator: str = "none"

    # Input: none
    # Output: dict[str, str]
    # Processing: As dict
    # Changed by: Sourish
    # Date: 2026-10-12
    def as_dict(self) -> dict[str, str]:
        return {
            "retrieval_embedding": self.retrieval_embedding,
            "stage1": self.stage1,
            "cross_encoder": self.cross_encoder,
            "stage3": self.stage3,
            "calibrator": self.calibrator,
        }


@dataclass
class RecommendationPipeline:
    retrieval: RetrievalService
    stage1_ranker: FeatureRanker
    final_ranker: FinalRanker
    cross_encoder: object | None = None
    """A :class:`ml.ranking.cross_encoder.CrossEncoder`, or None.

    Optional so the stack is runnable without torch -- and because Stage 2 is
    the one stage that can be dropped under load. Stage 1 and Stage 3 still
    produce a usable ordering; it is simply less precise, which the logged
    version records.
    """

    usage_index: UsageIndex = field(default_factory=UsageIndex)
    global_acceptance_rate: float = 0.0
    cutoff: float = RELEVANCE_CUTOFF
    mmr_lambda: float | None = None
    """MMR relevance/diversity trade-off.

    None means auto-pick by embedding model: 0.7 when the embedding model is
    the hashing placeholder, 1.0 when it is a real encoder. Measured on 350
    queries after swapping UniXcoder in: 0.7 scored @3 39.7% / @10 49.1%, 1.0
    scored @3 58.3% / @10 78.9%. MMR's job is to clear near-duplicates and a
    real encoder does not produce them in the top 10."""
    stage1_top_k: int = STAGE1_TOP_K
    versions: ModelVersions = field(default_factory=ModelVersions)
    name_boost: float = NAME_BOOST
    """Added to an entry's final score when its name says what the query asks (see name_match)."""
    name_extra: int = NAME_EXTRA
    """Entries named for the query that join the cross-encoder's shortlist even below its cut."""
    name_counts: dict | None = None
    """How many library entries use each word (name_match.word_counts); set by the engine. None turns off promote_rare_names."""
    part_shares: dict | None = None
    """Share of config templates using each word (name_match.template_word_shares); set by the engine. A query word
    most templates carry (build, test, push, version) is not a part the request names; None counts every word."""

    # Input: none
    # Output: None
    # Processing: Resolve mmr_lambda from the embedding model when None
    # Changed by: Sourish
    # Date: 2026-10-14
    def __post_init__(self) -> None:
        from ml.retrieval.embedding import HashingEmbeddingModel
        from ml.ranking.stage3 import (
            LinearFinalRanker,
            STAGE3_HAND_WEIGHTS_PLACEHOLDER_EMBEDDING,
            STAGE3_HAND_WEIGHTS_SEMANTIC_EMBEDDING,
            STAGE3_HAND_WEIGHTS_WITH_CROSS_ENCODER,
        )

        placeholder = isinstance(self.retrieval.embedding_model, HashingEmbeddingModel)

        if self.mmr_lambda is None:
            object.__setattr__(
                self,
                "mmr_lambda",
                MMR_LAMBDA_PLACEHOLDER_EMBEDDING if placeholder else MMR_LAMBDA_SEMANTIC_EMBEDDING,
            )

        # Swap Stage 3's hand weights to the semantic-mode variant when the
        # encoder is strong, and to the cross-encoder variant when a trained
        # cross-encoder is scoring the shortlist. Only touches a
        # LinearFinalRanker that is still using the placeholder-mode weights;
        # a caller who supplied their own weights or a trained booster is
        # left alone.
        if not placeholder:
            model = self.final_ranker.model
            if (
                isinstance(model, LinearFinalRanker)
                and model.weights is STAGE3_HAND_WEIGHTS_PLACEHOLDER_EMBEDDING
            ):
                self.final_ranker.model = LinearFinalRanker(
                    weights=STAGE3_HAND_WEIGHTS_WITH_CROSS_ENCODER
                    if self.cross_encoder is not None
                    else STAGE3_HAND_WEIGHTS_SEMANTIC_EMBEDDING
                )

    # Input: request (Request), project_embedding (np.ndarray | None)
    # Output: FeatureContext
    # Processing: Feature context
    # Changed by: Sourish
    # Date: 2026-10-12
    def _feature_context(self, request: Request, project_embedding: np.ndarray | None) -> FeatureContext:
        return FeatureContext.build(
            usage_index=self.usage_index,
            project_embedding=project_embedding,
            global_acceptance_rate=self.global_acceptance_rate,
            installed_dependencies=request.project_context.dependencies,
            requester_id=request.requester_id,
        )

    # Input: query (str), candidates (Sequence[Candidate]), shortlist (list[Candidate])
    # Output: list[Candidate]
    # Processing: Mark every candidate's name match and add the best named ones Stage 1 cut to the shortlist.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def with_names(self, query: str, candidates: Sequence[Candidate], shortlist: list[Candidate]) -> list[Candidate]:
        """The shortlist plus the best few entries named for the query that Stage 1 left out."""
        from ml.ranking.name_match import name_match, query_words

        words = query_words(query)
        for c in candidates:
            c.name_match = name_match(c.entry.name, words)
        if not self.name_extra:
            return shortlist
        kept = {id(c) for c in shortlist}
        named = sorted((c for c in candidates if c.name_match == 1.0 and id(c) not in kept),
                       key=lambda c: -(c.stage1_score or 0.0))
        return shortlist + named[: self.name_extra]

    # Input: ordered (list[Candidate])
    # Output: list[Candidate]
    # Processing: Re-sort the final order with the name-match bonus added to each calibrated score.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def boost_names(self, ordered: list[Candidate]) -> list[Candidate]:
        """Re-sort with the name-match bonus; the stored scores move with it so the order and the numbers agree."""
        if not self.name_boost:
            return ordered
        for c in ordered:
            bonus = self.name_boost * getattr(c, "name_match", 0.0)
            if bonus:
                c.calibrated_score = min(1.0, (c.calibrated_score or 0.0) + bonus)
        return sorted(ordered, key=lambda c: (-(c.calibrated_score or 0.0), c.id))

    # Input: query (str), ordered (list[Candidate])
    # Output: list[Candidate]
    # Processing: Lower config templates built for another ecosystem than the query names, and re-sort.
    # Changed by: Claude
    # Date: 2026-12-21
    @staticmethod
    def fit_ecosystems(query: str, ordered: list[Candidate]) -> list[Candidate]:
        """"CI that runs pytest for a Python app": clojure.yml down and out."""
        from ml.ranking.name_match import ecosystem_fit, ecosystems

        if not ecosystems(query):
            return ordered
        moved = False
        for c in ordered:
            if (c.entry.language or "").lower() not in CONFIG_LANGUAGES:
                continue
            eco = ecosystem_fit(query, c.entry.name, c.entry.description or "")
            if eco < 0:
                c.calibrated_score = max(0.0, (c.calibrated_score or 0.0) - ECOSYSTEM_SHIFT)
                moved = True
        return sorted(ordered, key=lambda c: (-(c.calibrated_score or 0.0), c.id)) if moved else ordered

    # Input: query (str), ordered (list[Candidate])
    # Output: list[Candidate]
    # Processing: Raise config templates by the share of the parts the query names (services, tools) they contain, and re-sort.
    # Changed by: Claude
    # Date: 2026-12-21
    def cover_parts(self, query: str, ordered: list[Candidate]) -> list[Candidate]:
        """"docker compose with postgres, adminer and a backend service": the full compose file over a postgres-only one."""
        from ml.ranking.name_match import MIN_PARTS, parts_covered, requested_parts

        if len(requested_parts(query, self.part_shares)) < MIN_PARTS:
            return ordered
        shares = {c.id: parts_covered(query, f"{c.entry.name} {c.entry.description or ''} {getattr(c.entry, 'code', '') or ''}",
                                      self.part_shares)
                  for c in ordered if (c.entry.language or "").lower() in CONFIG_LANGUAGES}
        if len(set(shares.values())) < 2:
            return ordered  # every template covers as much: nothing to tell them apart by
        for c in ordered:
            if c.id in shares:
                c.calibrated_score = min(1.0, (c.calibrated_score or 0.0) + COVERAGE_WEIGHT * shares[c.id])
        return sorted(ordered, key=lambda c: (-(c.calibrated_score or 0.0), c.id))

    # Input: query (str), ordered (list[Candidate])
    # Output: list[Candidate]
    # Processing: Leave out config templates built for another ecosystem than the query names: never shown to the agent.
    # Changed by: Claude
    # Date: 2026-12-21
    @staticmethod
    def drop_other_ecosystems(query: str, ordered: list[Candidate]) -> list[Candidate]:
        """A PHP Dockerfile for "Dockerfile for a Node.js web server" sat third at 0.47, below the 0.5 cutoff that
        uncalibrated scores do not enforce: its tokens were paid for and it could only mislead."""
        from ml.ranking.name_match import ecosystem_fit, ecosystems

        if not ecosystems(query):
            return ordered
        return [c for c in ordered if (c.entry.language or "").lower() not in CONFIG_LANGUAGES
                or ecosystem_fit(query, c.entry.name, c.entry.description or "") >= 0]

    # Input: ordered (list[Candidate])
    # Output: list[Candidate]
    # Processing: Put first an entry whose whole name is a rare word of the query, unless the cross-encoder rejects it.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def promote_rare_names(self, ordered: list[Candidate]) -> list[Candidate]:
        """"debounce a function" and an entry named debounce: that is the answer, however thin its description.

        Only names made of words few entries use (debounce, memoize, throttle), so a common name like
        read or request never jumps the queue; and only when the cross-encoder's raw score is not
        negative, its own sign that the code does not do what was asked."""
        from ml.ranking.name_match import rare_name
        from ml.schemas import FIT_POSSIBLE

        if not self.name_counts:
            return ordered
        for index, c in enumerate(ordered):
            if getattr(c, "name_match", 0.0) == 1.0 and rare_name(c.entry.name, self.name_counts) and \
                    (c.cross_encoder_score is None or c.cross_encoder_score >= FIT_POSSIBLE):
                if index:
                    top = ordered[0].calibrated_score or 0.0
                    c.calibrated_score = max(c.calibrated_score or 0.0, min(1.0, top + 1e-4))
                    return [c] + ordered[:index] + ordered[index + 1:]
                return ordered
        return ordered

    # Input: query (str), cards (tuple[SlimCard, ...])
    # Output: tuple[SlimCard, ...]
    # Processing: A strong fit that shares no specific word with the query becomes possible: check before using it.
    # Changed by: Claude Code
    # Date: 2026-12-16
    @staticmethod
    def check_fit(query: str, cards: tuple[SlimCard, ...]) -> tuple[SlimCard, ...]:
        """The cross-encoder is sure of wrong answers to everyday queries (debounce -> after); on 17 such
        queries every wrong strong shared no word with the query. Demoting costs little: the signature is
        on the same line."""
        from dataclasses import replace

        from ml.ranking.name_match import shares_words

        return tuple(replace(card, fit="possible") if card.fit == "strong" and
                     not shares_words(query, card.name, card.description or "") else card for card in cards)

    # Input: request (Request), filters (FilterSpec | None), project_embedding (np.ndarray | None)
    # Output: tuple[Response, RecommendationLog]
    # Processing: Recommend: retrieve, rank, weigh config templates by parts covered and ecosystem, apply the cutoff and MMR.
    # Changed by: Claude
    # Date: 2026-12-21
    def recommend(
        self,
        request: Request,
        *,
        filters: FilterSpec | None = None,
        project_embedding: np.ndarray | None = None,
    ) -> tuple[Response, RecommendationLog]:
        query_id = new_query_id()

        retrieved = self.retrieval.retrieve(request, filters=filters)
        ctx = self._feature_context(request, project_embedding)

        shortlist = rank_stage1(retrieved.candidates, ctx, self.stage1_ranker, top_k=self.stage1_top_k)
        shortlist = self.with_names(request.query, retrieved.candidates, shortlist)

        if self.cross_encoder is not None and shortlist and not config_only(request):
            self.cross_encoder.score_candidates(retrieved.query.cross_encoder_text, shortlist)

        ordered = self.promote_rare_names(self.fit_ecosystems(
            request.query, self.cover_parts(request.query, self.boost_names(self.final_ranker.rank(shortlist, ctx)))))
        ordered = self.drop_other_ecosystems(request.query, ordered)

        # The cutoff is only meaningful once the scores are calibrated. Before
        # then it is applied to a sigmoid whose range never reaches it, so it
        # filters nothing while appearing to -- the worst of both. Skip it and
        # say so instead.
        cutoff_enforced = self.final_ranker.is_calibrated
        if cutoff_enforced:
            above_cutoff = [c for c in ordered if (c.calibrated_score or 0.0) >= self.cutoff]
        else:
            above_cutoff = list(ordered)

        # MMR runs after the cutoff, not before: diversifying first would let a
        # distinct-but-irrelevant entry into the list, and the cutoff is the
        # promise that nothing weak is returned.
        selected = maximal_marginal_relevance(above_cutoff, k=request.k, lambda_=self.mmr_lambda)

        cards = tuple(
            SlimCard.from_candidate(c, c.calibrated_score or 0.0, score_is_calibrated=cutoff_enforced)
            for c in selected
        )
        cards = self.check_fit(request.query, cards)
        if not cards:
            reason = NO_MATCH_REASON if cutoff_enforced else UNCALIBRATED_REASON
        else:
            reason = None if cutoff_enforced else UNCALIBRATED_REASON
        response = Response(
            query_id=query_id,
            results=cards,
            reason=reason,
            cutoff_enforced=cutoff_enforced,
        )
        log = RecommendationLog(
            query_id=query_id,
            model_versions=self.versions.as_dict(),
            query=request.query,
            project_context=request.project_context,
            candidates_retrieved=len(retrieved.candidates),
            returned=tuple(card.id for card in cards),
            scores=tuple(card.score for card in cards),
            cutoff=self.cutoff,
            cutoff_enforced=cutoff_enforced,
        )
        return response, log

    # Input: request (Request), candidates (Sequence[Candidate]), project_embedding (np.ndarray | None)
    # Output: list[Candidate]
    # Processing: Run the ranking stages over a fixed candidate set.
    # Changed by: Claude
    # Date: 2026-12-21
    def rank_only(
        self,
        request: Request,
        candidates: Sequence[Candidate],
        *,
        project_embedding: np.ndarray | None = None,
    ) -> list[Candidate]:
        """Run the ranking stages over a fixed candidate set.

        For evaluation: it measures ranking against a frozen retrieval result,
        so a ranking change cannot be credited for a retrieval improvement or
        blamed for a retrieval regression.
        """
        ctx = self._feature_context(request, project_embedding)
        shortlist = rank_stage1(list(candidates), ctx, self.stage1_ranker, top_k=self.stage1_top_k)
        shortlist = self.with_names(request.query, list(candidates), shortlist)
        if self.cross_encoder is not None and shortlist and not config_only(request):
            from ml.retrieval.query import build_query

            self.cross_encoder.score_candidates(build_query(request).cross_encoder_text, shortlist)
        return self.promote_rare_names(self.fit_ecosystems(
            request.query, self.cover_parts(request.query, self.boost_names(self.final_ranker.rank(shortlist, ctx)))))
