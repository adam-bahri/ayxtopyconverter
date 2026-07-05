"""Handlers for Preparation-category tools."""

from __future__ import annotations

from alteryx2py.codegen import GenContext
from alteryx2py.tools.base import (
    ToolHandler,
    bool_attr,
    col_ref,
    field_list,
    pylist,
    register,
    text_of,
    value_attr,
)
from alteryx2py.workflow import ToolNode

_SIMPLE_FILTER_OPS = {
    "=": "v_eq", "!=": "v_ne", "<>": "v_ne", "<": "v_lt", "<=": "v_le",
    ">": "v_gt", ">=": "v_ge",
}


@register("Filter")
class FilterHandler(ToolHandler):
    """Filter: splits input into True/False outputs on a formula."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Filter")
        in_var = self.require_input(node, ctx)
        true_var = ctx.new_output(node, "True")
        false_var = ctx.new_output(node, "False")
        if in_var is None:
            ctx.emit(f"{true_var} = pd.DataFrame()")
            ctx.emit(f"{false_var} = pd.DataFrame()")
            return

        mode = (text_of(node.config, "Mode", "Custom") or "Custom").strip()
        if mode.lower() == "custom":
            expression = text_of(node.config, "Expression", "") or ""
            code = self.formula(node, ctx, expression, col_ref(in_var))
        else:
            code = self._simple_expression(node, ctx, in_var)
        if code is None:
            ctx.emit(f"{true_var} = {in_var}.copy()")
            ctx.emit(f"{false_var} = {in_var}.iloc[0:0].copy()")
            return
        mask = f"_mask_{node.tool_id}"
        ctx.emit(f"{mask} = ax.b({code})")
        ctx.emit(f"{true_var} = {in_var}[{mask}].copy()")
        ctx.emit(f"{false_var} = {in_var}[~{mask}].copy()")

    def _simple_expression(self, node: ToolNode, ctx: GenContext, in_var: str) -> str | None:
        simple = node.config.find("Simple")
        if simple is None:
            self.fail(node, ctx, "Simple filter mode without <Simple> configuration")
            return None
        fld = text_of(simple, "Field")
        op = (text_of(simple, "Operator", "=") or "=").strip()
        if not fld:
            self.fail(node, ctx, "Simple filter has no field configured")
            return None
        col = f"{in_var}[{fld!r}]"
        op_l = op.lower()
        if op_l == "isnull":
            return f"ax.isnull({col})"
        if op_l == "isnotnull":
            return f"~ax.b(ax.isnull({col}))"
        if op_l == "isempty":
            return f"ax.isempty({col})"
        if op_l == "isnotempty":
            return f"~ax.b(ax.isempty({col}))"
        operand = text_of(simple, "Operands/Operand", "")
        if op_l == "contains":
            return f"ax.contains({col}, {operand!r})"
        if op in _SIMPLE_FILTER_OPS:
            try:
                lit = repr(int(operand))
            except (TypeError, ValueError):
                try:
                    lit = repr(float(operand))
                except (TypeError, ValueError):
                    lit = repr(operand)
            return f"ax.{_SIMPLE_FILTER_OPS[op]}({col}, {lit})"
        self.fail(node, ctx, f"unsupported simple-filter operator {op!r}")
        return None


@register("Formula")
class FormulaHandler(ToolHandler):
    """Formula: adds or overwrites columns, one expression per output field."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Formula")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        ctx.emit(f"{var} = {in_var}.copy()")
        fields = node.config.findall("FormulaFields/FormulaField")
        if not fields:
            self.fail(node, ctx, "Formula tool defines no formula fields")
            return
        for f in fields:
            target = f.get("field")
            expression = f.get("expression", "")
            ayx_type = f.get("type")
            if not target:
                self.fail(node, ctx, "FormulaField without a target field name")
                continue
            code = self.formula(node, ctx, expression, col_ref(var))
            if code is None:
                continue
            ctx.emit(f"{var}[{target!r}] = {code}")
            if ayx_type:
                ctx.emit(
                    f"{var}[{target!r}] = ax.convert_type({var}[{target!r}], {ayx_type!r})"
                )


@register("MultiFieldFormula")
class MultiFieldFormulaHandler(ToolHandler):
    """Multi-Field Formula: one expression applied to several columns.

    The ``[_CurrentField_]`` placeholder is unrolled per selected field at
    transpile time.
    """

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Multi-Field Formula")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        ctx.emit(f"{var} = {in_var}.copy()")
        expression = text_of(node.config, "Expression", "") or ""
        fields = field_list(node.config, "Fields", attr="name")
        fields = [f for f in fields if f != "*Unknown"]
        copy_output = bool_attr(node.config, "CopyOutput")
        addon = text_of(node.config, "NewFieldAddOn", "_2") or "_2"
        position = (value_attr(node.config, "NewFieldPosition")
                    or text_of(node.config, "NewFieldPosition") or "Suffix")
        ayx_type = text_of(node.config, "FieldType")
        if not fields:
            self.fail(node, ctx, "Multi-Field Formula selects no fields")
            return
        for fld in fields:
            if copy_output:
                target = (addon + fld) if position.lower() == "prefix" else (fld + addon)
            else:
                target = fld

            def ref(name: str, offset: int, _fld=fld) -> str:
                if name == "_CurrentField_":
                    name = _fld
                if offset == 0:
                    return f"{var}[{name!r}]"
                return f"{var}[{name!r}].shift({-offset})"

            code = self.formula(node, ctx, expression, ref)
            if code is None:
                continue
            ctx.emit(f"{var}[{target!r}] = {code}")
            if ayx_type:
                ctx.emit(f"{var}[{target!r}] = ax.convert_type({var}[{target!r}], {ayx_type!r})")


@register("MultiRowFormula")
class MultiRowFormulaHandler(ToolHandler):
    """Multi-Row Formula: row loop in scalar mode with [Row-N:Field] references.

    Always emitted as an explicit loop (null-safe scalar operators) because the
    expression may reference its own output; ``<OtherRows>`` controls the value
    substituted for out-of-range rows (NULL by default, or 0).
    """

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Multi-Row Formula")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return

        update = bool_attr(node.config, "UpdateField", default=False)
        if update:
            target = text_of(node.config, "UpdateField_Name") or text_of(
                node.config, "UpdateFieldName"
            )
        else:
            target = text_of(node.config, "CreateField_Name")
        expression = text_of(node.config, "Expression", "") or ""
        groups = field_list(node.config, "GroupByFields")
        other = (text_of(node.config, "OtherRows", "NULL") or "NULL").strip().lower()
        missing_literal = "0" if other in ("0", "zero") else "None"
        ayx_type = text_of(node.config, "CreateField_Type")

        if not target:
            self.fail(node, ctx, "Multi-Row Formula has no target field")
            ctx.emit(f"{var} = {in_var}.copy()")
            return

        def ref(name: str, offset: int) -> str:
            return f"_get({name!r}, {offset})"

        code = self.formula(node, ctx, expression, ref, mode="scalar")
        if code is None:
            ctx.emit(f"{var} = {in_var}.copy()")
            return

        fn = f"_mrf_{node.tool_id}"
        ctx.emit(f"{var} = {in_var}.reset_index(drop=True).copy()")
        ctx.emit(f"def {fn}(_g):")
        ctx.emit("    _n = len(_g)")
        ctx.emit("    _data = {_c: _g[_c].tolist() for _c in _g.columns}")
        ctx.emit("    _vals = []")
        ctx.emit("    for _i in range(_n):")
        ctx.emit("        def _get(_name, _off, _i=_i):")
        ctx.emit("            _j = _i + _off")
        ctx.emit("            if _j < 0 or _j >= _n:")
        ctx.emit(f"                return {missing_literal}")
        ctx.emit(f"            if _name == {target!r} and _off < 0:")
        ctx.emit("                return _vals[_j]")
        if not update:
            # Reads of the not-yet-existing created field at offset >= 0
            ctx.emit(f"            if _name == {target!r} and _name not in _data:")
            ctx.emit(f"                return {missing_literal}")
        ctx.emit("            _v = _data[_name][_j]")
        ctx.emit("            return None if pd.isna(_v) else _v")
        ctx.emit(f"        _vals.append({code})")
        ctx.emit("    return pd.Series(_vals, index=_g.index, dtype=object)")
        if groups:
            parts = f"_parts_{node.tool_id}"
            ctx.emit(f"{parts} = []")
            ctx.emit(
                f"for _, _g in {var}.groupby({pylist(groups)}, sort=False, observed=True):"
            )
            ctx.emit(f"    {parts}.append({fn}(_g))")
            ctx.emit(f"{var}[{target!r}] = pd.concat({parts}).reindex({var}.index)")
        else:
            ctx.emit(f"{var}[{target!r}] = {fn}({var})")
        if ayx_type:
            ctx.emit(f"{var}[{target!r}] = ax.convert_type({var}[{target!r}], {ayx_type!r})")


@register("GenerateRows")
class GenerateRowsHandler(ToolHandler):
    """Generate Rows: scalar init/condition/loop expressions, optional input."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Generate Rows")
        in_var = ctx.input_var(node)  # optional
        var = ctx.new_output(node)

        update = bool_attr(node.config, "UpdateField", default=False)
        if update:
            target = text_of(node.config, "UpdateField_Name") or text_of(
                node.config, "UpdateFieldName"
            )
        else:
            target = text_of(node.config, "CreateField_Name")
        init_x = text_of(node.config, "Expression_Init", "") or ""
        cond_x = text_of(node.config, "Expression_Condition", "") or ""
        loop_x = text_of(node.config, "Expression_Loop", "") or ""
        ayx_type = text_of(node.config, "CreateField_Type")

        if not target or not cond_x or not loop_x:
            self.fail(node, ctx, "Generate Rows needs a target field and "
                                 "init/condition/loop expressions")
            ctx.emit(f"{var} = pd.DataFrame()")
            return

        def ref(name: str, offset: int) -> str:
            if name == target:
                return "_v"
            if in_var is None:
                raise_detail = f"formula references [{name}] but no input is connected"
                # Surfaced through self.formula's error handling below.
                raise LookupError(raise_detail)
            return f"_row[{name!r}]"

        try:
            init_c = self.formula(node, ctx, init_x, ref, mode="scalar")
            cond_c = self.formula(node, ctx, cond_x, ref, mode="scalar")
            loop_c = self.formula(node, ctx, loop_x, ref, mode="scalar")
        except LookupError as exc:
            self.fail(node, ctx, str(exc))
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        if init_c is None or cond_c is None or loop_c is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return

        rows = f"_rows_{node.tool_id}"
        ctx.emit(f"{rows} = []")
        if in_var is None:
            ctx.emit(f"_v = {init_c}")
            ctx.emit(f"while ax.truthy({cond_c}):")
            ctx.emit(f"    {rows}.append({{{target!r}: _v}})")
            ctx.emit(f"    if len({rows}) > 10_000_000:")
            ctx.emit("        raise RuntimeError('Generate Rows exceeded 10M rows')")
            ctx.emit(f"    _v = {loop_c}")
        else:
            ctx.emit(f"for _row in {in_var}.to_dict('records'):")
            ctx.emit(f"    _v = {init_c}")
            ctx.emit(f"    while ax.truthy({cond_c}):")
            ctx.emit(f"        _new = dict(_row); _new[{target!r}] = _v")
            ctx.emit(f"        {rows}.append(_new)")
            ctx.emit(f"        if len({rows}) > 10_000_000:")
            ctx.emit("            raise RuntimeError('Generate Rows exceeded 10M rows')")
            ctx.emit(f"        _v = {loop_c}")
        ctx.emit(f"{var} = pd.DataFrame({rows})")
        if ayx_type:
            ctx.emit(f"{var}[{target!r}] = ax.convert_type({var}[{target!r}], {ayx_type!r})")


@register("AlteryxSelect")
class SelectHandler(ToolHandler):
    """Select: choose, reorder, rename and retype columns."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Select")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return

        keep: list[str] = []
        renames: dict[str, str] = {}
        types: dict[str, str] = {}  # keyed by post-rename name
        dropped: list[str] = []
        unknown_selected = True
        for sf in node.config.findall("SelectFields/SelectField"):
            fld = sf.get("field", "")
            selected = (sf.get("selected", "True").lower() == "true")
            if fld == "*Unknown":
                unknown_selected = selected
                continue
            if not selected:
                dropped.append(fld)
                continue
            keep.append(fld)
            new_name = sf.get("rename")
            if new_name and new_name != fld:
                renames[fld] = new_name
            if sf.get("type"):
                types[new_name or fld] = sf.get("type")

        if unknown_selected:
            listed = set(keep) | set(dropped)
            ctx.emit(f"_sel = {pylist(keep)}")
            ctx.emit(
                f"_sel += [c for c in {in_var}.columns "
                f"if c not in set(_sel) and c not in {pylist(sorted(listed - set(keep)))}]"
            )
            ctx.emit(f"{var} = {in_var}[_sel].copy()")
        else:
            ctx.emit(f"{var} = {in_var}[{pylist(keep)}].copy()")
        if renames:
            ctx.emit(f"{var} = {var}.rename(columns={renames!r})")
        for col, ayx_type in types.items():
            ctx.emit(f"{var}[{col!r}] = ax.convert_type({var}[{col!r}], {ayx_type!r})")


@register("Sort")
class SortHandler(ToolHandler):
    """Sort: multi-key ascending/descending sort."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Sort")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        by: list[str] = []
        ascending: list[bool] = []
        for f in node.config.findall("SortInfo/Field"):
            by.append(f.get("field", ""))
            ascending.append(f.get("order", "Ascending").lower() != "descending")
        if not by:
            self.fail(node, ctx, "Sort tool has no sort fields")
            ctx.emit(f"{var} = {in_var}.copy()")
            return
        ctx.emit(
            f"{var} = {in_var}.sort_values(by={by!r}, ascending={ascending!r}, "
            "kind='mergesort').reset_index(drop=True)"
        )


@register("Unique")
class UniqueHandler(ToolHandler):
    """Unique: first occurrence per key to 'Unique', the rest to 'Dupes'."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Unique")
        in_var = self.require_input(node, ctx)
        u_var = ctx.new_output(node, "Unique")
        d_var = ctx.new_output(node, "Dupes")
        if in_var is None:
            ctx.emit(f"{u_var} = pd.DataFrame()")
            ctx.emit(f"{d_var} = pd.DataFrame()")
            return
        fields = field_list(node.config, "UniqueFields")
        subset = f"subset={pylist(fields)}, " if fields else ""
        mask = f"_dups_{node.tool_id}"
        ctx.emit(f"{mask} = {in_var}.duplicated({subset}keep='first')")
        ctx.emit(f"{u_var} = {in_var}[~{mask}].copy()")
        ctx.emit(f"{d_var} = {in_var}[{mask}].copy()")


@register("Sample")
class SampleHandler(ToolHandler):
    """Sample: First/Last/Skip/1-of-every-N rows, optionally per group."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Sample")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        mode = (text_of(node.config, "Mode", "First") or "First").strip()
        n = int(value_attr(node.config, "N", "1") or text_of(node.config, "N", "1") or 1)
        groups = field_list(node.config, "GroupFields")

        ops = {
            "First": f".head({n})",
            "Last": f".tail({n})",
            "Skip": f".iloc[{n}:]",
            "OneInN": f".iloc[::{n}]",
        }
        op = ops.get(mode)
        if op is None:
            self.fail(node, ctx, f"unsupported Sample mode {mode!r}")
            ctx.emit(f"{var} = {in_var}.copy()")
            return
        if groups:
            if mode == "First":
                ctx.emit(
                    f"{var} = {in_var}.groupby({pylist(groups)}, sort=False, observed=True)"
                    f".head({n}).copy()"
                )
            elif mode == "Last":
                ctx.emit(
                    f"{var} = {in_var}.groupby({pylist(groups)}, sort=False, observed=True)"
                    f".tail({n}).copy()"
                )
            else:
                ctx.emit(
                    f"{var} = {in_var}.groupby({pylist(groups)}, sort=False, observed=True,"
                    f" group_keys=False).apply(lambda _g: _g{op}).copy()"
                )
        else:
            ctx.emit(f"{var} = {in_var}{op}.copy()")


@register("RandomRecords", "RandomSample")
class RandomRecordsHandler(ToolHandler):
    """Random sample: N records or a percentage, with an optional seed."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Random Sample")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        seed = value_attr(node.config, "Seed") or text_of(node.config, "Seed") or "1"
        n = value_attr(node.config, "NRecords") or text_of(node.config, "NRecords")
        pct = value_attr(node.config, "Percent") or text_of(node.config, "Percent")
        if n:
            ctx.emit(
                f"{var} = {in_var}.sample(n=min({int(n)}, len({in_var})), "
                f"random_state={int(seed)}).sort_index().reset_index(drop=True)"
            )
        else:
            frac = float(pct or 50) / 100.0
            ctx.emit(
                f"{var} = {in_var}.sample(frac={frac}, random_state={int(seed)})"
                ".sort_index().reset_index(drop=True)"
            )


@register("RecordID")
class RecordIDHandler(ToolHandler):
    """Record ID: sequential id column at the front or back of the frame."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Record ID")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        name = text_of(node.config, "FieldName", "RecordID") or "RecordID"
        start = int(text_of(node.config, "StartValue", "1") or 1)
        position = (text_of(node.config, "Position", "0") or "0").strip()
        ctx.emit(f"{var} = {in_var}.copy()")
        if position == "0":
            ctx.emit(
                f"{var}.insert(0, {name!r}, range({start}, {start} + len({var})))"
            )
        else:
            ctx.emit(f"{var}[{name!r}] = range({start}, {start} + len({var}))")


@register("SelectRecords")
class SelectRecordsHandler(ToolHandler):
    """Select Records: 1-based row ranges like ``1,3,5-7,10+``."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Select Records")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        spec = (text_of(node.config, "Ranges", "") or "").strip()
        if not spec:
            self.fail(node, ctx, "Select Records has no row ranges configured")
            ctx.emit(f"{var} = {in_var}.copy()")
            return
        pieces = []
        for part in spec.replace("\n", ",").split(","):
            part = part.strip()
            if not part:
                continue
            if part.endswith("+"):
                pieces.append(f"{in_var}.iloc[{int(part[:-1]) - 1}:]")
            elif "-" in part:
                lo, hi = part.split("-", 1)
                pieces.append(f"{in_var}.iloc[{int(lo) - 1}:{int(hi)}]")
            else:
                idx = int(part) - 1
                pieces.append(f"{in_var}.iloc[{idx}:{idx + 1}]")
        joined = ", ".join(pieces)
        ctx.emit(f"{var} = pd.concat([{joined}]).reset_index(drop=True)")


@register("Cleanse.yxmc")
class DataCleansingHandler(ToolHandler):
    """Data Cleansing macro: best-effort support for the common options.

    Recognised macro Values (names as stored by Alteryx Designer):
    null-column/row removal, null replacement, whitespace trimming and
    case modification. Unrecognised options generate a warning.
    """

    FIELDS_KEY = "List Box (11)"
    NULL_COLS = "Check Box (84)"
    NULL_ROWS = "Check Box (117)"
    REPLACE_BLANK = "Check Box (15)"
    REPLACE_ZERO = "Check Box (109)"
    TRIM_WS = "Check Box (122)"
    CASE_ENABLED = "Check Box (test)"
    CASE_KEY = "Drop Down (81)"

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Data Cleansing")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        values = {
            v.get("name"): (v.text or "").strip()
            for v in node.config.findall("Value")
        }
        ctx.emit(f"{var} = {in_var}.copy()")

        raw_fields = values.get(self.FIELDS_KEY, "")
        fields = [f.strip().strip('"') for f in raw_fields.split(",") if f.strip().strip('"')]
        cols_expr = pylist(fields) if fields else f"list({var}.columns)"

        if values.get(self.NULL_COLS, "").lower() == "true":
            ctx.emit(f"{var} = {var}.dropna(axis=1, how='all')")
        if values.get(self.NULL_ROWS, "").lower() == "true":
            ctx.emit(f"{var} = {var}.dropna(axis=0, how='all').reset_index(drop=True)")
        ctx.emit(f"_cln_cols = [c for c in {cols_expr} if c in {var}.columns]")
        if values.get(self.REPLACE_BLANK, "").lower() == "true":
            ctx.emit("for _c in _cln_cols:")
            ctx.emit(f"    if pd.api.types.is_string_dtype({var}[_c].dtype):")
            ctx.emit(f"        {var}[_c] = {var}[_c].fillna('')")
        if values.get(self.REPLACE_ZERO, "").lower() == "true":
            ctx.emit("for _c in _cln_cols:")
            ctx.emit(f"    if pd.api.types.is_numeric_dtype({var}[_c]):")
            ctx.emit(f"        {var}[_c] = {var}[_c].fillna(0)")
        if values.get(self.TRIM_WS, "").lower() == "true":
            ctx.emit("for _c in _cln_cols:")
            ctx.emit(f"    if pd.api.types.is_string_dtype({var}[_c].dtype):")
            ctx.emit(f"        {var}[_c] = {var}[_c].str.strip()")
        case = values.get(self.CASE_KEY, "").lower()
        if case in ("upper", "lower", "title"):
            ctx.emit("for _c in _cln_cols:")
            ctx.emit(f"    if pd.api.types.is_string_dtype({var}[_c].dtype):")
            ctx.emit(f"        {var}[_c] = {var}[_c].str.{case}()")

        known = {self.FIELDS_KEY, self.NULL_COLS, self.NULL_ROWS, self.REPLACE_BLANK,
                 self.REPLACE_ZERO, self.TRIM_WS, self.CASE_KEY, self.CASE_ENABLED}
        for name, val in values.items():
            if name not in known and val.lower() == "true":
                ctx.warn(
                    f"Tool {node.tool_id} (Data Cleansing): option {name!r} not supported"
                )
