from __future__ import annotations

from difflib import SequenceMatcher

from tools.research.train_ranker import (
    Morphology,
    best_precision_metrics,
    choose_threshold,
    extract_features,
    selection_metrics,
    split_name,
)


class EmptyMorphology(Morphology):
    def __init__(self) -> None:
        pass

    def analyze(self, word: str) -> tuple[tuple[str, str], ...]:
        return ()


def test_character_features_keep_equal_runs_and_insert_delete_costs() -> None:
    source = "Cestou domů pršelo, a tak jsme se schovali pod strom. " * 3
    for candidate in (source, "a" + source, source[:-4], source.replace("domů", "k nám")):
        ops = SequenceMatcher(None, source, candidate, autojunk=False).get_opcodes()
        lengths = [(i2 - i, j2 - j) for op, i, i2, j, j2 in ops if op != "equal"]
        features = extract_features(source, candidate, 0.9, EmptyMorphology())
        assert features[3:7] == (
            sum(max(a, b) for a, b in lengths) / len(source),
            min((len(ops) - 1) / 20, 1),
            sum(max(0, b - a) for a, b in lengths) / len(source),
            sum(max(0, a - b) for a, b in lengths) / len(source),
        )


def test_ranker_threshold_respects_precision_and_group_split() -> None:
    scores = (0.9, 0.8, 0.7, 0.6)
    labels = (1.0, 1.0, 0.0, 1.0)

    threshold = choose_threshold(scores, labels, target_precision=0.8, min_accepted=2)
    metrics = selection_metrics(scores, labels, threshold)

    assert threshold == 0.8
    assert metrics.precision == 1.0
    assert best_precision_metrics(scores, labels, 3).precision == 0.75
    assert split_name("document-1") == split_name("document-1")
