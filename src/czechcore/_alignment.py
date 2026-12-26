"""Unicode edit ranges shared by the correction engine and evaluation tools."""

from __future__ import annotations

import struct
import threading
from collections import Counter
from difflib import SequenceMatcher
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple, cast

if TYPE_CHECKING:
    import wasmtime

type Span = tuple[int, int, int, int]


class Alignment(NamedTuple):
    changed: int
    spans: list[Span]


_LIMIT = 16_384
# An initial Wasmtime import can cost as much as comparing millions of
# matching positions in Python. Avoid it for a one-off check.
_COLD_MATCHES = 1 << 21
# Each gap except the first follows at least one matched character.
_OUTPUT_WORDS = 1 + 4 * (_LIMIT + 1)
_MEMORY_LIMIT = 8 * 1024 * 1024


@cache
def _module() -> tuple[wasmtime.Engine, wasmtime.Module]:
    import wasmtime

    config = wasmtime.Config()
    config.parallel_compilation = False
    config.memory_reservation = _MEMORY_LIMIT
    engine = wasmtime.Engine(config)
    wasm = Path(__file__).with_name("align.wasm").read_bytes()
    return engine, wasmtime.Module(engine, wasm)


class _Kernel:
    def __init__(self) -> None:
        import wasmtime

        engine, module = _module()
        self.store = wasmtime.Store(engine)
        self.store.set_limits(memory_size=_MEMORY_LIMIT)
        exports = wasmtime.Instance(self.store, module, []).exports(self.store)
        self.memory = cast(wasmtime.Memory, exports["memory"])
        self.compare = cast(wasmtime.Func, exports["align_changes"])
        cast(wasmtime.Func, exports["__wasm_call_ctors"])(self.store)
        allocate = cast(wasmtime.Func, exports["blood_alloc"])
        self.start = int(allocate(self.store, 4 * (2 * _LIMIT + _OUTPUT_WORDS), 16))
        if self.start <= 0:
            raise MemoryError("Blood alignment buffer allocation failed")
        self.out = self.start + 8 * _LIMIT

    def align(self, source: str, target: str) -> Alignment:
        # A fixed-width encoding keeps Python indices even for astral characters.
        data = (source + target).encode("utf-32-le", "surrogatepass")
        self.memory.write(self.store, data, self.start)
        words = int(
            self.compare(
                self.store,
                self.start,
                len(source),
                self.start + 4 * len(source),
                len(target),
                self.out,
                _OUTPUT_WORDS,
            )
        )
        if not 1 <= words <= _OUTPUT_WORDS or words % 4 != 1:
            raise ValueError("invalid alignment size")
        result = self.memory.read(self.store, self.out, self.out + 4 * words)
        changed = int.from_bytes(result[:4], "little")
        spans = list(struct.iter_unpack("<4I", result[4:]))
        # Reject malformed output before it can affect the edit threshold.
        i = j = cost = 0
        for a, end_a, b, end_b in spans:
            if not (i <= a <= end_a <= len(source) and j <= b <= end_b <= len(target)):
                raise ValueError("invalid alignment bounds")
            if source[i:a] != target[j:b] or source[a:end_a] == target[b:end_b]:
                raise ValueError("invalid alignment span")
            cost += max(end_a - a, end_b - b)
            i, j = end_a, end_b
        if cost != changed or source[i:] != target[j:]:
            raise ValueError("invalid alignment result")
        return Alignment(changed, spans)


class _Local(threading.local):
    kernel: _Kernel | None = None
    disabled: bool = False
    remaining_matches: int = _COLD_MATCHES


# Stores and linear memory belong to one thread. Only compiled code is shared.
_local = _Local()


def blood_alignment(source: str, target: str) -> Alignment | None:
    if _local.disabled or max(len(source), len(target)) > _LIMIT:
        return None
    try:
        import wasmtime
    except (ImportError, OSError, RuntimeError):
        _local.disabled = True
        return None
    try:
        if _local.kernel is None:
            _local.kernel = _Kernel()
        return _local.kernel.align(source, target)
    except (wasmtime.WasmtimeError, wasmtime.Trap, OSError, MemoryError, ValueError, LookupError):
        _local.kernel = None
        _local.disabled = True
        return None


def _use_blood(source: str, target: str) -> bool:
    if min(len(source), len(target)) < 96 or max(len(source), len(target)) > _LIMIT:
        return False
    if _local.disabled:
        return False
    if _local.kernel is None and _local.remaining_matches > 0:
        # Count positions SequenceMatcher visits in its first pass. Length
        # alone overestimates work for long inputs with few common symbols.
        counts = Counter(source)
        _local.remaining_matches -= sum(n * counts[c] for c, n in Counter(target).items())
        return _local.remaining_matches <= 0
    return True


def align(source: str, target: str) -> Alignment:
    if source == target:
        return Alignment(0, [])
    if _use_blood(source, target):
        result = blood_alignment(source, target)
        if result is not None:
            return result
    matcher = SequenceMatcher(None, source, target, autojunk=False)
    spans = [(a, i, b, j) for op, a, i, b, j in matcher.get_opcodes() if op != "equal"]
    return Alignment(sum(max(i - a, j - b) for a, i, b, j in spans), spans)
