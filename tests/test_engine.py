from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import pytest

from czechcore import CzechCore
from czechcore.assets import AssetMissingError
from czechcore.backend import MAX_INFERENCE_BATCH, MAX_SENTENCE_CHARACTERS, SentenceTooLongError
from czechcore.core import Hypothesis
from czechcore.engine import MAX_DOCUMENT_CHARACTERS
from czechcore.tokenizer import SentenceSpan


@dataclass(frozen=True)
class StaticTokenizer:
    tokenized: str

    def sentences(self, text: str) -> tuple[SentenceSpan, ...]:
        return (SentenceSpan(0, len(text), self.tokenized),) if text else ()


@dataclass(frozen=True)
class StaticBackend:
    values: tuple[Hypothesis, ...]

    def hypotheses(self, tokenized_sentence: str) -> tuple[Hypothesis, ...]:
        return self.values


class TooLongBackend:
    def validate_sentence(self, tokenized_sentence: str) -> None:
        raise SentenceTooLongError("too long")

    def hypotheses(self, tokenized_sentence: str) -> tuple[Hypothesis, ...]:
        raise SentenceTooLongError("too long")


class BatchBackend:
    def hypotheses(self, tokenized_sentence: str) -> tuple[Hypothesis, ...]:
        raise AssertionError("batch path expected")

    def hypotheses_many(
        self,
        tokenized_sentences: tuple[str, ...] | list[str],
    ) -> tuple[tuple[Hypothesis, ...], ...]:
        return tuple(
            (Hypothesis(sentence.replace("přišly", "přišli"), -0.1, 0.9),)
            for sentence in tokenized_sentences
        )


class SplitTokenizer:
    def sentences(self, text: str) -> tuple[SentenceSpan, ...]:
        return (
            SentenceSpan(0, 9, text[:9]),
            SentenceSpan(9, len(text), text[9:]),
        )


class SplitBackend:
    def hypotheses(self, tokenized_sentence: str) -> tuple[Hypothesis, ...]:
        candidate = "2.30 funguje." if tokenized_sentence == "2.3 funguje." else tokenized_sentence
        return (Hypothesis(candidate, -0.1, 0.9),)


def _engine(confidence: float = 0.9) -> CzechCore:
    return CzechCore(
        tokenizer=StaticTokenizer("Muži přišly domů ."),
        backend=StaticBackend(
            (
                Hypothesis("Muži přišli domů.", -0.1, confidence),
                Hypothesis("Muži přišly domů.", -2.0, 1.0 - confidence),
            )
        ),
    )


def test_suggestion_does_not_apply_candidate() -> None:
    result = _engine().correct("Muži přišly domů.")

    assert result.suggested_text == "Muži přišli domů."
    assert result.output_text == result.original_text
    assert result.edits and not result.edits[0].applied


def test_suggests_clear_top_beam_with_relative_confidence_below_half() -> None:
    engine = CzechCore(
        tokenizer=StaticTokenizer("Když přišel domů šel spát ."),
        backend=StaticBackend((Hypothesis("Když přišel domů, šel spát.", -0.001, 0.37),)),
    )

    result = engine.correct("Když přišel domů šel spát.")

    assert result.suggested_text == "Když přišel domů, šel spát."
    assert result.warnings == ()


def test_exact_repeated_word_uses_safe_mechanical_correction() -> None:
    source = "To je je vážný problém."
    engine = CzechCore(
        tokenizer=StaticTokenizer("To je je vážný problém ."),
        backend=StaticBackend((Hypothesis("To je jen vážný problém.", -0.01, 0.9),)),
    )

    result = engine.correct(source)

    assert result.suggested_text == "To je vážný problém."
    assert result.edits[0].confidence == 0.95
    assert not result.edits[0].applied


def test_filename_suffix_does_not_trigger_a_deletion_or_a_model_rewrite() -> None:
    source = "run.sh sh"
    engine = CzechCore(
        tokenizer=StaticTokenizer(source),
        backend=StaticBackend((Hypothesis("run. sh sh", -0.01, 0.99),)),
    )

    result = engine.correct(source, autocorrect=True, min_confidence=0.9)

    assert result.suggested_text == result.output_text == source
    assert result.edits == ()


def test_autocorrect_applies_candidate_above_threshold() -> None:
    result = _engine().correct("Muži přišly domů.", autocorrect=True, min_confidence=0.8)

    assert result.output_text == "Muži přišli domů."
    assert result.edits and all(edit.applied for edit in result.edits)


def test_autocorrect_applies_only_edits_above_threshold_in_one_document() -> None:
    engine = CzechCore(tokenizer=LineTokenizer(), backend=BatchBackend())
    source = "To je je vážný problém.\r\nMuži přišly domů."

    result = engine.correct(source, autocorrect=True, min_confidence=0.93)

    assert result.suggested_text == "To je vážný problém.\r\nMuži přišli domů."
    assert result.output_text == "To je vážný problém.\r\nMuži přišly domů."


def test_mixed_batch_keeps_safe_and_rejected_long_sentences_separate() -> None:
    prefix = "O tom, že dnes bude krásně a že se každý z nás těší na náš další výlet, " * 2
    source = prefix + "muži přišly domů."
    unsafe = prefix + "https://example.cz/přišly"
    engine = CzechCore(tokenizer=LineTokenizer(), backend=BatchBackend())
    results = engine.correct_many(
        (source, unsafe, "Muži přišly domů."), autocorrect=True, min_confidence=0.8
    )
    assert results[0].output_text == source.replace("přišly", "přišli")
    assert results[0].edits[0].start == source.index("přišly") + 5
    assert results[1].output_text == unsafe
    assert results[1].warnings == (f"unsafe_candidate:0:{len(unsafe)}",)
    assert results[2].output_text == "Muži přišli domů."


def test_autocorrect_abstains_below_threshold_but_keeps_suggestion() -> None:
    result = _engine().correct("Muži přišly domů.", autocorrect=True, min_confidence=0.95)

    assert result.suggested_text == "Muži přišli domů."
    assert result.output_text == result.original_text
    assert result.edits and not any(edit.applied for edit in result.edits)


@pytest.mark.parametrize(
    ("source", "candidate"),
    [
        ("Použij C++20.", "Použij C + + 20."),
        ("Otevři https://example.cz/docs.", "Otevři https://example.cz/docs/archiv."),
    ],
)
def test_rejects_candidate_that_changes_protected_text(source: str, candidate: str) -> None:
    engine = CzechCore(
        tokenizer=StaticTokenizer(source),
        backend=StaticBackend((Hypothesis(candidate, -0.1, 0.99),)),
    )

    result = engine.correct(source, autocorrect=True, min_confidence=0.9)

    assert result.suggested_text == result.output_text == source
    assert result.edits == ()
    assert result.warnings == (f"unsafe_candidate:0:{len(source)}",)


def test_corrects_words_and_punctuation_around_a_url() -> None:
    url = "https://example.cz:8080/Česko_(stát)?q=a%20b&lang=cs#úvod"
    source = f"Otevri {url} nez odejdeš."
    candidate = f"Otevři {url}, než odejdeš."
    engine = CzechCore(
        tokenizer=StaticTokenizer(source),
        backend=StaticBackend((Hypothesis(candidate, -0.1, 1.0),)),
    )

    result = engine.correct(source, autocorrect=True)

    assert result.suggested_text == result.output_text == candidate
    assert result.warnings == ()


@pytest.mark.parametrize("source", ["Velmi dlouhá věta.", "To je je vážný problém."])
def test_too_long_sentence_is_left_unchanged(source: str) -> None:
    engine = CzechCore(tokenizer=StaticTokenizer(source), backend=TooLongBackend())

    result = engine.correct(source)

    assert result.suggested_text == result.output_text == source
    assert result.warnings == (f"sentence_too_long:0:{len(source)}",)


@pytest.mark.parametrize("confidence", [-0.01, 1.01])
def test_rejects_invalid_autocorrect_threshold(confidence: float) -> None:
    with pytest.raises(ValueError, match="min_confidence"):
        _engine().correct("text", min_confidence=confidence)


def test_empty_text_needs_no_model_work() -> None:
    result = _engine().correct("")

    assert result.original_text == result.suggested_text == result.output_text == ""
    assert result.edits == ()


def test_correct_many_uses_batch_backend() -> None:
    engine = CzechCore(tokenizer=StaticTokenizer("Muži přišly domů."), backend=BatchBackend())

    results = engine.correct_many(("Muži přišly domů.", "Muži přišly domů."))

    assert [result.suggested_text for result in results] == [
        "Muži přišli domů.",
        "Muži přišli domů.",
    ]


def test_configurable_suggestion_threshold_abstains() -> None:
    engine = CzechCore(
        tokenizer=StaticTokenizer("Muži přišly domů."),
        backend=StaticBackend((Hypothesis("Muži přišli domů.", -0.1, 0.9),)),
        suggestion_min_confidence=0.91,
    )

    result = engine.correct("Muži přišly domů.")

    assert result.suggested_text == result.original_text
    assert result.warnings == ("low_confidence:0:17",)


def test_rejects_invalid_safety_configuration() -> None:
    with pytest.raises(ValueError, match="between 0 and 1"):
        CzechCore(
            tokenizer=StaticTokenizer("text"),
            backend=StaticBackend(()),
            suggestion_min_confidence=1.1,
        )
    with pytest.raises(ValueError, match="between 0 and 1"):
        CzechCore(
            tokenizer=StaticTokenizer("text"),
            backend=StaticBackend(()),
            max_changed_ratio=-0.1,
        )


def test_global_safety_catches_literal_split_across_sentence_spans() -> None:
    source = "Verze v1.2.3 funguje."
    engine = CzechCore(tokenizer=SplitTokenizer(), backend=SplitBackend())

    result = engine.correct(source)

    assert result.suggested_text == source
    assert result.edits == ()
    assert result.warnings == ("unsafe_document:0:21",)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("přeložit.sh sh prosím.", "přeložit.sh sh prosím."),
        ("přeložit.sh sh sh prosím.", "přeložit.sh sh prosím."),
        ("Je to to.sh prosím.", "Je to to.sh prosím."),
        ("https://x.cz/je je platný.", "https://x.cz/je je platný."),
        ("https://x.cz/?je je je platný.", "https://x.cz/?je je platný."),
    ],
)
def test_repeated_words_around_a_literal_split_by_the_tokenizer(source: str, expected: str) -> None:
    engine = CzechCore(tokenizer=SplitTokenizer(), backend=BatchBackend())

    result = engine.correct(source, autocorrect=True, min_confidence=0.9)

    assert result.suggested_text == result.output_text == expected


class LineTokenizer:
    def sentences(self, text: str) -> tuple[SentenceSpan, ...]:
        spans: list[SentenceSpan] = []
        offset = 0
        for line in text.splitlines(keepends=True):
            spans.append(SentenceSpan(offset, offset + len(line), line))
            offset += len(line)
        return tuple(spans)


class BoundedBackend:
    def __init__(self) -> None:
        self.seen: list[str] = []

    def hypotheses(self, tokenized_sentence: str) -> tuple[Hypothesis, ...]:
        self.seen.append(tokenized_sentence)
        return (Hypothesis(tokenized_sentence.replace("přišly", "přišli"), -0.1, 0.9),)

    def hypotheses_many(
        self, tokenized_sentences: Sequence[str]
    ) -> tuple[tuple[Hypothesis, ...], ...]:
        assert len(tokenized_sentences) <= MAX_INFERENCE_BATCH
        return tuple(self.hypotheses(sentence) for sentence in tokenized_sentences)


def test_long_documents_keep_every_sentence_and_result_in_bounded_batches() -> None:
    documents = tuple(
        f"Muži přišly domů v {index} hodin.\n" * (MAX_INFERENCE_BATCH + 3)
        for index in range(MAX_INFERENCE_BATCH + 1)
    )
    backend = BoundedBackend()
    engine = CzechCore(tokenizer=LineTokenizer(), backend=backend)

    results = engine.correct_many(documents)

    assert tuple(result.original_text for result in results) == documents
    assert tuple(result.output_text for result in results) == documents
    assert tuple(result.suggested_text for result in results) == tuple(
        text.replace("přišly", "přišli") for text in documents
    )
    assert backend.seen == [line for text in documents for line in text.splitlines(keepends=True)]
    assert all(not result.warnings for result in results)


def test_document_limit_rejects_before_tokenizing_or_inference() -> None:
    backend = BoundedBackend()
    engine = CzechCore(tokenizer=LineTokenizer(), backend=backend)

    with pytest.raises(ValueError, match="document exceeds"):
        engine.correct("x" * (MAX_DOCUMENT_CHARACTERS + 1))

    assert backend.seen == []


def test_sentence_limit_checks_original_text_before_whitespace_normalization() -> None:
    source = "To je" + " " * MAX_SENTENCE_CHARACTERS + "vážný problém."
    backend = BoundedBackend()
    engine = CzechCore(tokenizer=StaticTokenizer("To je vážný problém ."), backend=backend)

    result = engine.correct(source)

    assert result.suggested_text == result.output_text == source
    assert result.warnings == (f"sentence_too_long:0:{len(source)}",)
    assert backend.seen == []


@pytest.fixture(scope="module")
def model_engine() -> CzechCore:
    try:
        return CzechCore()
    except AssetMissingError:
        pytest.skip("run `czechcore download` to install model assets")


@pytest.mark.model
def test_model_distinguishes_filenames_from_sentence_breaks(model_engine: CzechCore) -> None:
    results = model_engine.correct_many(
        ("Spusť run.sh. Muži přišly domů.", "Ahoj.Jak se máš?"),
        autocorrect=True,
        min_confidence=0,
    )

    assert results[0].suggested_text == results[0].output_text == "Spusť run.sh. Muži přišli domů."
    assert results[1].suggested_text == results[1].output_text == "Ahoj. Jak se máš?"


@pytest.mark.model
def test_repeated_words_respect_model_token_limit_in_a_document(model_engine: CzechCore) -> None:
    long_sentence = "To je je seznam položek " + ", ".join(f"výrobek {i}" for i in range(90)) + "."
    prefix = "Muži přišly domů. "
    source = f"{prefix}{long_sentence} To je je vážný problém."
    expected = f"Muži přišli domů. {long_sentence} To je vážný problém."

    result, other = model_engine.correct_many(
        (source, "Bili psa."), autocorrect=True, min_confidence=0
    )

    assert result.suggested_text == result.output_text == expected
    start = len(prefix)
    assert result.warnings == (f"sentence_too_long:{start}:{start + len(long_sentence)}",)
    assert other.output_text == "Bili psa."
    assert other.warnings == ()
