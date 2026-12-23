"""The summary eval's labels (ml/evaluation/whiteboard_accuracy/summaries.py): well formed, dev and held-out kept apart."""

from __future__ import annotations

import re

from ml.evaluation.whiteboard_accuracy import heldout, summaries


# Input: none
# Output: None
# Processing: Every dev label has a path, a compiling must regex its own gold line matches, and no file is in both dev and held-out.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_dev_labels_are_well_formed_and_apart_from_heldout():
    paths = [label["path"] for label in summaries.LABELS]
    assert len(paths) == len(set(paths))
    assert not set(paths) & {label["path"] for label in heldout.HELDOUT}
    for label in summaries.LABELS:
        assert re.search(label["must"], label["gold"], re.I), label["path"]
    assert len(summaries.OTHER_LANGUAGE_LABELS) == 40
    endings = {label["path"].rsplit(".", 1)[-1] for label in summaries.OTHER_LANGUAGE_LABELS}
    assert {"go", "rs", "java", "rb", "cs", "yml", "toml"} <= endings


# Input: none
# Output: None
# Processing: The judge fails an empty, licence or off-topic summary and passes one that names the subject in few words.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_judge_on_other_language_summaries():
    assert summaries.judge("Checks if a role can manage users", "auth/rbac.go", r"role")["pass"]
    assert summaries.judge("", "auth/rbac.go", r"role")["fails"] == ["empty"]
    assert "off_topic" in summaries.judge("Frozen_string_literal: true", "lib/sort_modifiers.rb", r"modifier")["fails"]
    assert "boilerplate" in summaries.judge("Copyright 2008 Google Inc.", "a/B.java", r"google")["fails"]
