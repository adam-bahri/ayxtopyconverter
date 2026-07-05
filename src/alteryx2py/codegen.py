"""Walk the workflow DAG and generate a standalone pandas script."""

from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field

from alteryx2py import __version__
from alteryx2py.errors import UnsupportedToolError
from alteryx2py.workflow import Connection, ToolNode, Workflow

_ANCHOR_SANITIZE = re.compile(r"[^0-9a-zA-Z_]+")


@dataclass
class GenContext:
    """Mutable state shared by tool handlers while generating code.

    Handlers append lines with :meth:`emit`, resolve their inputs with
    :meth:`input_var`, and declare their outputs with :meth:`new_output`.
    """

    workflow: Workflow
    strict: bool = False
    lines: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    outputs: dict[tuple[str, str], str] = field(default_factory=dict)
    result_keys: dict[str, str] = field(default_factory=dict)  # result label -> var
    _tmp_counter: int = 0

    # -- code emission -------------------------------------------------------

    def emit(self, line: str = "") -> None:
        """Append one line of code to the generated main() body."""
        self.lines.append(line)

    def comment_header(self, node: ToolNode, title: str) -> None:
        """Emit the per-tool section header comment."""
        self.emit()
        suffix = f" — {node.annotation}" if node.annotation else ""
        self.emit(f"# --- Tool {node.tool_id}: {title}{suffix} ---")

    def warn(self, message: str) -> None:
        """Record a conversion warning (also surfaced in the script header)."""
        self.warnings.append(message)

    def tmp(self, prefix: str = "_t") -> str:
        """Return a fresh temporary variable name."""
        self._tmp_counter += 1
        return f"{prefix}{self._tmp_counter}"

    # -- dataflow ------------------------------------------------------------

    def new_output(self, node: ToolNode, anchor: str = "Output") -> str:
        """Register and return the variable name for a tool output anchor."""
        if anchor == "Output":
            var = f"df_{node.tool_id}"
            key = node.tool_id
        else:
            clean = _ANCHOR_SANITIZE.sub("_", anchor).strip("_").lower() or "out"
            var = f"df_{node.tool_id}_{clean}"
            key = f"{node.tool_id}:{anchor}"
        self.outputs[(node.tool_id, anchor)] = var
        self.result_keys[key] = var
        return var

    def anchor_used(self, node: ToolNode, anchor: str) -> bool:
        """True if any downstream connection consumes this output anchor."""
        return any(c.src_anchor == anchor for c in self.workflow.outgoing(node.tool_id))

    def input_conns(self, node: ToolNode) -> list[Connection]:
        """All connections feeding this node, in document order."""
        return self.workflow.incoming(node.tool_id)

    def var_of(self, conn: Connection) -> str | None:
        """Variable name carrying the data on a connection, if generated."""
        return self.outputs.get((conn.src, conn.src_anchor))

    def input_var(self, node: ToolNode, dst_anchor: str | None = None) -> str | None:
        """Resolve the input DataFrame variable for a node.

        Args:
            node: The consuming tool.
            dst_anchor: Restrict to a specific destination anchor name
                (e.g. ``"Left"``); when None the first incoming connection wins.

        Returns:
            The upstream variable name, or None if the anchor is unconnected
            or the upstream tool produced no output (e.g. it was skipped).
        """
        for conn in self.input_conns(node):
            if dst_anchor is None or conn.dst_anchor == dst_anchor:
                return self.var_of(conn)
        return None


class CodeGenerator:
    """Generates a complete Python script from a parsed workflow."""

    def __init__(self, workflow: Workflow, strict: bool = False, runtime_name: str = "axruntime"):
        self.workflow = workflow
        self.strict = strict
        self.runtime_name = runtime_name

    def generate(self) -> tuple[str, list[str]]:
        """Generate the script.

        Returns:
            ``(code, warnings)`` — the script text and conversion warnings.

        Raises:
            UnsupportedToolError: in strict mode, for any unhandled tool.
            ConversionError: in strict mode, for unconvertible configurations.
        """
        from alteryx2py.tools import get_handler  # late import to avoid cycle

        ctx = GenContext(self.workflow, strict=self.strict)
        for node in self.workflow.execution_order():
            handler = get_handler(node.tool_type)
            if handler is None:
                self._handle_unsupported(node, ctx)
                continue
            handler.emit(node, ctx)
        return self._render(ctx), ctx.warnings

    def _handle_unsupported(self, node: ToolNode, ctx: GenContext) -> None:
        if self.strict:
            raise UnsupportedToolError(node.tool_id, node.tool_type)
        ctx.warn(
            f"Tool {node.tool_id} ({node.tool_type}) is not supported; "
            "passing its input through unchanged"
        )
        ctx.comment_header(node, f"{node.tool_type} [UNSUPPORTED — PASSTHROUGH]")
        ctx.emit(f"# alteryx2py does not support {node.tool_type!r}.")
        ctx.emit("# The tool's first input (or an empty DataFrame) is passed through as-is.")
        in_var = ctx.input_var(node)
        anchors = {c.src_anchor for c in self.workflow.outgoing(node.tool_id)} or {"Output"}
        for anchor in sorted(anchors):
            var = ctx.new_output(node, anchor)
            ctx.emit(f"{var} = {in_var}.copy()" if in_var else f"{var} = pd.DataFrame()")

    def _render(self, ctx: GenContext) -> str:
        ts = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        header = [
            f'"""Generated by alteryx2py v{__version__} from {self.workflow.name} on {ts}.',
            "",
            "This script is standalone: it only needs pandas/numpy and the",
            "axruntime.py file that alteryx2py copies next to it.",
        ]
        if ctx.warnings:
            header.append("")
            header.append("CONVERSION WARNINGS:")
            header.extend(f"  - {w}" for w in ctx.warnings)
        header.append('"""')
        out = "\n".join(header) + "\n\n"
        out += "import numpy as np  # noqa: F401\n"
        out += "import pandas as pd\n\n"
        out += f"import {self.runtime_name} as ax  # noqa: F401\n\n\n"
        out += "def main():\n"
        body = ctx.lines or ["pass"]
        for line in body:
            out += f"    {line}\n" if line else "\n"
        out += "\n    _outputs = {\n"
        for key, var in ctx.result_keys.items():
            out += f"        {key!r}: {var},\n"
        out += "    }\n"
        out += "    return _outputs\n\n\n"
        out += 'if __name__ == "__main__":\n'
        out += "    main()\n"
        return out
