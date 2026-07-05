"""Handler base class, registry, and shared config/emission helpers."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Callable

from alteryx2py.codegen import GenContext
from alteryx2py.errors import ConversionError, FormulaError
from alteryx2py.formula import EmitContext, translate
from alteryx2py.workflow import ToolNode

REGISTRY: dict[str, ToolHandler] = {}


def register(*tool_types: str) -> Callable[[type], type]:
    """Class decorator registering a handler for one or more tool types."""

    def deco(cls: type) -> type:
        instance = cls()
        for t in tool_types:
            REGISTRY[t] = instance
        return cls

    return deco


class ToolHandler:
    """Base class for tool handlers.

    Subclasses implement :meth:`emit`, appending generated code to the
    context and registering their output DataFrame variables.
    """

    display_name = "Tool"

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        raise NotImplementedError  # pragma: no cover

    # -- shared helpers ------------------------------------------------------

    def fail(self, node: ToolNode, ctx: GenContext, detail: str) -> None:
        """Raise in strict mode; record a warning otherwise."""
        if ctx.strict:
            raise ConversionError(node.tool_id, node.tool_type, detail)
        ctx.warn(f"Tool {node.tool_id} ({node.tool_type}): {detail}")
        ctx.emit(f"# WARNING: {detail}")

    def require_input(self, node: ToolNode, ctx: GenContext,
                      dst_anchor: str | None = None) -> str | None:
        """Resolve an input variable, failing per strict policy when absent."""
        var = ctx.input_var(node, dst_anchor)
        if var is None:
            where = f" on anchor {dst_anchor!r}" if dst_anchor else ""
            self.fail(node, ctx, f"required input{where} is not connected")
        return var

    def passthrough(self, node: ToolNode, ctx: GenContext) -> None:
        """Emit a no-op: copy first input (or empty frame) to each used anchor."""
        in_var = ctx.input_var(node)
        anchors = {c.src_anchor for c in ctx.workflow.outgoing(node.tool_id)} or {"Output"}
        for anchor in sorted(anchors):
            var = ctx.new_output(node, anchor)
            ctx.emit(f"{var} = {in_var}.copy()" if in_var else f"{var} = pd.DataFrame()")

    def formula(self, node: ToolNode, ctx: GenContext, expression: str,
                field_ref: Callable[[str, int], str], mode: str = "vector") -> str | None:
        """Translate an Alteryx formula, converting FormulaError to strict policy.

        Returns:
            The emitted Python expression, or None when translation failed in
            non-strict mode (the caller should then skip this piece).
        """
        try:
            return translate(expression, EmitContext(mode=mode, field_ref=field_ref))
        except FormulaError as exc:
            detail = f"cannot convert formula {expression!r}: {exc}"
            if ctx.strict:
                raise ConversionError(node.tool_id, node.tool_type, detail) from exc
            ctx.warn(f"Tool {node.tool_id} ({node.tool_type}): {detail}")
            ctx.emit(f"# WARNING: skipped formula that failed to convert: {expression!r}")
            return None


def col_ref(df_var: str) -> Callable[[str, int], str]:
    """Vector-mode field resolver reading columns of ``df_var``.

    ``[Row-1:X]`` becomes ``df["X"].shift(1)`` (offset -1 -> shift(1)).
    """

    def ref(name: str, offset: int) -> str:
        if offset == 0:
            return f"{df_var}[{name!r}]"
        return f"{df_var}[{name!r}].shift({-offset})"

    return ref


# -- XML config helpers -------------------------------------------------------

def text_of(config: ET.Element, path: str, default: str | None = None) -> str | None:
    """Text content of a child element, or ``default`` when absent/empty."""
    el = config.find(path)
    if el is None or el.text is None:
        return default
    return el.text


def value_attr(config: ET.Element, path: str, default: str | None = None) -> str | None:
    """The ``value`` attribute of a child element (common yxmd idiom)."""
    el = config.find(path)
    if el is None:
        return default
    return el.get("value", default)


def bool_attr(config: ET.Element, path: str, default: bool = False) -> bool:
    """Interpret a ``value="True"`` attribute as a boolean."""
    raw = value_attr(config, path)
    if raw is None:
        return default
    return raw.strip().lower() == "true"


def field_list(config: ET.Element, path: str, attr: str = "field") -> list[str]:
    """Collect an attribute from all ``<Field>`` children under ``path``."""
    parent = config.find(path)
    if parent is None:
        return []
    return [el.get(attr) for el in parent.findall("Field") if el.get(attr)]


def pylist(items: list[str]) -> str:
    """Render a list of strings as Python source."""
    return "[" + ", ".join(repr(i) for i in items) + "]"
