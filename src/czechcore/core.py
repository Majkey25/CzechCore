from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from enum import StrEnum
from io import StringIO
from math import isfinite
from unicodedata import category, normalize

from czechcore._alignment import Alignment, align

_QUOTATION_MARKS = '"„“\u201a\u2018«»'
_URL_SCHEME = re.compile(r"(?<!\w)https?://", re.IGNORECASE)
_URL_DELIMITERS = _QUOTATION_MARKS + "<>{}”\u2019"
_PROTECTED_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+(?![\w-])",
        r"(?<!\w)[A-Za-z]:\\[^\r\n\t<>\"|?*]+",
        # Exclude vowels and syllabic r/l from the suffix so "doma.je" and "např.vlk" can split.
        r"(?<![\w.-])[\w-]+(?:\.[a-z0-9_]+)*\.[bcdfghjkmnpqstvwxz]{2,}(?![\w-]|\.\w|://)",
        r"(?<!\w)v?\d+(?:\.\d+){2,}(?!\w)",
        r"(?<!\d)\d{1,2}\.\s?\d{1,2}\.\s?\d{4}(?!\d)",
        r"(?<!\d)(?:\+?\d[\d ]{7,}\d)(?!\d)",
        r"(?<!\w)[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ]{2,}(?!\w)",
        r"(?<!\w)(?:[A-Za-z][A-Za-z0-9_]*(?:\+\+|#)[A-Za-z0-9_]*|"
        r"[A-Za-z0-9_]*[a-z][A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*)(?!\w)",
    )
)
_TRAILING_SENTENCE_PUNCTUATION = ".,;:!?…"
_REPEATED_WORD = r"([^\W\d_]+)(?:\s+\1)+"
_POSSIBLE_REPEAT = re.compile(rf"(?iu)(?<!\w){_REPEATED_WORD}(?!\w)")
_STANDALONE_REPEAT = re.compile(rf"(?iu)(?<!\w)(?<!\w\.){_REPEATED_WORD}(?!\w|\.\w)")


class CorrectionKind(StrEnum):
    SPELLING = "spelling"
    DIACRITICS = "diacritics"
    PUNCTUATION = "punctuation"
    CAPITALIZATION = "capitalization"
    WHITESPACE = "whitespace"
    GRAMMAR = "grammar"


@dataclass(frozen=True, slots=True)
class TextEdit:
    start: int
    end: int
    source: str
    replacement: str
    kind: CorrectionKind
    confidence: float
    applied: bool

    def __post_init__(self) -> None:
        if self.start < 0 or self.end < self.start:
            raise ValueError("invalid edit range")
        if len(self.source) != self.end - self.start:
            raise ValueError("source length does not match edit range")
        if self.source == self.replacement:
            raise ValueError("edit must change text")
        if not isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class CorrectionResult:
    original_text: str
    suggested_text: str
    output_text: str
    edits: tuple[TextEdit, ...]
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Hypothesis:
    text: str
    score: float
    confidence: float

    def __post_init__(self) -> None:
        if not self.text:
            raise ValueError("hypothesis text cannot be empty")
        if not isfinite(self.score):
            raise ValueError("hypothesis score must be finite")
        if not isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0:
            raise ValueError("hypothesis confidence must be between 0 and 1")


def _without_diacritics(text: str) -> str:
    return "".join(char for char in normalize("NFD", text) if category(char) != "Mn")


def _classify(source: str, replacement: str) -> CorrectionKind:
    changed = source + replacement
    if changed and all(char.isspace() for char in changed):
        return CorrectionKind.WHITESPACE
    visible = [char for char in changed if not char.isspace()]
    if visible and all(category(char).startswith("P") for char in visible):
        return CorrectionKind.PUNCTUATION
    if source and replacement and _without_diacritics(source) == _without_diacritics(replacement):
        return CorrectionKind.DIACRITICS
    if source and replacement and source.casefold() == replacement.casefold():
        return CorrectionKind.CAPITALIZATION
    return CorrectionKind.GRAMMAR


def extract_edits(
    source: str,
    replacement: str,
    confidence: float,
    applied: bool,
) -> tuple[TextEdit, ...]:
    return _build_edits(source, replacement, confidence, applied, align(source, replacement))


def safe_edits(
    source: str,
    candidate: str,
    confidence: float,
    applied: bool,
    max_changed_ratio: float,
) -> tuple[TextEdit, ...] | None:
    alignment = _safe_alignment(source, candidate, max_changed_ratio)
    if alignment is None:
        return None
    return _build_edits(source, candidate, confidence, applied, alignment)


def _build_edits(
    source: str,
    replacement: str,
    confidence: float,
    applied: bool,
    alignment: Alignment,
) -> tuple[TextEdit, ...]:
    edits: list[TextEdit] = []
    for start, end, replacement_start, replacement_end in alignment.spans:
        original = source[start:end]
        corrected = replacement[replacement_start:replacement_end]
        edits.append(
            TextEdit(
                start,
                end,
                original,
                corrected,
                _classify(original, corrected),
                confidence,
                applied,
            )
        )
    return tuple(edits)


def apply_edits(text: str, edits: Sequence[TextEdit]) -> str:
    if not edits:
        return text
    output = StringIO()
    previous_end = 0
    for edit in edits:
        if edit.end > len(text):
            raise ValueError("edit range exceeds input length")
        if edit.start < previous_end:
            raise ValueError("edits overlap or are out of order")
        if text[edit.start : edit.end] != edit.source:
            raise ValueError("edit source text does not match input")
        output.write(text[previous_end : edit.start])
        output.write(edit.replacement)
        previous_end = edit.end
    output.write(text[previous_end:])
    return output.getvalue()


def _url_literals(text: str) -> Iterator[tuple[int, int, str]]:
    end = 0
    while match := _URL_SCHEME.search(text, end):
        start, end = match.span()
        # Paired brackets belong to IPv6 addresses, paths and queries. An outer closer ends a link.
        closing: list[str] = []
        while end < len(text):
            char = text[end]
            if char.isspace() or char in _URL_DELIMITERS:
                break
            if char in "([":
                closing.append(")" if char == "(" else "]")
            elif char in ")]" and (not closing or closing.pop() != char):
                break
            end += 1
        if end > match.end():
            literal = text[start:end].rstrip(_TRAILING_SENTENCE_PUNCTUATION)
            if start and text[start - 1] == "'":
                literal = literal.removesuffix("'").rstrip(_TRAILING_SENTENCE_PUNCTUATION)
            yield start, start + len(literal), literal


def protected_literals(text: str) -> tuple[str, ...]:
    matches = list(_url_literals(text))
    for pattern in _PROTECTED_PATTERNS:
        for match in pattern.finditer(text):
            literal = match.group().rstrip(_TRAILING_SENTENCE_PUNCTUATION)
            if literal:
                matches.append((match.start(), match.start() + len(literal), literal))

    literals: list[str] = []
    previous_end = 0
    for start, end, literal in sorted(matches, key=lambda item: (item[0], -item[1])):
        if start < previous_end:
            continue
        literals.append(literal)
        previous_end = end
    return tuple(literals)


def _explicit_literal_count(text: str, literal: str) -> int:
    if literal and literal[0].isalnum() and literal[-1].isalnum():
        return len(re.findall(rf"(?<!\w){re.escape(literal)}(?!\w)", text))
    return text.count(literal)


def candidate_preserves_literals(source: str, candidate: str, explicit: Sequence[str] = ()) -> bool:
    if source == candidate:
        return True
    required = protected_literals(source)
    if required and not Counter(required) <= Counter(protected_literals(candidate)):
        return False
    return all(
        _explicit_literal_count(candidate, literal) >= _explicit_literal_count(source, literal)
        for literal in explicit
    )


def candidate_is_safe(source: str, candidate: str, max_changed_ratio: float) -> bool:
    return _safe_alignment(source, candidate, max_changed_ratio) is not None


def _safe_alignment(source: str, candidate: str, max_changed_ratio: float) -> Alignment | None:
    if not 0.0 <= max_changed_ratio <= 1.0:
        raise ValueError("max_changed_ratio must be between 0 and 1")
    if not candidate_preserves_invariants(source, candidate):
        return None
    alignment = align(source, candidate)
    if alignment.changed / max(len(source), 1) > max_changed_ratio:
        return None
    return alignment


def candidate_preserves_invariants(source: str, candidate: str) -> bool:
    if source and not candidate:
        return False
    if not candidate_preserves_literals(source, candidate):
        return False
    return _quotation_boundaries(source) == _quotation_boundaries(candidate)


def _quotation_boundaries(text: str) -> tuple[tuple[str, bool, bool], ...]:
    return tuple(
        (
            char,
            index > 0 and text[index - 1].isspace(),
            index + 1 < len(text) and text[index + 1].isspace(),
        )
        for index, char in enumerate(text)
        if char in _QUOTATION_MARKS
    )


def repeated_word_candidate(text: str, start: int, end: int) -> str | None:
    # Keep ambiguous repeats on the mechanical path. Generation can split "run.sh" into "run. sh".
    if not _POSSIBLE_REPEAT.search(text, start, end):
        return None
    return remove_adjacent_repeated_words(text, start, end)


def _standalone_repeats(text: str, start: int, end: int) -> Iterator[re.Match[str]]:
    # UDPipe may split a URL before its last word. Recover the scheme from the same token.
    token_start = start
    while token_start and not text[token_start - 1].isspace():
        token_start -= 1
    for url_start, url_end, _ in _url_literals(text[token_start:end]):
        yield from _STANDALONE_REPEAT.finditer(text, start, token_start + url_start)
        start = max(start, token_start + url_end)
    yield from _STANDALONE_REPEAT.finditer(text, start, end)


def remove_adjacent_repeated_words(text: str, start: int = 0, end: int | None = None) -> str:
    if end is None:
        end = len(text)
    # UDPipe can split a filename after the dot. Let both lookarounds see its neighbors.
    search_end = end + 1 if text.endswith(".", start, end) else end
    parts: list[str] = []
    for match in _standalone_repeats(text, start, search_end):
        parts.append(text[start : match.end(1)])
        start = match.end()
    parts.append(text[start:end])
    return "".join(parts)
