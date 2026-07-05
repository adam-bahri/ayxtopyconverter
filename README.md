# alteryx2py

**Transpile Alteryx workflows (`.yxmd`) into standalone, vectorized pandas scripts.**

`alteryx2py` parses an Alteryx workflow's XML, rebuilds its tool graph as a DAG,
translates each tool and every Alteryx formula into pandas/numpy code, and emits a
readable Python script you can run, diff, and maintain — **with zero runtime
dependency on this package**. The generated script only needs `pandas`, `numpy`
and a small `axruntime.py` utility file that is copied next to it.

```
workflow.yxmd  ──parse──▶  DAG  ──handlers──▶  workflow.py  +  axruntime.py
```

## Why a transpiler (not an interpreter)?

- The output is a plain Python script: readable, debuggable, version-controllable.
- Each Alteryx tool becomes a commented section (`# --- Tool 3: Filter ---`), so you
  can trace every DataFrame back to the workflow canvas.
- Once generated, the script runs anywhere pandas runs — no Alteryx, no alteryx2py.

## Installation

```bash
pip install .            # from a checkout
pip install ".[run]"     # + pandas/numpy/pyarrow to run generated scripts too
pip install ".[dev]"     # + pytest/coverage/ruff for development
```

Python 3.10+ is required. Converting only needs `networkx`; running the generated
scripts needs `pandas` and `numpy` (and optionally `pyarrow` for faster CSV reads).

## CLI usage

```bash
alteryx2py workflow.yxmd                 # writes workflow.py + axruntime.py
alteryx2py workflow.yxmd -o out/etl.py   # choose the output path
alteryx2py workflow.yxmd --strict        # fail on any unsupported tool/config
alteryx2py workflow.yxmd --run           # convert, then execute the script
python -m alteryx2py workflow.yxmd       # module form works too
```

In **strict mode** (`--strict`), any unsupported tool or unconvertible
configuration aborts the conversion with an error naming the exact tool id and
problem field. In the default non-strict mode, unsupported tools *pass their
input through unchanged*; every such decision is:

1. printed as a `warning:` on stderr,
2. listed under `CONVERSION WARNINGS` in the generated script's docstring,
3. marked with an `[UNSUPPORTED — PASSTHROUGH]` comment at the exact spot in the code.

## Programmatic usage

```python
from alteryx2py import convert_file

result = convert_file("workflow.yxmd", strict=False)
print(result.warnings)          # list[str]
result.write("out/etl.py")      # writes the script + axruntime.py next to it

# The generated script exposes main() returning {tool_id[:anchor]: DataFrame}
```

## Generated code at a glance

```python
# --- Tool 2: Filter ---
_mask_2 = ax.b(ax.v_ge(df_1['Score'], 50))
df_2_true = df_1[_mask_2].copy()
df_2_false = df_1[~_mask_2].copy()

# --- Tool 3: Formula ---
df_3 = df_2_true.copy()
df_3['Grade'] = ax.select_chain([(ax.v_ge(df_3['Score'], 90), 'A'),
                                 (ax.v_ge(df_3['Score'], 70), 'B')], 'C')
```

### Two emission modes

- **vector** (default): tools compile to vectorized pandas operations
  (`Series.where` chains, `groupby(observed=True)`, `.str` methods).
- **scalar**: genuinely row-recursive tools (Multi-Row Formula, Generate Rows)
  compile to explicit loops whose operators are **null-safe**: `NULL + 1`
  yields `NULL`, comparisons with `NULL` yield `NULL`, and `AND`/`OR` follow
  Alteryx's three-valued logic. Vectorized comparisons preserve the same
  semantics through pandas nullable booleans (Kleene logic), so
  `NOT ([x] > 5)` stays `NULL` when `[x]` is `NULL`.

## Supported tools

| Alteryx tool | Type key | Status | Known limitations |
|---|---|---|---|
| Text Input | `TextInput` | ✅ | column types inferred int → float → str |
| Input Data | `DbFileInput` | ✅ | CSV (pyarrow engine) & Excel; other formats warn |
| Output Data | `DbFileOutput` | ✅ | CSV & Excel |
| Browse | `BrowseV2` | ✅ | exposed in `main()`'s result dict |
| Comment / Container | `TextBox`, `ToolContainer` | ✅ | no code emitted |
| Filter | `Filter` | ✅ | custom expressions + common simple-mode operators |
| Formula | `Formula` | ✅ | sequential multi-field, type coercion |
| Multi-Field Formula | `MultiFieldFormula` | ✅ | `[_CurrentField_]` unrolled at transpile time |
| Multi-Row Formula | `MultiRowFormula` | ✅ | always scalar loop; `OtherRows` NULL/0 |
| Generate Rows | `GenerateRows` | ✅ | 10M-row safety guard |
| Select | `AlteryxSelect` | ✅ | select/deselect/rename/retype, `*Unknown` |
| Sort | `Sort` | ✅ | stable mergesort |
| Unique | `Unique` | ✅ | U/D anchors |
| Sample | `Sample` | ✅ | First/Last/Skip/1-in-N, group support |
| Random % Sample | `RandomRecords` | ✅ | seeded |
| Record ID | `RecordID` | ✅ | |
| Select Records | `SelectRecords` | ✅ | `1,3,5-7,10+` ranges |
| Data Cleansing | `Cleanse.yxmc` | ⚠️ | best-effort mapping of the macro's checkbox names |
| Join | `Join` | ✅ | J/L/R anchors, NULL keys never match, `Right_` prefix |
| Join Multiple | `JoinMultiple` | ⚠️ | full-outer semantics, `InputN_` prefix on clashes |
| Union | `Union` | ✅ | ByName & ByPos |
| Append Fields | `AppendFields` | ✅ | cartesian product |
| Find Replace | `FindReplace` | ⚠️ | whole-field match only |
| Text To Columns | `TextToColumns` | ✅ | split to columns or rows |
| RegEx | `RegEx` | ✅ | Match / Replace / ParseSimple |
| DateTime | `DateTime` | ✅ | Alteryx format tokens → strftime |
| Summarize | `Summarize` | ✅ | 14 actions incl. Concat/CountDistinct/StdDev |
| Cross Tab | `CrossTab` | ✅ | first method only; headers sanitized like Alteryx |
| Transpose | `Transpose` | ✅ | |
| Running Total | `RunningTotal` | ✅ | cumsum, group support |
| Count Records | `CountRecords` | ✅ | |

**Formula language**: ~65 functions across string (`Uppercase`, `Substring`,
`REGEX_Replace`, …), math (`Round(x, multiple)`, `Mod` with C truncation, …),
conversion (`ToNumber`, `ToString`, `ToDate`, …), tests (`IsNull`, `IsEmpty`, …)
and datetime (`DateTimeParse`, `DateTimeDiff`, `DateTimeTrim`, …) categories, plus
`IF/ELSEIF/ELSE/ENDIF`, `IIF`, `Switch`, `IN`/`NOT IN`, `[Row-1:Field]` references
and `//`, `/* */` comments.

## Architecture

```
src/alteryx2py/
├── workflow.py         .yxmd XML → ToolNode/Connection DAG (networkx)
├── formula/
│   ├── lexer.py        tokenizer (strings, fields, Row-offsets, comments)
│   ├── parser.py       Pratt parser → AST
│   ├── ast_nodes.py    AST dataclasses + field-reference introspection
│   └── emitter.py      AST → Python source (vector / scalar modes)
├── tools/              one handler per Alteryx tool, registered by type key
│   ├── base.py         registry, strict/non-strict policy, config helpers
│   └── io_tools.py · preparation.py · joins.py · parse_tools.py · transform.py
├── codegen.py          DAG walk, variable naming, script assembly
├── runtime/axruntime.py  standalone function library copied beside outputs
├── api.py              convert_file / convert_xml / ConversionResult
└── cli.py              argparse CLI (alteryx2py / python -m alteryx2py)
```

Key design decisions:

- **Handlers emit source code**, not closures: what you ship is what you read.
- **One runtime, two calling conventions.** Most `axruntime` functions accept
  a pandas Series *or* a scalar and dispatch internally, so the formula
  emitter uses the same function names in both modes.
- **Null semantics first.** Scalar mode uses null-safe operator functions
  (`ax.s_add`, `ax.s_and`, …); vector mode routes comparisons through
  null-propagating helpers (`ax.v_ge`, …) and boolean logic through pandas
  nullable booleans.
- **Performance defaults**: pyarrow CSV engine when available,
  `groupby(observed=True)`, `Series.where` chains instead of row-wise
  `.apply()`; loops are reserved for genuinely sequential tools.

## Development

```bash
pip install -e ".[dev]"
pytest                       # 275+ tests
coverage run -m pytest && coverage report   # >90% line coverage
ruff check src tests
```

Example workflows live in `examples/` and double as integration fixtures.

### Contributing a new tool handler

1. Add a class in the right `tools/*.py` module, decorated with
   `@register("YourToolType")` (the last segment of the `GuiSettings` plugin
   path, or the macro file name for macros).
2. Read the tool's `<Configuration>` with the helpers in `tools/base.py`;
   call `self.fail(node, ctx, "...")` for anything you cannot convert.
3. Emit code with `ctx.emit(...)`, declare outputs with `ctx.new_output(...)`.
4. Add unit tests driving a tiny synthetic workflow through `tests/wfbuild.py`.

## Limitations

- Spatial, predictive, reporting, in-database and connector tools are not
  converted (non-strict mode passes their input through with a warning).
- Excel input support emits `pd.read_excel` but sheet ranges/named ranges are
  not interpreted.
- `Cleanse.yxmc` and `FindReplace` cover the common configurations only.
- Generated scripts assume the whole dataset fits in memory (pandas).

## Credits

Early prototypes of this project (now in `files/`) drew on ideas from
[alteryx_auto_doc_revamp](https://gitlab.com/keyrus-us/public/alteryx_auto_doc_revamp/tree/master),
[Alteryx2Spark](https://github.com/msdilli7/Alteryx2Spark/tree/main) and
[Alteryx-Metadata-Parser](https://github.com/shiv-io/Alteryx-Metadata-Parser).

## License

MIT.
