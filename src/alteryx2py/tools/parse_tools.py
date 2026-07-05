"""Handlers for Parse-category tools (Text to Columns, RegEx, DateTime)."""

from __future__ import annotations

import re

from alteryx2py.codegen import GenContext
from alteryx2py.tools.base import ToolHandler, bool_attr, register, text_of, value_attr
from alteryx2py.workflow import ToolNode


@register("TextToColumns")
class TextToColumnsHandler(ToolHandler):
    """Text to Columns: split one column on delimiter chars, to columns or rows."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Text To Columns")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        fld = text_of(node.config, "Field")
        delims = value_attr(node.config, "Delimeters", ",") or ","
        n_fields = int(value_attr(node.config, "NumFields", "1")
                       or text_of(node.config, "NumFields", "1") or 1)
        root = text_of(node.config, "RootName") or fld
        to_rows = bool_attr(node.config, "SplitToRows")
        if not fld:
            self.fail(node, ctx, "Text To Columns has no input field configured")
            ctx.emit(f"{var} = {in_var}.copy()")
            return
        # Each character in the delimiter string is an individual delimiter.
        pattern = "[" + re.escape(delims) + "]"
        tid = node.tool_id
        if to_rows:
            ctx.emit(f"{var} = {in_var}.copy()")
            ctx.emit(f"{var}[{fld!r}] = {var}[{fld!r}].astype('string')"
                     f".str.split({pattern!r}, regex=True)")
            ctx.emit(f"{var} = {var}.explode({fld!r}, ignore_index=True)")
            return
        parts = f"_split_{tid}"
        ctx.emit(f"{parts} = {in_var}[{fld!r}].astype('string')"
                 f".str.split({pattern!r}, n={n_fields - 1}, regex=True, expand=True)")
        ctx.emit(f"{parts} = {parts}.reindex(columns=range({n_fields}))")
        names = [f"{root}{i}" for i in range(1, n_fields + 1)]
        ctx.emit(f"{parts}.columns = {names!r}")
        ctx.emit(f"{var} = pd.concat([{in_var}.reset_index(drop=True), "
                 f"{parts}.reset_index(drop=True)], axis=1)")


@register("RegEx")
class RegExHandler(ToolHandler):
    """RegEx tool: Match, Replace and ParseSimple methods."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "RegEx")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        fld = text_of(node.config, "Field")
        pattern = value_attr(node.config, "RegExExpression", "") or ""
        # Alteryx historically misspells this attribute ("CaseInsensitve").
        ci = (bool_attr(node.config, "CaseInsensitve", default=False)
              or bool_attr(node.config, "CaseInsensitive", default=False))
        method = (text_of(node.config, "Method", "Match") or "Match").strip()
        if not fld or not pattern:
            self.fail(node, ctx, "RegEx tool needs a field and a regular expression")
            ctx.emit(f"{var} = {in_var}.copy()")
            return
        try:
            group_count = re.compile(pattern).groups
        except re.error as exc:
            self.fail(node, ctx, f"invalid regular expression {pattern!r}: {exc}")
            ctx.emit(f"{var} = {in_var}.copy()")
            return
        flags = ", flags=__import__('re').IGNORECASE" if ci else ""
        ctx.emit(f"{var} = {in_var}.copy()")
        method_l = method.lower()
        if method_l == "match":
            out_field = (text_of(node.config, "Match/Field")
                         or f"{fld}_Matched")
            ctx.emit(f"{var}[{out_field!r}] = {var}[{fld!r}].astype('string')"
                     f".str.fullmatch({pattern!r}{flags}).astype('boolean')")
        elif method_l == "replace":
            repl_el = node.config.find("Replace")
            repl = repl_el.get("expression", "") if repl_el is not None else ""
            py_repl = re.sub(r"\$(\d+)", r"\\\1", repl)
            copy_unmatched = (repl_el is None
                              or (repl_el.get("copyUnmatched", "True").lower() == "true"))
            ctx.emit(f"{var}[{fld!r}] = {var}[{fld!r}].astype('string')"
                     f".str.replace({pattern!r}, {py_repl!r}, regex=True{flags})")
            if not copy_unmatched:
                ctx.warn(f"Tool {node.tool_id} (RegEx): copyUnmatched=False is "
                         "approximated by keeping the original value")
        elif method_l == "parsesimple":
            if group_count == 0:
                self.fail(node, ctx, "ParseSimple needs capture groups in the pattern")
                return
            root = text_of(node.config, "ParseSimple/RootName") or fld
            names = [f"{root}{i}" for i in range(1, group_count + 1)]
            tid = node.tool_id
            ctx.emit(f"_rx_{tid} = {var}[{fld!r}].astype('string')"
                     f".str.extract({pattern!r}{flags})")
            ctx.emit(f"_rx_{tid}.columns = {names!r}")
            ctx.emit(f"{var} = pd.concat([{var}.reset_index(drop=True), "
                     f"_rx_{tid}.reset_index(drop=True)], axis=1)")
        else:
            self.fail(node, ctx, f"unsupported RegEx method {method!r}")


@register("DateTime")
class DateTimeHandler(ToolHandler):
    """DateTime tool: string <-> datetime conversion with Alteryx format tokens."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "DateTime")
        in_var = self.require_input(node, ctx)
        var = ctx.new_output(node)
        if in_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        src = text_of(node.config, "InputFieldName")
        out = text_of(node.config, "OutputFieldName", "DateTime_Out") or "DateTime_Out"
        fmt = text_of(node.config, "Format", "") or ""
        is_from = bool_attr(node.config, "IsFrom", default=True)
        if not src or not fmt:
            self.fail(node, ctx, "DateTime tool needs an input field and a format")
            ctx.emit(f"{var} = {in_var}.copy()")
            return
        ctx.emit(f"{var} = {in_var}.copy()")
        fn = "datetimeparse" if is_from else "datetimeformat"
        ctx.emit(f"{var}[{out!r}] = ax.{fn}({var}[{src!r}], {fmt!r})")
