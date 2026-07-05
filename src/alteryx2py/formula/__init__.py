"""Alteryx formula language front-end: lexer, Pratt parser, Python emitters."""

from alteryx2py.formula.emitter import EmitContext, emit
from alteryx2py.formula.parser import FormulaError, parse

__all__ = ["parse", "emit", "EmitContext", "FormulaError"]


def translate(expression: str, ctx: "EmitContext") -> str:
    """Parse an Alteryx formula and emit Python source in one call.

    Args:
        expression: Alteryx formula source, e.g. ``IF [x] > 1 THEN 'hi' ELSE 'lo' ENDIF``.
        ctx: Emission context (mode + field reference resolver).

    Returns:
        A Python expression string.
    """
    return emit(parse(expression), ctx)
