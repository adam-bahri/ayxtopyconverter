"""Tokenizer for the Alteryx formula language."""

from __future__ import annotations

import re
from dataclasses import dataclass

from alteryx2py.errors import FormulaError

# Token kinds
NUMBER = "NUMBER"
STRING = "STRING"
FIELD = "FIELD"  # [Name] or [Row-1:Name]
IDENT = "IDENT"
OP = "OP"
LPAREN = "LPAREN"
RPAREN = "RPAREN"
COMMA = "COMMA"
EOF = "EOF"

KEYWORDS = {
    "if", "then", "elseif", "else", "endif",
    "and", "or", "not", "in", "true", "false",
}

_OPERATORS = ["<=", ">=", "!=", "<>", "==", "&&", "||", "=", "<", ">", "+", "-", "*", "/", "!"]

_FIELD_RE = re.compile(r"\[(?:(Row)\s*([+-])\s*(\d+)\s*:)?([^\]]+)\]", re.IGNORECASE)
_NUMBER_RE = re.compile(r"\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?")
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass
class Token:
    """A single lexical token with its source position."""

    kind: str
    value: str
    pos: int
    # For FIELD tokens: row offset ([Row-1:X] -> -1), 0 otherwise.
    row_offset: int = 0

    def __repr__(self) -> str:  # pragma: no cover
        return f"Token({self.kind}, {self.value!r})"


def tokenize(source: str) -> list[Token]:
    """Convert Alteryx formula source into a token list ending with EOF.

    Supports ``//`` line comments and ``/* */`` block comments, single- or
    double-quoted strings, ``[Field]`` and ``[Row-1:Field]`` references.

    Raises:
        FormulaError: on unterminated strings/comments or unexpected characters.
    """
    tokens: list[Token] = []
    i = 0
    n = len(source)
    while i < n:
        ch = source[i]
        if ch in " \t\r\n":
            i += 1
            continue
        if source.startswith("//", i):
            nl = source.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        if source.startswith("/*", i):
            end = source.find("*/", i + 2)
            if end == -1:
                raise FormulaError("Unterminated block comment", pos=i)
            i = end + 2
            continue
        if ch in "'\"":
            quote = ch
            j = i + 1
            buf = []
            while j < n:
                if source[j] == "\\" and j + 1 < n and source[j + 1] in (quote, "\\"):
                    buf.append(source[j + 1])
                    j += 2
                elif source[j] == quote:
                    if j + 1 < n and source[j + 1] == quote:  # doubled-quote escape
                        buf.append(quote)
                        j += 2
                    else:
                        break
                else:
                    buf.append(source[j])
                    j += 1
            else:
                raise FormulaError("Unterminated string literal", pos=i)
            if j >= n:
                raise FormulaError("Unterminated string literal", pos=i)
            tokens.append(Token(STRING, "".join(buf), i))
            i = j + 1
            continue
        if ch == "[":
            m = _FIELD_RE.match(source, i)
            if not m:
                raise FormulaError("Unterminated field reference '['", pos=i)
            offset = 0
            if m.group(1):  # Row-prefix
                offset = int(m.group(3))
                if m.group(2) == "-":
                    offset = -offset
            tokens.append(Token(FIELD, m.group(4).strip(), i, row_offset=offset))
            i = m.end()
            continue
        if ch.isdigit() or (ch == "." and i + 1 < n and source[i + 1].isdigit()):
            m = _NUMBER_RE.match(source, i)
            tokens.append(Token(NUMBER, m.group(0), i))
            i = m.end()
            continue
        m = _IDENT_RE.match(source, i)
        if m:
            word = m.group(0)
            tokens.append(Token(IDENT, word, i))
            i = m.end()
            continue
        if ch == "(":
            tokens.append(Token(LPAREN, ch, i))
            i += 1
            continue
        if ch == ")":
            tokens.append(Token(RPAREN, ch, i))
            i += 1
            continue
        if ch == ",":
            tokens.append(Token(COMMA, ch, i))
            i += 1
            continue
        for op in _OPERATORS:
            if source.startswith(op, i):
                tokens.append(Token(OP, op, i))
                i += len(op)
                break
        else:
            raise FormulaError(f"Unexpected character {ch!r}", pos=i)
    tokens.append(Token(EOF, "", n))
    return tokens
