# Blood alignment

The desktop Python engine, CLI and research feature extractor share a local
WebAssembly module. It computes edit boundaries and change cost for pairs
where each string contains 96 to 16,384 Unicode code points. Shorter inputs
avoid the cost of the Wasm call. Oversized pairs, missing runtimes, traps
and invalid output use Python's `SequenceMatcher` with `autojunk=False`.

The first eligible call compiles the bundled module. Each thread has a separate
store with an 8 MiB linear memory limit. The module has no imports. It sees
only the supplied text buffers. The Python side checks ranges, unchanged
spans and the reported cost before accepting the result. It still checks
protected literals and quotation boundaries before alignment.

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

## Verify behavior and measure cost

Use the project's Python development environment.

```sh
python -m pytest tests/test_alignment.py tests/test_engine.py tests/test_research_ranker.py
python -m tools.benchmark_alignment
```

The benchmark compares exact ranges and costs before timing nine alternating
batches per size. It includes the Python-to-Wasm copies and output validation.
It excludes the one-time load, tokenization, model inference and editor work.
The synthetic repeated sentence with one insertion illustrates the crossover
on this workload. The crossover varies with hardware and text.
