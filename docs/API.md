# API reference

## Stability

The `0.4.x` API is alpha. Public names are exported from `czechcore`; backend,
asset, and tokenizer modules are implementation details unless stated otherwise.

## Install and assets

```powershell
python -m pip install czechcore-0.4.0-py3-none-any.whl
czechcore download
```

The wheel contains code only. `download` installs the pinned model assets into
local caches. Inference does not download missing assets automatically.
The [Blood alignment engine](../blood/README.md) runs offline through Wasmtime
on eligible inputs. Python code-point offsets and safety decisions use the same
contract on both execution paths.

## Python API

```python
from czechcore import CzechCore

engine = CzechCore()
result = engine.correct("Když přišel domů šel spát.")
print(result.suggested_text)
```

`CzechCore` accepts research/deployment policy overrides
`suggestion_min_confidence` (default `0.25`) and `max_changed_ratio` (default
`0.35`). Both must be within `[0, 1]`. Release defaults change only after dev-set
calibration.

### `CzechCore.correct`

```python
def correct(
    text: str,
    *,
    autocorrect: bool = False,
    min_confidence: float = 0.995,
) -> CorrectionResult
```

| Parameter | Contract |
| --- | --- |
| `text` | Original Unicode text. It is never uploaded. |
| `autocorrect` | If false, `output_text` remains original. If true, accepted sentences above the experimental caller threshold can be applied. |
| `min_confidence` | Inclusive `[0, 1]` threshold for application. Invalid values raise `ValueError`. |

`min_confidence` is a research control, not empirical correctness probability.
The complete GECCC development curve found no current threshold suitable for
production automatic correction; `0.995` accepted no changes. User-facing
automatic mode therefore remains blocked on a separately calibrated selector.

Empty text returns an empty result without invoking the model.
Documents exceeding 1,000,000 Unicode code points raise `ValueError` before
tokenization. Split larger documents at sentence or paragraph boundaries.

Correction and rewrite require each automatically detected literal to survive
as a complete match at least as many times as it appears in the source.
For HTTP and HTTPS links this includes the path, query and fragment. A trailing
sentence mark or enclosing bracket can change without changing the URL.

Filename detection protects names such as `run.sh`, `návod.pdf` and
`příklad.tar.gz`. The final suffix must consist of at least two lowercase
ASCII letters, excluding `a`, `e`, `i`, `o`, `u`, `y`, `r` and `l`. This leaves
missing spaces in `Ahoj.Jak`, `doma.je` and `např.vlk` editable. For other
filenames such as `data.json`, use the `protected` argument when requesting
a rewrite.

The mechanical repeated-word rule skips URLs and treats a dot between word
characters as part of the token, even when UDPipe splits the token across
sentences. It keeps `https://x.cz/je je` and `run.sh sh` unchanged and removes
only the extra standalone `sh` in `run.sh sh sh`.

### `CzechCore.correct_many`

```python
def correct_many(
    texts: Sequence[str],
    *,
    autocorrect: bool = False,
    min_confidence: float = 0.995,
) -> tuple[CorrectionResult, ...]
```

Returns one aligned result per input and batches neural inference when the backend
supports it. It is the preferred API for corpus/background processing. Exact
evaluation reproducibility must also pin grouping/batch size: CPU padding changed
5/8,478 close predictions between measured batch-16 and batch-32 runs.
Inference batches now contain at most 16 sentences. Document preparation groups
at most 16 documents and 1,000,000 characters at a time; results preserve every
input in order. A long valid document is processed in successive sentence batches,
without truncation. If the original or tokenized sentence exceeds 16,384 characters
or the encoded sentence exceeds the model token limit, CzechCore leaves the
sentence unchanged and reports `sentence_too_long`. These limits also apply to
repeated-word corrections. Token lengths are checked before tensor allocation.
The returned tuple still requires memory proportional to all results.

### Hybrid semantic rewrite

`HybridRewriter` combines a `CzechCore` proofreader with a local OpenAI-compatible
chat endpoint:

```python
from czechcore import CzechCore, HybridRewriter, LocalChatRewriteBackend

backend = LocalChatRewriteBackend("http://127.0.0.1:8080/v1/chat/completions")
rewriter = HybridRewriter(CzechCore(), backend)
result = rewriter.suggest(source, protected=("pip",))
```

`RewriteResult` contains `original_text`, `proofread_text`, `suggested_text`,
`warnings`, and `requires_review`. Rewrite output always requires explicit review;
there is no rewrite autocorrect. The backend accepts only loopback HTTP endpoints
and refuses redirects and ambient proxies. Protected literals, digit sequences, and unexpected line
breaks are checked before and after the Czech proofread pass; failure falls back
to the conservative proofread/source text. CLI rewrite also supplies a separately
masked high-recall GEC candidate to the LLM as context; that aggressive candidate
is never returned as fallback.

Rewrite warning prefixes identify the stage: `proofread_`, `context_`, `rewrite_`,
or `postcheck_`. Suffixes are `changed_protected_literal`, `changed_number`,
`added_line_break`, and `added_special_token`; `rewrite_unchanged` means no broad
alternative survived. A `rewrite_` invariant warning causes fallback. Context and
post-check warnings remain diagnostic; the uncalibrated post-check never silently
overwrites an invariant-safe LLM candidate. `postcheck_disagrees` records a safe
but different compact-GEC alternative for future ranking.

### `CorrectionResult`

| Field | Type | Meaning |
| --- | --- | --- |
| `original_text` | `str` | Exact input |
| `suggested_text` | `str` | Input with all accepted suggestions applied |
| `output_text` | `str` | Input with only autocorrect-approved edits applied |
| `edits` | `tuple[TextEdit, ...]` | Ordered, non-overlapping source edits |
| `warnings` | `tuple[str, ...]` | Machine-readable abstention reasons |

### `TextEdit`

| Field | Type | Meaning |
| --- | --- | --- |
| `start`, `end` | `int` | Half-open Unicode code-point range `[start, end)` |
| `source` | `str` | Must equal `original_text[start:end]` |
| `replacement` | `str` | Suggested replacement; insertion uses `start == end` |
| `kind` | `CorrectionKind` | Mechanical edit category |
| `confidence` | `float` | Relative beam confidence, not calibrated accuracy |
| `applied` | `bool` | Whether this edit contributes to `output_text` |

Apply multiple edits from right to left. Library users can use
`czechcore.core.apply_edits` when they intentionally depend on the internal
helper, but it is not part of the stable public surface in `0.2.x`.

### `CorrectionKind`

- `diacritics`
- `punctuation`
- `capitalization`
- `whitespace`
- `grammar`
- `spelling` — reserved for future lexical evidence

### Warnings

Warnings use `name:start:end` where offsets refer to the original full text:

| Name | Meaning |
| --- | --- |
| `sentence_too_long` | Sentence exceeds 16,384 characters or the model token limit (256 positions for the bundled model) |
| `low_confidence` | Top candidate did not reach the suggestion floor |
| `unsafe_candidate` | Candidate changed protected content or exceeded the rewrite ratio |

Warnings cause the affected sentence to remain unchanged.

### Offset interoperability

Python offsets count Unicode code points. Windows and Android text APIs commonly
use UTF-16 code units. Platform adapters must convert offsets explicitly; direct
reuse is incorrect for characters outside the Basic Multilingual Plane, including
many emoji.

### Concurrency

`CzechCore` is designed for synchronous inference. `0.2.x` makes no shared-instance
thread-safety guarantee. Use one engine per worker or serialize access. Do not call
the blocking model directly from an asynchronous event loop.

## CLI

### Version

```text
czechcore --version
```

### Download assets

```text
czechcore download
```

Existing valid UDPipe files are hash-checked and reused.

### Suggestion mode

```text
czechcore check "Muži přišly domů."
czechcore check --json "Když přišel domů šel spát."
```

### Autocorrect mode

```text
czechcore check --autocorrect --min-confidence 0.60 "Muži přišly domů."
```

The lower `0.60` value is an explicit caller choice, not the release default.

### Benchmark

```text
czechcore-benchmark benchmarks/cases.jsonl
czechcore-benchmark benchmarks/cases.jsonl --details
czechcore-benchmark benchmarks/cases.jsonl --batch-size 16
```

The default emits sentence-exact counts and elapsed time. `--details` also emits
every false change, unchanged error, and wrong rewrite.

### Local rewrite

Run an approved local model with an OpenAI-compatible server, then request an
explicit whole-sentence alternative:

```text
czechcore rewrite --protect pip "jako jo ... co ma pip ..."
czechcore rewrite --json --endpoint http://127.0.0.1:8080/v1/chat/completions "text"
```

No default rewrite model is claimed. Qwen3 0.6B/4B, Qwen3.5 4B, and Aya Expanse
8B screens all failed the release gate; details are in
[`HYBRID_SEMANTIC_REWRITE.md`](research/HYBRID_SEMANTIC_REWRITE.md).

## Exit behavior

- `0`: completed command;
- `2`: argparse usage error or missing model assets;
- unexpected model/tokenizer/runtime failure: non-zero process failure with the
  original exception preserved for diagnosis.
