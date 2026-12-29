# Blood alignment

The desktop Python engine, CLI and research feature extractor share a local
WebAssembly module. It computes edit boundaries and change cost for pairs
where each string contains 96 to 16,384 Unicode code points. Shorter inputs
avoid the cost of the Wasm call. Oversized pairs, missing runtimes, traps
and invalid output use Python's `SequenceMatcher` with `autojunk=False`.

When one string is an exact prefix of the other, Python returns the trailing
insertion or deletion directly. These edits do not count toward the Wasm threshold.

Each thread starts in Python. For other eligible pairs it counts the matching
positions that the first pass of `SequenceMatcher` would visit. For example,
two occurrences of `ř` on one side and three on the other contribute six.
At 4,194,304 cumulative matches the thread switches to Blood. This keeps
one-off checks, sparse comparisons and a few hundred ordinary sentences from
paying for runtime initialization. An ordinary 256-character correction adds
about 4,200 matches, so the switch comes after roughly 1,000 of them.
Once the thread has a kernel, it skips the counting step.

The compiled module is shared. Each thread has a separate store with an
8 MiB linear memory limit. The module has no imports. It sees
only the supplied text buffers. The Python side checks ranges, unchanged
spans and the reported cost before accepting the result. It still checks
protected literals and quotation boundaries before alignment.

A thread keeps its linear memory between calls. The Python side overwrites the
input text there with zeros after every call, including calls that fail.
The module clears three tables before it frees them: `heads` and `links`, which
index candidate positions by the low byte of each character, and `runs`, which
shows which characters were equal. The volatile writes stay in optimized builds.
The change ranges, their cost and the spans still to compare are not cleared.
They hold positions and sizes, not character values.

A trap skips the clearing of the tables. The Python side then drops the whole
instance and the thread stays in Python. Nothing here erases Python strings, the
encoded buffer, registers or native stacks.

A module whose exports have the wrong type or signature is rejected, and the
thread stays in Python.

The wheel needs no compiler. Wasmtime is a desktop dependency. The Android IME
and Windows TSF source adapters have separate native validators and do not load
this wheel.

## Rebuild

Use the [Blood 0.0.23 Windows x64 archive](https://github.com/anomalyco/blood/releases/tag/v0.0.23)
and Android NDK 28.2.13676358 (Clang 19.0.1 and wasm-ld). Verify the compiler
archive against its published SHA-256, add its extracted `bin` directory to
the current process's PATH and set `ANDROID_HOME` to the SDK root. From the
repository root, use PowerShell 7.3 or later.

```powershell
pwsh -File blood/build.ps1 -Check
```

The check runs the Blood VM tests, type checker and linter, then compares a
fresh release build with the shipped bytes. Omit `-Check` to update the module
after editing its source. Commit both source and output. CI rebuilds them
when the module changes.

The `Bucket` refinement lets the compiler check the index range. The kernel
has no host effects. Its only output is the caller's buffer and a word count.
For a longer sweep of transposed Unicode scalars with colliding bucket
indices, run `blood test --engine vm --fuzz 128` from this directory.

## Verify behavior and measure cost

Use the project's Python development environment.

```sh
python -m pytest tests/test_alignment.py tests/test_engine.py tests/test_research_ranker.py
python -m tools.benchmark_alignment
```

The benchmark times a single correction first in Python, then with automatic
dispatch, then with a forced Wasm import and compilation. It compares exact
ranges and costs before timing nine warm batches per size in rotating order.
The measurements include Python-to-Wasm copies and output validation.
They exclude interpreter startup, tokenization, model inference and editor work.
The synthetic repeated sentence with one insertion illustrates the crossover
on this workload. The crossover varies with hardware and text.
