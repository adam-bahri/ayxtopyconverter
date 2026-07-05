"""Pratt (top-down operator precedence) parser for Alteryx formulas."""

from __future__ import annotations

from alteryx2py.errors import FormulaError
from alteryx2py.formula import ast_nodes as ast
from alteryx2py.formula.lexer import (
    COMMA,
    EOF,
    FIELD,
    IDENT,
    LPAREN,
    NUMBER,
    OP,
    RPAREN,
    STRING,
    Token,
    tokenize,
)

__all__ = ["parse", "FormulaError"]

# Binding powers (higher = tighter).
_PREC_OR = 10
_PREC_AND = 20
_PREC_CMP = 30  # comparisons and IN
_PREC_ADD = 40
_PREC_MUL = 50
_PREC_UNARY = 60

_CMP_OPS = {"=", "==", "!=", "<>", "<", "<=", ">", ">="}
_NORMALIZED_CMP = {"=": "=", "==": "=", "<>": "!=", "!=": "!="}


class _Parser:
    def __init__(self, source: str):
        self.source = source
        self.tokens = tokenize(source)
        self.i = 0

    # -- token plumbing ----------------------------------------------------

    @property
    def cur(self) -> Token:
        return self.tokens[self.i]

    def advance(self) -> Token:
        tok = self.tokens[self.i]
        self.i += 1
        return tok

    def expect(self, kind: str, value: str | None = None) -> Token:
        tok = self.cur
        if tok.kind != kind or (value is not None and tok.value.lower() != value):
            want = value or kind
            raise FormulaError(f"Expected {want!r}, found {tok.value or 'end of formula'!r}",
                               pos=tok.pos)
        return self.advance()

    def _is_kw(self, word: str) -> bool:
        return self.cur.kind == IDENT and self.cur.value.lower() == word

    def _eat_kw(self, word: str) -> bool:
        if self._is_kw(word):
            self.advance()
            return True
        return False

    # -- grammar -----------------------------------------------------------

    def parse(self) -> ast.Node:
        node = self.expression(0)
        if self.cur.kind != EOF:
            raise FormulaError(f"Unexpected trailing input {self.cur.value!r}", pos=self.cur.pos)
        return node

    def expression(self, min_bp: int) -> ast.Node:
        left = self.prefix()
        while True:
            bp, node_builder = self._infix(left, min_bp)
            if node_builder is None:
                return left
            left = node_builder()

    def _infix(self, left: ast.Node, min_bp: int):
        tok = self.cur
        if tok.kind == OP and tok.value in ("+", "-"):
            if _PREC_ADD <= min_bp:
                return 0, None
            return _PREC_ADD, lambda: self._binary(left, tok.value, _PREC_ADD)
        if tok.kind == OP and tok.value in ("*", "/"):
            if _PREC_MUL <= min_bp:
                return 0, None
            return _PREC_MUL, lambda: self._binary(left, tok.value, _PREC_MUL)
        if tok.kind == OP and tok.value in _CMP_OPS:
            if _PREC_CMP <= min_bp:
                return 0, None
            op = _NORMALIZED_CMP.get(tok.value, tok.value)
            return _PREC_CMP, lambda: self._binary(left, op, _PREC_CMP)
        if tok.kind == OP and tok.value == "&&" or self._is_kw("and"):
            if _PREC_AND <= min_bp:
                return 0, None
            return _PREC_AND, lambda: self._binary(left, "AND", _PREC_AND)
        if tok.kind == OP and tok.value == "||" or self._is_kw("or"):
            if _PREC_OR <= min_bp:
                return 0, None
            return _PREC_OR, lambda: self._binary(left, "OR", _PREC_OR)
        if self._is_kw("in"):
            if _PREC_CMP <= min_bp:
                return 0, None
            return _PREC_CMP, lambda: self._in_list(left, negated=False)
        if self._is_kw("not"):
            # 'x NOT IN (...)'
            nxt = self.tokens[self.i + 1]
            if nxt.kind == IDENT and nxt.value.lower() == "in":
                if _PREC_CMP <= min_bp:
                    return 0, None
                return _PREC_CMP, lambda: self._in_list(left, negated=True, eat_not=True)
        return 0, None

    def _binary(self, left: ast.Node, op: str, bp: int) -> ast.Node:
        self.advance()
        right = self.expression(bp)
        return ast.Binary(op, left, right)

    def _in_list(self, left: ast.Node, negated: bool, eat_not: bool = False) -> ast.Node:
        if eat_not:
            self.advance()  # NOT
        self.advance()  # IN
        self.expect(LPAREN)
        items = [self.expression(0)]
        while self.cur.kind == COMMA:
            self.advance()
            items.append(self.expression(0))
        self.expect(RPAREN)
        return ast.InList(left, items, negated=negated)

    def prefix(self) -> ast.Node:
        tok = self.cur
        if tok.kind == NUMBER:
            self.advance()
            text = tok.value
            if "." in text or "e" in text.lower():
                return ast.Number(float(text))
            return ast.Number(int(text))
        if tok.kind == STRING:
            self.advance()
            return ast.String(tok.value)
        if tok.kind == FIELD:
            self.advance()
            return ast.Field(tok.value, tok.row_offset)
        if tok.kind == LPAREN:
            self.advance()
            node = self.expression(0)
            self.expect(RPAREN)
            return node
        if tok.kind == OP and tok.value == "-":
            self.advance()
            return ast.Unary("-", self.expression(_PREC_UNARY))
        if tok.kind == OP and tok.value == "+":
            self.advance()
            return self.expression(_PREC_UNARY)
        if tok.kind == OP and tok.value == "!":
            self.advance()
            return ast.Unary("NOT", self.expression(_PREC_AND + 1))
        if tok.kind == IDENT:
            word = tok.value.lower()
            if word == "not":
                self.advance()
                return ast.Unary("NOT", self.expression(_PREC_AND + 1))
            if word == "if":
                return self._if_expr()
            if word in ("true", "false"):
                self.advance()
                if self.cur.kind == LPAREN:  # allow True() / False()
                    self.advance()
                    self.expect(RPAREN)
                return ast.Boolean(word == "true")
            # Function call
            self.advance()
            if self.cur.kind != LPAREN:
                raise FormulaError(
                    f"Unknown identifier {tok.value!r} (expected a function call or keyword)",
                    pos=tok.pos,
                )
            self.advance()
            args: list[ast.Node] = []
            if self.cur.kind != RPAREN:
                args.append(self.expression(0))
                while self.cur.kind == COMMA:
                    self.advance()
                    args.append(self.expression(0))
            self.expect(RPAREN)
            return ast.Call(word, args)
        raise FormulaError(
            f"Unexpected token {tok.value or 'end of formula'!r}", pos=tok.pos
        )

    def _if_expr(self) -> ast.Node:
        self.expect(IDENT, "if")
        branches: list[tuple[ast.Node, ast.Node]] = []
        cond = self.expression(0)
        self.expect(IDENT, "then")
        branches.append((cond, self.expression(0)))
        while self._eat_kw("elseif"):
            cond = self.expression(0)
            self.expect(IDENT, "then")
            branches.append((cond, self.expression(0)))
        orelse = None
        if self._eat_kw("else"):
            orelse = self.expression(0)
        self.expect(IDENT, "endif")
        return ast.IfExpr(branches, orelse)


def parse(source: str) -> ast.Node:
    """Parse Alteryx formula source into an AST.

    Args:
        source: Formula text, e.g. ``IIF([Score] > 50, 'pass', 'fail')``.

    Returns:
        The root AST node.

    Raises:
        FormulaError: on any lexical or syntactic problem.
    """
    return _Parser(source).parse()
