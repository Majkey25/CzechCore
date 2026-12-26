"""Compare one-off and warm alignment costs, including copies and output checks."""

from __future__ import annotations

from collections.abc import Callable
from difflib import SequenceMatcher
from statistics import median
from time import perf_counter

from czechcore._alignment import Alignment, align, blood_alignment


def _reference(source: str, target: str) -> Alignment:
    matcher = SequenceMatcher(None, source, target, autojunk=False)
    spans = [(a, i, b, j) for op, a, i, b, j in matcher.get_opcodes() if op != "equal"]
    return Alignment(sum(max(i - a, j - b) for a, i, b, j in spans), spans)


def _measure(fn: Callable[[str, str], Alignment | None], source: str, target: str, n: int) -> float:
    start = perf_counter()
    for _ in range(n):
        if fn(source, target) is None:
            raise RuntimeError("The Wasm module did not run")
    return (perf_counter() - start) * 1_000_000 / n


def main() -> None:
    sample = "Když přišel domů, děkoval panu učiteli za významnou pomoc a podporu při učení. "
    source = (sample * 2)[:128]
    target = source[:64] + "ž" + source[64:]
    print("First call, 128 characters (us)")
    modes = (("Python", _reference), ("automatic", align), ("forced Blood", blood_alignment))
    for label, fn in modes:
        print(f"{label:13} {_measure(fn, source, target, 1):10.1f}")
    print("Warm calls (us)")
    print("characters | Python median | Blood median | automatic median")
    for size in (32, 64, 96, 128, 256, 512, 1024):
        source = (sample * 16)[:size]
        target = source[: size // 2] + "ž" + source[size // 2 :]
        expected = _reference(source, target)
        if blood_alignment(source, target) != expected or align(source, target) != expected:
            raise RuntimeError("Alignment did not match the reference")
        n = max(1, 2000 // size)
        reference: list[float] = []
        blood: list[float] = []
        automatic: list[float] = []
        runs = [(_reference, reference), (blood_alignment, blood), (align, automatic)]
        for _ in range(9):
            for fn, timings in runs:
                timings.append(_measure(fn, source, target, n))
            runs.append(runs.pop(0))
        print(
            f"{size:10} | {median(reference):13.1f} | {median(blood):12.1f} |"
            f" {median(automatic):16.1f}"
        )


if __name__ == "__main__":
    main()
