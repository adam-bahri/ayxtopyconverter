"""Handlers for Input/Output tools and GUI-only no-op tools."""

from __future__ import annotations

from alteryx2py.codegen import GenContext
from alteryx2py.tools.base import ToolHandler, register, text_of, value_attr
from alteryx2py.workflow import ToolNode


def _literal(values: list[str]) -> tuple[str, list]:
    """Infer a column literal for Text Input data: try int, then float, else str."""
    def try_all(cast):
        out = []
        for v in values:
            if v == "" or v is None:
                out.append(None)
            else:
                out.append(cast(v))
        return out

    for cast in (int, float):
        try:
            return cast.__name__, try_all(cast)
        except (TypeError, ValueError):
            continue
    return "str", [("" if v is None else v) for v in values]


@register("TextInput")
class TextInputHandler(ToolHandler):
    """Text Input: inline data table defined in the workflow itself."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Text Input")
        names = [f.get("name") for f in node.config.findall("Fields/Field")]
        rows = []
        for r in node.config.findall("Data/r"):
            cells = [(c.text if c.text is not None else "") for c in r.findall("c")]
            cells += [""] * (len(names) - len(cells))
            rows.append(cells)
        var = ctx.new_output(node)
        if not names:
            self.fail(node, ctx, "Text Input has no fields defined")
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        ctx.emit(f"{var} = pd.DataFrame({{")
        for i, name in enumerate(names):
            _, col = _literal([row[i] for row in rows])
            ctx.emit(f"    {name!r}: {col!r},")
        ctx.emit("})")


@register("DbFileInput")
class InputDataHandler(ToolHandler):
    """Input Data: reads CSV (pyarrow engine when available) or Excel files."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Input Data")
        raw = text_of(node.config, "File", "") or ""
        # Excel paths look like "path.xlsx|||Sheet1$" or "...|||`Sheet1$`"
        path, _, sheet = raw.partition("|||")
        path = path.strip()
        sheet = sheet.strip().strip("`").rstrip("$")
        var = ctx.new_output(node)
        if not path:
            self.fail(node, ctx, "Input Data tool has no file path configured")
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        lower = path.lower()
        if lower.endswith(".csv"):
            opts = []
            delim = value_attr(node.config, "FormatSpecificOptions/Delimeter")
            if delim and delim not in (",", ""):
                opts.append(f"sep={delim!r}")
            first_row_data = value_attr(node.config, "FormatSpecificOptions/FirstRowData")
            header_from_text = text_of(node.config, "FormatSpecificOptions/FirstRowData")
            if (first_row_data or header_from_text or "").strip().lower() == "true":
                opts.append("header=None")
            args = ", ".join([repr(path)] + opts)
            ctx.emit(f"{var} = ax.read_csv({args})")
        elif lower.endswith((".xlsx", ".xls")):
            sheet_arg = f", sheet_name={sheet!r}" if sheet else ""
            ctx.emit(f"{var} = pd.read_excel({path!r}{sheet_arg})")
        else:
            self.fail(node, ctx, f"unsupported input file format: {path!r}")
            ctx.emit(f"{var} = pd.DataFrame()")


@register("DbFileOutput")
class OutputDataHandler(ToolHandler):
    """Output Data: writes CSV or Excel files."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Output Data")
        in_var = self.require_input(node, ctx)
        if in_var is None:
            return
        raw = text_of(node.config, "File", "") or ""
        path, _, sheet = raw.partition("|||")
        path = path.strip()
        sheet = sheet.strip().strip("`").rstrip("$")
        if not path:
            self.fail(node, ctx, "Output Data tool has no file path configured")
            return
        lower = path.lower()
        if lower.endswith(".csv"):
            ctx.emit(f"{in_var}.to_csv({path!r}, index=False)")
        elif lower.endswith((".xlsx", ".xls")):
            sheet_arg = f", sheet_name={sheet!r}" if sheet else ""
            ctx.emit(f"{in_var}.to_excel({path!r}, index=False{sheet_arg})")
        else:
            self.fail(node, ctx, f"unsupported output file format: {path!r}")


@register("BrowseV2", "Browse")
class BrowseHandler(ToolHandler):
    """Browse: no transformation; exposes its input in the results dict."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        in_var = ctx.input_var(node)
        if in_var is None:
            return
        ctx.comment_header(node, "Browse")
        var = ctx.new_output(node)
        ctx.emit(f"{var} = {in_var}")


@register("TextBox", "ToolContainer", "TextComment")
class NoOpHandler(ToolHandler):
    """Purely cosmetic tools (comments, containers): generate nothing."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        return
