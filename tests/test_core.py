from __future__ import annotations

from pathlib import Path

import pytest

from czechcore.core import (
    CorrectionKind,
    TextEdit,
    apply_edits,
    candidate_is_safe,
    candidate_preserves_literals,
    extract_edits,
    protected_literals,
    remove_adjacent_repeated_words,
)


def test_extracts_diacritics_and_punctuation_with_original_offsets() -> None:
    source = "Rekl ze prijde."

    edits = extract_edits(source, "Řekl, že přijde.", confidence=0.99, applied=False)

    assert apply_edits(source, edits) == "Řekl, že přijde."
    assert [edit.kind for edit in edits] == [
        CorrectionKind.DIACRITICS,
        CorrectionKind.PUNCTUATION,
        CorrectionKind.DIACRITICS,
        CorrectionKind.DIACRITICS,
    ]
    assert [(edit.start, edit.end, edit.source) for edit in edits] == [
        (0, 1, "R"),
        (4, 4, ""),
        (5, 6, "z"),
        (9, 10, "r"),
    ]


@pytest.mark.parametrize(
    ("source", "replacement", "kind"),
    [
        ("ahoj", "Ahoj", CorrectionKind.CAPITALIZATION),
        ("ahoj  světe", "ahoj světe", CorrectionKind.WHITESPACE),
        ("přišly", "přišli", CorrectionKind.GRAMMAR),
    ],
)
def test_classifies_mechanical_edits(
    source: str,
    replacement: str,
    kind: CorrectionKind,
) -> None:
    edits = extract_edits(source, replacement, confidence=0.8, applied=True)

    assert len(edits) == 1
    assert edits[0].kind is kind
    assert edits[0].applied


def test_apply_edits_rejects_source_mismatch() -> None:
    edit = TextEdit(0, 1, "x", "y", CorrectionKind.GRAMMAR, 0.9, False)

    with pytest.raises(ValueError, match="source text"):
        apply_edits("a", (edit,))


def test_apply_edits_rejects_insertion_past_input() -> None:
    edit = TextEdit(2, 2, "", ",", CorrectionKind.PUNCTUATION, 0.9, False)

    with pytest.raises(ValueError, match="range"):
        apply_edits("a", (edit,))


def test_apply_edits_accepts_insertion_at_input_end() -> None:
    edit = TextEdit(1, 1, "", ",", CorrectionKind.PUNCTUATION, 0.9, False)

    assert apply_edits("a", (edit,)) == "a,"


def test_apply_edits_keeps_original_offsets_and_insertion_order() -> None:
    edits = (
        TextEdit(4, 6, "ka", "", CorrectionKind.GRAMMAR, 0.9, True),
        TextEdit(6, 6, "", " má", CorrectionKind.GRAMMAR, 0.9, True),
        TextEdit(6, 6, "", " dva", CorrectionKind.GRAMMAR, 0.9, True),
        TextEdit(9, 10, "a", "y", CorrectionKind.GRAMMAR, 0.9, True),
        TextEdit(10, 10, "", ".", CorrectionKind.PUNCTUATION, 0.9, True),
    )

    assert apply_edits("Dneska psa", edits) == "Dnes má dva psy."
    with pytest.raises(ValueError, match="overlap"):
        apply_edits("Dneska psa", (*edits, edits[0]))


@pytest.mark.parametrize("confidence", [-0.01, 1.01])
def test_edit_rejects_invalid_confidence(confidence: float) -> None:
    with pytest.raises(ValueError, match="confidence"):
        TextEdit(0, 0, "", ",", CorrectionKind.PUNCTUATION, confidence, False)


def test_extract_edits_returns_empty_for_unchanged_text() -> None:
    assert extract_edits("Byli doma.", "Byli doma.", confidence=1.0, applied=False) == ()


@pytest.mark.parametrize(
    ("source", "candidate"),
    [
        ("Piš na majkey25@example.cz.", "Piš na majkey25 @ example.cz."),
        ("Použij C++20.", "Použij C + + 20."),
        ("Verze je v1.2.3.", "Verze je v 1.2.3."),
        ("Otevři C:\\Data\\text.txt.", "Otevři C: Data text.txt."),
        ("Zavolej na 777 123 456.", "Zavolej na 777, 123, 456."),
        ("Schůzka je 18. 8. 2026.", "Schůzka je 18, 8, 2026."),
        ('Řekl: "Přijdu."', 'Řekl: " Přijdu. "'),
        ("Model AI funguje.", "Model A I funguje."),
        ("Verze je v1.2.3.", "Verze je v1.2.30."),
        ("Verze je v1.2.3.", "Verze je v1.2.3.4."),
        ("Piš na a@example.cz.", "Piš na a@example.cz.com."),
        ("Použij C++.", "Použij C++20."),
    ],
)
def test_rejects_candidate_that_changes_protected_literal(source: str, candidate: str) -> None:
    assert not candidate_is_safe(source, candidate, max_changed_ratio=0.35)


@pytest.mark.parametrize(
    ("source", "candidate"),
    [
        ("docs", "docs?lang=cs"),
        ("docs/", "docs/nové"),
        ("docs", "docs#úvod"),
        ("docs#úvod", "docs#úvod-dále"),
        ("docs#část", "docs#část/další"),
        ("a(b)/soubor", "a(b)/jiný"),
        ("a?key[]=cs", "a?key[]=en"),
        ("O'Brien", "O'Brian"),
    ],
)
def test_rejects_changes_to_the_whole_url(source: str, candidate: str) -> None:
    prefix = "Otevři https://example.cz/"
    assert not candidate_is_safe(f"{prefix}{source}.", f"{prefix}{candidate}.", 0.35)


def test_protected_url_must_remain_a_separate_occurrence() -> None:
    url = "https://example.cz/docs"
    source = f"Zkus {url} nebo {url}."

    assert not candidate_is_safe(source, f"Zkus {url} nebo {url}/archiv.", 0.35)
    assert not candidate_is_safe(source, f"Zkus {url} nebo https://x.cz/?q={url}.", 0.35)
    assert not candidate_is_safe(source, f"Zkus {url} nebo před{url}.", 0.35)


def test_adjacent_links_are_protected_independently() -> None:
    source = "[A](https://example.cz/a)[B](https://example.cz/b)"
    assert not candidate_is_safe(source, source.replace("/b)", "/b/c)"), 0.35)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.cz/a_(b)/c?q=čaj%20s+medem&sort=a,b#část-1",
        "http://[::1]:8080/docs/",
        "HTTPS://example.cz/docs#",
    ],
)
def test_url_excludes_surrounding_punctuation(url: str) -> None:
    assert protected_literals(f"Viz ({url}), prosím.") == (url,)
    assert protected_literals(f"Viz „{url}.“") == (url,)
    assert protected_literals(f"Viz '{url}…'") == (url,)
    assert candidate_is_safe(f"Viz {url}.", f"Viz {url}!", 0.35)


def test_detects_protected_literals_in_source_order() -> None:
    text = "CzechCore 1.2.3: https://example.cz piš na majkey25@example.cz a použij C++20."

    assert protected_literals(text) == (
        "CzechCore",
        "1.2.3",
        "https://example.cz",
        "majkey25@example.cz",
        "C++20",
    )


def test_protected_literals_match_native_policy_cases() -> None:
    cases = Path(__file__).parents[1] / "android/app/src/test/resources/protected_literals.tsv"
    for line in cases.read_text(encoding="utf-8").splitlines():
        expected, source, candidate = line.split("\t")
        assert expected in {"accept", "reject"}
        assert candidate_preserves_literals(source, candidate) == (expected == "accept"), line


def test_accepts_small_correction_that_preserves_protected_literals() -> None:
    source = "Projekt CzechCore použival verzi v1.2.3."
    candidate = "Projekt CzechCore používal verzi v1.2.3."

    assert candidate_is_safe(source, candidate, max_changed_ratio=0.35)


def test_rejects_changed_spacing_at_czech_quotation_marks() -> None:
    source = "„Přijdu zítra,“ řekl."

    assert not candidate_is_safe(source, "„ Přijdu zítra, “ řekl.", 0.35)
    assert candidate_is_safe(source, "„Přijdu později,“ řekl.", 0.35)


def test_rejects_large_rewrite_and_empty_candidate() -> None:
    assert not candidate_is_safe("Toto je věta.", "Úplně jiný dlouhý text.", 0.35)
    assert not candidate_is_safe("Toto je věta.", "", 0.35)


@pytest.mark.parametrize("words", ["je je", "je je je", "je je je je"])
def test_removes_exact_adjacent_repeated_word(words: str) -> None:
    assert remove_adjacent_repeated_words(f"To {words} vážný problém.") == "To je vážný problém."


def test_keeps_rhetorical_repetition_separated_by_punctuation() -> None:
    assert remove_adjacent_repeated_words("Velmi, velmi dobře.") == "Velmi, velmi dobře."


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("run.sh sh", "run.sh sh"),
        ("Spusť run run.sh dnes.", "Spusť run run.sh dnes."),
        ("Viz příklad.tar.gz gz gz níže.", "Viz příklad.tar.gz gz níže."),
        ("Spusť run.sh. Je je to tak?", "Spusť run.sh. Je to tak?"),
        ("Viz https://x.cz/?je je platný.", "Viz https://x.cz/?je je platný."),
        ("Viz https://x.cz/je je je platný.", "Viz https://x.cz/je je platný."),
        ("Protokol https https://x.cz/", "Protokol https https://x.cz/"),
    ],
)
def test_repetition_requires_whole_words_around_a_literal(source: str, expected: str) -> None:
    assert remove_adjacent_repeated_words(source) == expected
