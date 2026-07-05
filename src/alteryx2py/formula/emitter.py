"""Emit Python source from a formula AST, in vector or scalar mode.

Vector mode produces pandas-Series expressions (``df["x"] + 1``); scalar mode
produces null-safe expressions over plain Python values for use inside row
loops (``ax.s_add(row["x"], 1)``).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from alteryx2py.errors import FormulaError
from alteryx2py.formula import ast_nodes as ast

# Alteryx function name (lowercase) -> axruntime function name.
FUNCTION_MAP: dict[str, str] = {
    # string
    "uppercase": "uppercase",
    "lowercase": "lowercase",
    "titlecase": "titlecase",
    "trim": "trim",
    "trimleft": "trimleft",
    "trimright": "trimright",
    "length": "length",
    "left": "left",
    "right": "right",
    "substring": "substring",
    "contains": "contains",
    "startswith": "startswith",
    "endswith": "endswith",
    "findstring": "findstring",
    "replace": "replace",
    "replacechar": "replacechar",
    "padleft": "padleft",
    "padright": "padright",
    "reversestring": "reversestring",
    "getword": "getword",
    "countwords": "countwords",
    "regex_match": "regex_match",
    "regex_replace": "regex_replace",
    "regex_countmatches": "regex_countmatches",
    "charfromint": "charfromint",
    "chartoint": "chartoint",
    "uuidcreate": "uuidcreate",
    # math
    "abs": "absolute",
    "ceil": "ceil",
    "floor": "floor",
    "round": "round_",
    "sqrt": "sqrt",
    "pow": "pow_",
    "exp": "exp",
    "log": "log",
    "log10": "log10",
    "mod": "mod",
    "min": "minimum",
    "max": "maximum",
    "average": "average",
    "median": "median",
    "sin": "sin",
    "cos": "cos",
    "tan": "tan",
    "asin": "asin",
    "acos": "acos",
    "atan": "atan",
    "atan2": "atan2",
    "pi": "pi",
    "rand": "rand",
    "randint": "randint",
    # conversion / tests
    "tonumber": "tonumber",
    "tostring": "tostring",
    "todate": "todate",
    "todatetime": "todatetime",
    "isnull": "isnull",
    "isempty": "isempty",
    "isinteger": "isinteger",
    "isnumber": "isnumber",
    "isstring": "isstring",
    "null": "null",
    "iif": "iif",
    "switch": "switch",
    # datetime
    "datetimenow": "datetimenow",
    "datetimetoday": "datetimetoday",
    "datetimeparse": "datetimeparse",
    "datetimeformat": "datetimeformat",
    "datetimeadd": "datetimeadd",
    "datetimediff": "datetimediff",
    "datetimeyear": "datetimeyear",
    "datetimemonth": "datetimemonth",
    "datetimeday": "datetimeday",
    "datetimehour": "datetimehour",
    "datetimeminutes": "datetimeminutes",
    "datetimeseconds": "datetimeseconds",
    "datetimefirstofmonth": "datetimefirstofmonth",
    "datetimelastofmonth": "datetimelastofmonth",
    "datetimetrim": "datetimetrim",
}

_SCALAR_BINOPS = {
    "+": "s_add",
    "-": "s_sub",
    "*": "s_mul",
    "/": "s_div",
    "=": "s_eq",
    "!=": "s_ne",
    "<": "s_lt",
    "<=": "s_le",
    ">": "s_gt",
    ">=": "s_ge",
    "AND": "s_and",
    "OR": "s_or",
}

# Vector comparisons go through null-propagating runtime helpers so that
# NULL > 5 stays NULL (Kleene logic) instead of pandas' False.
_VECTOR_CMP_FN = {"=": "v_eq", "!=": "v_ne", "<": "v_lt", "<=": "v_le",
                  ">": "v_gt", ">=": "v_ge"}


def _default_field_ref(name: str, offset: int) -> str:  # pragma: no cover
    raise FormulaError(f"No field resolver configured (field [{name}])")


@dataclass
class EmitContext:
    """Controls how the emitter renders field references and operators.

    Attributes:
        mode: ``"vector"`` (pandas Series expressions) or ``"scalar"``
            (null-safe expressions over Python scalars, for row loops).
        field_ref: Callback mapping ``(field_name, row_offset)`` to a Python
            expression string; row_offset is 0 for plain ``[Field]`` refs,
            -1 for ``[Row-1:Field]`` etc.
        runtime: Name under which the runtime module is imported.
    """

    mode: str = "vector"
    field_ref: Callable[[str, int], str] = field(default=_default_field_ref)
    runtime: str = "ax"


def emit(node: ast.Node, ctx: EmitContext) -> str:
    """Render an AST as a Python expression string.

    Raises:
        FormulaError: if the AST calls a function alteryx2py does not support.
    """
    return _Emitter(ctx).emit(node)


class _Emitter:
    def __init__(self, ctx: EmitContext):
        self.ctx = ctx
        self.ax = ctx.runtime

    def emit(self, node: ast.Node) -> str:
        method = getattr(self, "_emit_" + type(node).__name__.lower())
        return method(node)

    # -- leaves --------------------------------------------------------------

    def _emit_number(self, node: ast.Number) -> str:
        return repr(node.value)

    def _emit_string(self, node: ast.String) -> str:
        return repr(node.value)

    def _emit_boolean(self, node: ast.Boolean) -> str:
        return "True" if node.value else "False"

    def _emit_field(self, node: ast.Field) -> str:
        return self.ctx.field_ref(node.name, node.row_offset)

    # -- operators -----------------------------------------------------------

    def _emit_unary(self, node: ast.Unary) -> str:
        inner = self.emit(node.operand)
        if self.ctx.mode == "scalar":
            fn = "s_neg" if node.op == "-" else "s_not"
            return f"{self.ax}.{fn}({inner})"
        if node.op == "-":
            return f"(-({inner}))"
        return f"(~{self.ax}.kb({inner}))"

    def _emit_binary(self, node: ast.Binary) -> str:
        left = self.emit(node.left)
        right = self.emit(node.right)
        if self.ctx.mode == "scalar":
            fn = _SCALAR_BINOPS[node.op]
            return f"{self.ax}.{fn}({left}, {right})"
        if node.op in ("AND", "OR"):
            sym = "&" if node.op == "AND" else "|"
            return f"({self.ax}.kb({left}) {sym} {self.ax}.kb({right}))"
        if node.op in _VECTOR_CMP_FN:
            return f"{self.ax}.{_VECTOR_CMP_FN[node.op]}({left}, {right})"
        return f"({left} {node.op} {right})"

    def _emit_inlist(self, node: ast.InList) -> str:
        value = self.emit(node.value)
        items = ", ".join(self.emit(i) for i in node.items)
        if self.ctx.mode == "scalar":
            expr = f"{self.ax}.s_in({value}, ({items},))"
            return f"{self.ax}.s_not({expr})" if node.negated else expr
        expr = f"{self.ax}.isin({value}, ({items},))"
        return f"(~{self.ax}.kb({expr}))" if node.negated else expr

    def _emit_ifexpr(self, node: ast.IfExpr) -> str:
        orelse = self.emit(node.orelse) if node.orelse is not None else "None"
        if self.ctx.mode == "scalar":
            out = orelse
            for cond, val in reversed(node.branches):
                out = f"({self.emit(val)} if {self.ax}.truthy({self.emit(cond)}) else {out})"
            return out
        pairs = ", ".join(
            f"({self.emit(cond)}, {self.emit(val)})" for cond, val in node.branches
        )
        return f"{self.ax}.select_chain([{pairs}], {orelse})"

    def _emit_call(self, node: ast.Call) -> str:
        target = FUNCTION_MAP.get(node.name)
        if target is None:
            raise FormulaError(f"Unsupported Alteryx function: {node.name}()")
        args = ", ".join(self.emit(a) for a in node.args)
        return f"{self.ax}.{target}({args})"
