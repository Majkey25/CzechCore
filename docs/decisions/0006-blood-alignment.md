# ADR-0006: Reuse Blood alignment for correction and evaluation

Accepted on 2026-12-26.

The desktop engine ran the same comparison twice for an accepted candidate.
Research features also relied on the same Unicode alignment policy. A change
in tie-breaking can affect the decision to accept an edit.

Use one alignment for the safety limit and the resulting edits. Compile the
[Blood implementation](../../blood/README.md) to a single import-free WebAssembly
module for the desktop wheel. This keeps the same artifact on all desktop
platforms. The Wasmtime dependency adds a one-time load and compilation cost.
Each thread starts in Python and pays that cost only after its eligible pairs
accumulate 4,194,304 matching positions. Keep short inputs in Python and retain
`SequenceMatcher` as a reference and recovery path.

Each thread reuses its module memory. Python clears the input there, and the
module clears its own lookup and match tables, because only the module knows
where they are. Change positions and sizes remain. A trap discards the instance.

Keep the model, literal guards, classification, public API and native editor
adapters unchanged. Compare exact ranges and costs to the Python reference,
including ties, combining characters, emoji and repeated characters.
