from __future__ import annotations

import random
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher

import pytest
import wasmtime

from czechcore import _alignment
from czechcore.core import apply_edits, candidate_is_safe, extract_edits, safe_edits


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


@pytest.mark.parametrize("text", ["Už přijdu 🙂!", "ř" * 256])
def test_trailing_edits_skip_matching(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    def unexpected_match(*args: object, **kwargs: object) -> None:
        pytest.fail("an exact prefix needs no match counting or search")

    monkeypatch.setattr(_alignment, "_use_blood", unexpected_match)
    monkeypatch.setattr(_alignment, "SequenceMatcher", unexpected_match)
    n = len(text)
    assert _alignment.align(text, text + "!!") == (2, [(n, n, n, n + 2)])
    assert _alignment.align(text + "!!", text) == (2, [(n, n + 2, n, n)])
    assert not candidate_is_safe(text, text + "!!", 1 / n)
    assert candidate_is_safe(text, text + "!!", 2 / n)


def test_cold_and_warm_dispatch_keep_the_same_ranges(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[int] = []
    compare = _alignment.blood_alignment

    def traced(source: str, target: str) -> _alignment.Alignment | None:
        called.append(len(source))
        return compare(source, target)

    monkeypatch.setattr(_alignment, "blood_alignment", traced)
    with ThreadPoolExecutor(max_workers=1) as pool:
        # A long sparse input should not pay the runtime import by itself.
        unique = "".join(chr(0x10000 + i) for i in range(4096))
        assert pool.submit(_alignment.align, unique, "!" + unique).result().changed == 1
        # Each pair contributes 256**2 matching positions to the initial scan.
        source = "ř" * 256
        target = "!" + source
        for _ in range(63):
            assert pool.submit(_alignment.align, source, target).result() == (1, [(0, 0, 0, 1)])
        assert not called
        for size in (256, 95, 96):
            text = source[:size]
            assert pool.submit(_alignment.align, text, "!" + text).result() == (1, [(0, 0, 0, 1)])
        assert called == [256, 96]


def test_blood_keeps_threshold_and_original_unicode_offsets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected_fallback(*args: object, **kwargs: object) -> None:
        pytest.fail("the production path did not use Blood")

    assert _alignment.blood_alignment("a", "b") is not None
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


def test_repeated_text_preserves_the_reference_rejection_boundary() -> None:
    sentence = "Když přišel domů, děkoval panu učiteli za významnou pomoc a podporu při učení. "
    source = (sentence * 4)[:256]
    with ThreadPoolExecutor(max_workers=1) as pool:
        # Moving the insertion left by one changes which repeated block wins.
        for offset, expected_cost in ((127, 159), (128, 1)):
            target = source[:offset] + "ž" + source[offset:]
            cold = pool.submit(safe_edits, source, target, 1.0, False, 0.35).result()
            _check(source, target)
            assert _alignment.align(source, target).changed == expected_cost
            assert safe_edits(source, target, 1.0, False, 0.35) == cold
            assert (cold is None) == (expected_cost == 159)


def test_missing_runtime_keeps_reference_safety(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(*args: object) -> None:
        return None

    assert _alignment.blood_alignment("a", "b") is not None
    monkeypatch.setattr(_alignment, "blood_alignment", unavailable)
    source = "Žluťoučký kůň pěl." * 12
    target = source.replace("kůň", "kůn")
    assert not candidate_is_safe(source, target, 0)
    assert apply_edits(source, extract_edits(source, target, 0.9, False)) == target


def test_forged_change_cost_cannot_lower_the_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "Stejné slovo " * 12
    target = "!" + source

    def corrupted_read(*args: object) -> bytearray:
        return bytearray(struct.pack("<5I", 0, 0, 0, 0, 1))

    with ThreadPoolExecutor(max_workers=1) as pool:
        assert pool.submit(_alignment.blood_alignment, source, target).result() is not None
        monkeypatch.setattr(wasmtime.Memory, "read", corrupted_read)
        assert not pool.submit(candidate_is_safe, source, target, 0.0).result()
        assert pool.submit(_alignment.blood_alignment, source, target).result() is None


def test_interrupted_clear_discards_the_cached_kernel(monkeypatch: pytest.MonkeyPatch) -> None:
    stores: list[wasmtime.Store] = []
    write = wasmtime.Memory.write

    def trace(memory: wasmtime.Memory, store: wasmtime.Store, value: bytes, start: int) -> int:
        stores.append(store)
        return write(memory, store, value, start)

    def interrupt(*args: object) -> None:
        raise KeyboardInterrupt

    def check() -> None:
        monkeypatch.setattr(wasmtime.Memory, "write", trace)
        with monkeypatch.context() as patch:
            patch.setattr("ctypes.memset", interrupt)
            with pytest.raises(KeyboardInterrupt):
                _alignment.blood_alignment("ráno", "rána")
        assert _alignment.blood_alignment("a", "b") is not None
        assert len(stores) == 2 and stores[0] is not stores[1]

    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(check).result()


def test_input_is_cleared_from_cached_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "Soukromý text 🙂 " * 20
    marker = "Soukromý".encode("utf-32-le")
    write = wasmtime.Memory.write
    buffers: list[tuple[wasmtime.Memory, wasmtime.Store]] = []

    def traced_write(
        memory: wasmtime.Memory, store: wasmtime.Store, value: bytes, start: int
    ) -> int:
        buffers.append((memory, store))
        return write(memory, store, value, start)

    def text_remains() -> bool:
        memory, store = buffers[-1]
        return marker in memory.read(store, 0, None)

    def trap(*args: object) -> None:
        assert text_remains()
        raise wasmtime.Trap("synthetic trap")

    def check() -> None:
        _check(source, source + "!")
        assert not text_remains()
        monkeypatch.setattr(wasmtime.Func, "__call__", trap)
        assert _alignment.blood_alignment(source, source + "?") is None
        assert len(buffers) == 2
        assert not text_remains()

    monkeypatch.setattr(wasmtime.Memory, "write", traced_write)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(check).result()


@pytest.mark.parametrize("edit_at", [157, 100], ids=["append", "insert"])
def test_cached_memory_does_not_depend_on_the_text(
    monkeypatch: pytest.MonkeyPatch, edit_at: int
) -> None:
    """Freed index tables once revealed the low byte and repeats of every character."""

    write = wasmtime.Memory.write
    buffers: list[tuple[wasmtime.Memory, wasmtime.Store]] = []

    def traced_write(
        memory: wasmtime.Memory, store: wasmtime.Store, value: bytes, start: int
    ) -> int:
        buffers.append((memory, store))
        return write(memory, store, value, start)

    def compare(text: str) -> bytes:
        target = text[:edit_at] + "#" + text[edit_at:]
        expected = (1, [(edit_at, edit_at, edit_at, edit_at + 1)])
        assert _alignment.blood_alignment(text, target) == expected
        memory, store = buffers[-1]
        return bytes(memory.read(store, 0, None))

    def memory_after(text: str) -> bytes:
        # A new thread starts with a new module instance.
        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(compare, text).result()

    monkeypatch.setattr(wasmtime.Memory, "write", traced_write)

    czech = ("Příliš žluťoučký kůň úpěl ďábelské ódy, když přijel vlak. " * 3)[:157]
    ascii_text = ("The quick brown fox jumps over a lazy dog near the old mill. " * 3)[:157]
    # The same edit in different texts must leave the same bytes. A plain bool
    # keeps pytest from printing a diff of the whole memory.
    same = memory_after(czech) == memory_after(ascii_text)
    assert same


def test_python_fallback_works_without_ctypes() -> None:
    script = """
import sys
sys.modules["_ctypes"] = None
from czechcore import _alignment
_alignment._local.remaining_matches = 0
text = "Krásná slova " * 12
assert _alignment.align(text, "!" + text) == (1, [(0, 0, 0, 1)])
assert _alignment._local.disabled
"""
    completed = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", script],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert completed.returncode == 0, completed.stderr


# This stand-in reports that the first character changed, in the format of the
# packaged module, so a rejected variant fails only because of its ABI.
_ALIGN = """(func (export "align_changes") (param i32 i32 i32 i32 i32 i32) {result}
    (i32.store (local.get 4) (i32.const 1)) (i32.store offset=4 (local.get 4) (i32.const 0))
    (i32.store offset=8 (local.get 4) (i32.const 1))
    (i32.store offset=12 (local.get 4) (i32.const 0))
    (i32.store offset=16 (local.get 4) (i32.const 1)) {value})"""
_ALLOC = '(func (export "blood_alloc") (param i32 i32) {result} {value})'
_EXPORTS = {
    "memory": '(memory (export "memory") 8)',
    "ctors": '(func (export "__wasm_call_ctors"))',
    "alloc": _ALLOC.format(result="(result i32)", value="i32.const 16"),
    "align": _ALIGN.format(result="(result i32)", value="i32.const 5"),
}


@pytest.mark.parametrize(
    ("change", "accepted"),
    [
        ({}, True),
        ({"align": _ALIGN.format(result="", value="")}, False),
        ({"align": _ALIGN.format(result="(result f64)", value="f64.const 5")}, False),
        ({"align": '(global (export "align_changes") i32 (i32.const 5))'}, False),
        ({"alloc": _ALLOC.format(result="", value="")}, False),
        ({"alloc": _ALLOC.format(result="(result i32)", value="i32.const 524000")}, False),
        ({"memory": '(memory 8) (func (export "memory"))'}, False),
    ],
    ids=[
        "valid",
        "align without result",
        "align with f64 result",
        "align is not a function",
        "alloc without result",
        "buffer outside memory",
        "memory is a function",
    ],
)
def test_module_with_wrong_abi_is_rejected(
    monkeypatch: pytest.MonkeyPatch, change: dict[str, str], accepted: bool
) -> None:
    engine = wasmtime.Engine()
    module = wasmtime.Module(engine, f"(module {' '.join((_EXPORTS | change).values())})")
    monkeypatch.setattr(_alignment, "_module", lambda: (engine, module))

    def check() -> None:
        expected = (1, [(0, 1, 0, 1)])
        assert _alignment.blood_alignment("a", "b") == (expected if accepted else None)
        assert _alignment.align("a", "b") == expected

    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(check).result()


def test_bounded_buffer_handles_sentence_limit_and_refuses_oversize() -> None:
    source = "č" * 16_384
    assert _alignment.blood_alignment(source, "") == (16_384, [(0, 16_384, 0, 0)])
    assert _alignment.blood_alignment(source + "a", "") is None
    assert _alignment.blood_alignment("", source + "a") is None
