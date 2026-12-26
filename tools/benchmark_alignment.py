"""Compare warm alignment costs, including Wasm marshalling and output checks."""

from __future__ import annotations

from collections.abc import Callable
from difflib import SequenceMatcher
from statistics import median
from time import perf_counter

from czechcore._alignment import Alignment, blood_alignment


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
    print("characters | Python median (us) | Blood median (us)")
    for size in (32, 64, 96, 128, 256, 512, 1024):
        source = (sample * 16)[:size]
        target = source[: size // 2] + "ž" + source[size // 2 :]
        if blood_alignment(source, target) != _reference(source, target):
            raise RuntimeError("Alignment did not match the reference")
        n = max(1, 2000 // size)
        reference: list[float] = []
        blood: list[float] = []
        runs = [(_reference, reference), (blood_alignment, blood)]
        for _ in range(9):
            for fn, timings in runs:
                timings.append(_measure(fn, source, target, n))
            runs.reverse()
        print(f"{size:10} | {median(reference):18.1f} | {median(blood):17.1f}")


if __name__ == "__main__":
    main()
