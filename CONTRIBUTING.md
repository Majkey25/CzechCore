# Contributing to CzechCore

Anyone can contribute code, tests, documentation and fixes. You do not need collaborator access.

## Before you start

Search existing issues and PRs. For a small fix, fork the repository, branch from `main`, and open a PR. For a new feature, a permission change or a substantial redesign, open an issue first and agree on the scope with a maintainer.

## Build and verify

Start with the [README](README.md) for the applicable setup and distribution. Test the changed behavior and check one nearby case that should stay the same. Add a regression test when practical.

Use a short invented Czech sentence for the intended correction and a second example that must stay unchanged. Preserve exact offsets and report the checker or model used.

### Project-specific checks and constraints

### Setup

```powershell
git clone https://github.com/Majkey25/CzechCore.git
cd CzechCore
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\czechcore download
```

### Workflow

1. Create `feat/<change>/DD-MM-YYYY` or `fix/<change>/DD-MM-YYYY`.
2. Write a failing test for behavior changes.
3. Implement the smallest root-cause change.
4. Run the relevant live model scenario when inference changes.
5. Update documentation and `CHANGELOG.md` when users can observe the change.
6. Open a focused pull request with commands and results.

Do not commit model files, corpora, caches, `.venv`, or generated wheels.

### Required checks

```powershell
.venv\Scripts\python -m pytest
.venv\Scripts\python -m ruff check . --no-cache
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m pyright --pythonpath .venv\Scripts\python.exe
.venv\Scripts\python -m ty check
.venv\Scripts\python -m pip check
.venv\Scripts\python -m tools.research.validate_sources --schema-only
.venv\Scripts\python -m tools.research.validate_taxonomy
```

Run `czechcore-benchmark benchmarks\cases.jsonl` for changes that can alter model
selection, tokenization, confidence, edit extraction, or safety policy.

### Benchmark cases

The benchmark skips blank lines and uses the original file line numbers in failure reports.
Unicode separators inside JSON strings stay part of the sentence.

Each JSONL line has three required string fields:

```json
{"source":"Ženy šli domů.","reference":"Ženy šly domů.","category":"subject_predicate_agreement"}
```

- Add both positive and negative examples for a changed linguistic phenomenon.
- Do not delete a failing case to improve the score.
- Do not hardcode a reference sentence in production code.
- Keep new examples short enough that reviewers can verify them against an
  authoritative Czech source.
- Record corpus-derived examples only when their license permits redistribution.

### Code requirements

- Python 3.12 typing must pass strict Pyright and ty.
- Ruff and repository formatting are mandatory.
- Blocking model inference remains synchronous; do not place it directly inside
  an asynchronous server route.
- External assets must be version-pinned and integrity-checked where the provider
  exposes stable hashes.
- Semantic corrections belong in the model/training/evaluation path, not regex
  keyword rules. Regex is limited to mechanical formats and protections.

### Documentation policy

Use the evidence labels defined in [docs/README.md](docs/README.md). Published,
measured, and planned claims must never be mixed. Significant decisions need an
ADR under `docs/decisions/`.

## What to put in the PR

Submit one reviewable change. Explain the problem, link the issue if there is one, and describe the observed result before and after the change. List commands or manual steps and their results, not just “tested.” Name anything you could not verify. Do not mix in unrelated refactors or generated files.

## Review and AI-assisted work

A human maintainer reviews external contributions and decides what merges. Passing checks alone is not approval. You are responsible for every line you submit, including AI-assisted changes: read the diff, run the relevant checks yourself and respond to review. Please do not send speculative bulk fixes or repeated variants of the same PR.

## Security and licensing

Report sensitive issues privately as described in [SECURITY.md](SECURITY.md).

Use synthetic or public fixtures. Remove credentials, signing files and personal data from logs and screenshots. Only submit material you have the right to contribute under the repository’s applicable terms. The [MIT license](LICENSE) covers the project’s original work; third-party code and assets keep their own licenses and attribution.
