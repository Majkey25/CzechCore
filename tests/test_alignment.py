from __future__ import annotations

import random
import struct
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher

import pytest
import wasmtime

from czechcore import _alignment
from czechcore.core import apply_edits, candidate_is_safe, extract_edits


def _check(source: str, target: str) -> None:
    matcher = SequenceMatcher(None, source, target, autojunk=False)
    expected = [
        (a, end_a, b, end_b) for op, a, end_a, b, end_b in matcher.get_opcodes() if op != "equal"
    ]
    actual = _alignment.blood_alignment(source, target)
    assert actual is not None
    assert actual.spans == expected
    assert actual.changed == sum(max(i2 - i1, j2 - j1) for i1, i2, j1, j2 in expected)


def test_blood_matches_reference_even_when_blocks_tie() -> None:
    for pair in (
        ("", ""),
        ("A", ""),
        ("", "B"),
        ("tide", "diet"),
        ("ab", "ba"),
        ("Řekl že přijde.", "Řekl, že přijde."),
        ("čćc\u030c🙂🫠\0A", "c\u030cc🙂🫠\0Ł"),
        ("A\ud800a", "\ud800"),
        ("x" * 250 + "ě", "x" * 249 + "é"),
        ("a" * 130 + "b" * 130, "b" * 130 + "a" * 130),
    ):
        _check(*pair)
    rng = random.Random(20261226)
    for _ in range(250):
        source = "".join(rng.choices("ařá🙂Ā\0 Ą.čc\u030c", k=rng.randrange(1, 150)))
        _check(source, source[::-1])


def test_parallel_requests_do_not_share_scratch_buffers() -> None:
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [
            pool.submit(_check, "Krásná slova " * n, "Krásná věta " * n) for n in range(5, 25)
        ]
        for future in futures:
            future.result()


def test_blood_keeps_threshold_and_original_unicode_offsets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected_fallback(*args: object, **kwargs: object) -> None:
        pytest.fail("the production path did not use Blood")

    monkeypatch.setattr(_alignment, "SequenceMatcher", unexpected_fallback)
    prefix = "Ahoj 🙂, jak se máš? " * 12
    source = prefix + "Šli domu."
    target = prefix + "Šli domů."
    assert not candidate_is_safe(source, target, 0)
    assert candidate_is_safe(source, target, 1 / len(source))
    edits = extract_edits(source, target, 0.9, False)
    assert len(edits) == 1
    assert edits[0].start == len(source) - 2
    assert apply_edits(source, edits) == target
    assert not candidate_is_safe(prefix + "run.sh", prefix + "run. sh", 1)


def test_missing_runtime_keeps_reference_safety(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(*args: object) -> None:
        return None

    monkeypatch.setattr(_alignment, "blood_alignment", unavailable)
    source = "Žluťoučký kůň pěl." * 12
    target = source.replace("kůň", "kůn")
    assert not candidate_is_safe(source, target, 0)
    assert apply_edits(source, extract_edits(source, target, 0.9, False)) == target


def test_forged_change_cost_cannot_lower_the_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "Stejné slovo " * 12
    target = source + "!"

    def corrupted_read(*args: object) -> bytearray:
        n = len(source)
        return bytearray(struct.pack("<5I", 0, n, n, n, n + 1))

    monkeypatch.setattr(wasmtime.Memory, "read", corrupted_read)
    with ThreadPoolExecutor(max_workers=1) as pool:
        assert not pool.submit(candidate_is_safe, source, target, 0.0).result()
        assert pool.submit(_alignment.blood_alignment, source, target).result() is None


def test_bounded_buffer_handles_sentence_limit_and_refuses_oversize() -> None:
    source = "č" * 16_384
    assert _alignment.blood_alignment(source, "") == (16_384, [(0, 16_384, 0, 0)])
    assert _alignment.blood_alignment(source + "a", "") is None
    assert _alignment.blood_alignment("", source + "a") is None
