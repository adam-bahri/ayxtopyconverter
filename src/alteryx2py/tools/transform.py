"""Handlers for Transform-category tools (Summarize, Cross Tab, Transpose, ...)."""

from __future__ import annotations

import re

from alteryx2py.codegen import GenContext
from alteryx2py.tools.base import ToolHandler, field_list, pylist, register
from alteryx2py.workflow import ToolNode

# Alteryx summarize action -> (pandas aggfunc source, default name prefix)
_AGG_MAP = {
    "sum": ("'sum'", "Sum"),
    "count": ("'size'", "Count"),
    "countdistinct": ("'nunique'", "CountDistinct"),
    "countnonnull": ("'count'", "CountNonNull"),
    "countnull": ("lambda s: s.isna().sum()", "CountNull"),
    "min": ("'min'", "Min"),
    "max": ("'max'", "Max"),
    "avg": ("'mean'", "Avg"),
    "median": ("'median'", "Median"),
    "stddev": ("'std'", "StdDev"),
    "var": ("'var'", "Var"),
    "first": ("'first'", "First"),
    "last": ("'last'", "Last"),
}


@register("Summarize")
class SummarizeHandler(ToolHandler):
    """Summarize: group-by + aggregation via named aggs (observed=True)."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Summarize")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        group_cols: list[tuple[str, str]] = []  # (field, rename)
        aggs: list[tuple[str, str, str]] = []  # (out_name, field, aggfunc source)
        for sf in node.config.findall("SummarizeFields/SummarizeField"):
            fld = sf.get("field", "")
            action = (sf.get("action", "") or "").lower()
            rename = sf.get("rename") or None
            if action == "groupby":
                group_cols.append((fld, rename or fld))
                continue
            if action == "concat":
                sep = sf.get("separator", ",")
                src = f"lambda s: {sep!r}.join(s.dropna().astype(str))"
                aggs.append((rename or f"Concat_{fld}", fld, src))
                continue
            if action not in _AGG_MAP:
                self.fail(node, ctx, f"unsupported summarize action {action!r} "
                                     f"on field {fld!r}")
                continue
            src, prefix = _AGG_MAP[action]
            aggs.append((rename or f"{prefix}_{fld}", fld, src))
        if not aggs and not group_cols:
            self.fail(node, ctx, "Summarize tool has nothing to aggregate")
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        if group_cols:
            keys = [g[0] for g in group_cols]
            named = ", ".join(
                f"**{{{out!r}: ({fld!r}, {src})}}" for out, fld, src in aggs
            )
            gb = (f"{in_var}.groupby({pylist(keys)}, sort=True, observed=True, "
                  "dropna=False)")
            if aggs:
                ctx.emit(f"{var} = {gb}.agg({named}).reset_index()")
            else:
                ctx.emit(f"{var} = {gb}.size().reset_index()[{pylist(keys)}]")
            renames = {f: r for f, r in group_cols if f != r}
            if renames:
                ctx.emit(f"{var} = {var}.rename(columns={renames!r})")
        else:
            ctx.emit(f"{var} = pd.DataFrame({{")
            for out, fld, src in aggs:
                if src == "'size'":
                    ctx.emit(f"    {out!r}: [len({in_var})],")
                elif src.startswith("lambda"):
                    ctx.emit(f"    {out!r}: [({src})({in_var}[{fld!r}])],")
                else:
                    ctx.emit(f"    {out!r}: [{in_var}[{fld!r}].agg({src})],")
            ctx.emit("})")


@register("CrossTab")
class CrossTabHandler(ToolHandler):
    """Cross Tab: pivot header-field values into columns."""

    _METHODS = {
        "sum": "'sum'",
        "count": "'count'",
        "avg": "'mean'",
        "min": "'min'",
        "max": "'max'",
        "first": "'first'",
        "last": "'last'",
        "concat": "lambda s: ','.join(s.dropna().astype(str))",
    }

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Cross Tab")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        groups = field_list(node.config, "GroupFields")
        header_el = node.config.find("HeaderField")
        data_el = node.config.find("DataField")
        header = header_el.get("field") if header_el is not None else None
        data = data_el.get("field") if data_el is not None else None
        methods = [m.get("method", "Sum")
                   for m in node.config.findall("Methods/Method")] or ["Sum"]
        method = methods[0].lower()
        if len(methods) > 1:
            ctx.warn(f"Tool {node.tool_id} (Cross Tab): only the first method "
                     f"({methods[0]}) is converted")
        if not header or not data:
            self.fail(node, ctx, "Cross Tab needs both a header field and a data field")
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        aggfunc = self._METHODS.get(method)
        if aggfunc is None:
            self.fail(node, ctx, f"unsupported Cross Tab method {method!r}")
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        tid = node.tool_id
        if groups:
            ctx.emit(f"{var} = {in_var}.pivot_table(index={pylist(groups)}, "
                     f"columns={header!r}, values={data!r}, aggfunc={aggfunc}, "
                     "observed=True)")
        else:
            ctx.emit(f"_ct_{tid} = {in_var}.copy()")
            ctx.emit(f"_ct_{tid}['_dummy'] = 0")
            ctx.emit(f"{var} = _ct_{tid}.pivot_table(index=['_dummy'], "
                     f"columns={header!r}, values={data!r}, aggfunc={aggfunc}, "
                     "observed=True)")
        # Alteryx sanitizes header values into field names ([^\w] -> '_').
        ctx.emit(f"{var}.columns = [__import__('re').sub(r'[^0-9a-zA-Z_]', '_', str(c)) "
                 f"for c in {var}.columns]")
        ctx.emit(f"{var} = {var}.reset_index()")
        if not groups:
            ctx.emit(f"{var} = {var}.drop(columns=['_dummy'])")


@register("Transpose")
class TransposeHandler(ToolHandler):
    """Transpose: melt data fields into Name/Value pairs."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Transpose")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        keys = field_list(node.config, "KeyFields")
        data = [f for f in field_list(node.config, "DataFields") if f != "*Unknown"]
        value_vars = pylist(data) if data else (
            f"[c for c in {in_var}.columns if c not in {pylist(keys)}]"
        )
        ctx.emit(f"{var} = {in_var}.melt(id_vars={pylist(keys)}, "
                 f"value_vars={value_vars}, var_name='Name', value_name='Value')")


@register("RunningTotal")
class RunningTotalHandler(ToolHandler):
    """Running Total: cumulative sums, optionally per group."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Running Total")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        groups = field_list(node.config, "GroupByFields")
        fields = field_list(node.config, "RunningTotalFields")
        if not fields:
            self.fail(node, ctx, "Running Total has no fields to accumulate")
            ctx.emit(f"{var} = {in_var}.copy()")
            return
        ctx.emit(f"{var} = {in_var}.copy()")
        for fld in fields:
            out = f"RunTot_{fld}"
            if groups:
                ctx.emit(f"{var}[{out!r}] = {var}.groupby({pylist(groups)}, "
                         f"sort=False, observed=True)[{fld!r}].cumsum()")
            else:
                ctx.emit(f"{var}[{out!r}] = {var}[{fld!r}].cumsum()")


@register("CountRecords")
class CountRecordsHandler(ToolHandler):
    """Count Records: single-cell frame with the row count."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Count Records")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame({{'Count': [0]}})")
            return
        ctx.emit(f"{var} = pd.DataFrame({{'Count': [len({in_var})]}})")


def _sanitize(name: str) -> str:  # kept for potential reuse by future tools
    return re.sub(r"[^0-9a-zA-Z_]", "_", name)
