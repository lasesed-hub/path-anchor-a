# Contributing to path-anchor-ai

기여를 환영합니다! / Contributions are welcome.

## Rules / 규칙

- **Zero dependencies.** `path_anchor.py` must stay a single file that runs on Python 3.9+ standard library only.
- **Local only.** No network calls, no telemetry, no accounts.
- **Privacy by default.** Keep home-path masking on by default; never commit real personal paths, names or credentials into tests, examples or docs.
- **Tests first.** Run the full suite before opening a PR:

  ```bash
  python3 -m unittest discover -s tests -v
  ```

  Add or update tests in `tests/test_path_anchor.py` for any behaviour change. All 101 existing tests must keep passing (the suite takes ~20 s because many tests invoke the CLI as a subprocess).
- **Docs stay bilingual.** The README is English first, then 한국어 — update both when you change flags or behaviour.
- **Naming note.** The tool name is `path-anchor-ai`; the CLI file is `path_anchor.py`; the GitHub repo is `path-anchor-a`. Keep all three consistent.

## Flow

1. Fork and branch (`git checkout -b fix/short-description`).
2. Make the change and run the tests.
3. Open a PR describing **what** changed and **why**.
