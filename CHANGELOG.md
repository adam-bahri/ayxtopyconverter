# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/) and the
project adheres to [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-07-05

First public release: a complete rewrite of the original prototype into a
transpiler package.

### Added
- `.yxmd` XML → DAG parser (`alteryx2py.workflow`) with tool containers,
  macro nodes, typed connection anchors and cycle detection.
- Hand-written Alteryx formula front-end: tokenizer, Pratt parser and dual
  Python emitters (vectorized pandas / null-safe scalar loops), covering
  `IF/ELSEIF/ELSE/ENDIF`, `IIF`, `Switch`, `IN`/`NOT IN`, `[Row±N:Field]`
  references, comments, and ~65 built-in functions.
- Standalone runtime `axruntime.py` copied next to every generated script
  (string/math/date/conversion functions, Alteryx date-format token
  translation, Kleene-logic comparison helpers, null-safe scalar operators,
  pyarrow-first CSV reader).
- 32 tool handlers across Input/Output, Preparation, Join, Parse and
  Transform categories.
- Code generator producing a readable script with per-tool commented
  sections and a `main()` returning every tool's output DataFrame.
- CLI (`alteryx2py` / `python -m alteryx2py`) with `--strict`, `--run`,
  `-o`, `--no-runtime`, `-q`.
- Programmatic API: `convert_file`, `convert_xml`, `ConversionResult`.
- Test suite (275+ tests, >90% line coverage) incl. end-to-end runs of the
  bundled `examples/*.yxmd` workflows with DataFrame-level assertions.
- GitHub Actions CI: ruff + pytest/coverage on Python 3.10–3.12.
