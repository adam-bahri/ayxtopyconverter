"""AST node types produced by the formula parser."""

from __future__ import annotations

from dataclasses import dataclass, field


class Node:
    """Base class for formula AST nodes."""

    def fields_referenced(self) -> set[tuple[str, int]]:
        """Return the set of ``(field_name, row_offset)`` pairs used below this node."""
        out: set[tuple[str, int]] = set()
        _collect_fields(self, out)
        return out


@dataclass
class Number(Node):
    value: float | int


@dataclass
class String(Node):
    value: str


@dataclass
class Boolean(Node):
    value: bool


@dataclass
class Field(Node):
    """A ``[Name]`` or ``[Row-1:Name]`` reference (offset -1 = previous row)."""

    name: str
    row_offset: int = 0


@dataclass
class Unary(Node):
    op: str  # '-' or 'NOT'
    operand: Node


@dataclass
class Binary(Node):
    op: str  # '+', '-', '*', '/', '=', '!=', '<', '<=', '>', '>=', 'AND', 'OR'
    left: Node
    right: Node


@dataclass
class Call(Node):
    """Function call; ``name`` is lowercased at parse time."""

    name: str
    args: list[Node] = field(default_factory=list)


@dataclass
class InList(Node):
    """``expr IN (a, b, c)`` — negated for ``NOT IN``."""

    value: Node
    items: list[Node] = field(default_factory=list)
    negated: bool = False


@dataclass
class IfExpr(Node):
    """IF / ELSEIF / THEN / ELSE / ENDIF chain."""

    branches: list[tuple[Node, Node]] = field(default_factory=list)  # (cond, value)
    orelse: Node | None = None


def _collect_fields(node: Node, out: set[tuple[str, int]]) -> None:
    if isinstance(node, Field):
        out.add((node.name, node.row_offset))
    elif isinstance(node, Unary):
        _collect_fields(node.operand, out)
    elif isinstance(node, Binary):
        _collect_fields(node.left, out)
        _collect_fields(node.right, out)
    elif isinstance(node, Call):
        for a in node.args:
            _collect_fields(a, out)
    elif isinstance(node, InList):
        _collect_fields(node.value, out)
        for a in node.items:
            _collect_fields(a, out)
    elif isinstance(node, IfExpr):
        for cond, val in node.branches:
            _collect_fields(cond, out)
            _collect_fields(val, out)
        if node.orelse is not None:
            _collect_fields(node.orelse, out)
