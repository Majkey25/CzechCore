# ADR-0006: Reuse Blood alignment for correction and evaluation

Accepted on 2026-12-26.

The desktop engine ran the same comparison twice for an accepted candidate.
Research features also relied on the same Unicode alignment policy. A change
in tie-breaking can affect the decision to accept an edit.

Use one alignment for the safety limit and the resulting edits. Compile the
[Blood implementation](../../blood/README.md) to a single import-free WebAssembly
module for the desktop wheel. This keeps the same artifact on all desktop
platforms. The Wasmtime dependency adds a one-time load and compilation cost
on the first eligible call. Keep short inputs in Python and retain
`SequenceMatcher` as a reference and recovery path.

Keep the model, literal guards, classification, public API and native editor
adapters unchanged. Compare exact ranges and costs to the Python reference,
including ties, combining characters, emoji and repeated characters.
