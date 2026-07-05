"""Formula lexer/parser/emitter tests, evaluated in both emission modes."""

from __future__ import annotations

import math

import pandas as pd
import pytest

import alteryx2py.runtime.axruntime as ax
from alteryx2py.errors import FormulaError
from alteryx2py.formula import EmitContext, parse, translate
from alteryx2py.formula import ast_nodes as A
from alteryx2py.formula.lexer import tokenize


def vec(expr: str, df: pd.DataFrame):
    """Evaluate a formula in vector mode against a DataFrame."""
    ctx = EmitContext(mode="vector",
                      field_ref=lambda n, off: f"df[{n!r}]" if off == 0
                      else f"df[{n!r}].shift({-off})")
    code = translate(expr, ctx)
    return eval(code, {"ax": ax, "df": df, "pd": pd})


def nulls(series: pd.Series) -> list:
    """Series -> list with any null flavor normalized to None."""
    return [None if pd.isna(v) else v for v in series.tolist()]


def sca(expr: str, row: dict):
    """Evaluate a formula in scalar mode against a plain dict row."""
    ctx = EmitContext(mode="scalar", field_ref=lambda n, off: f"row[{n!r}]")
    code = translate(expr, ctx)
    return eval(code, {"ax": ax, "row": row})


# ---------------------------------------------------------------------------
# Lexer
# ---------------------------------------------------------------------------

class TestLexer:
    def test_field_and_row_offset(self):
        toks = tokenize("[Sales] + [Row-1:Sales] + [Row+2:X]")
        fields = [(t.value, t.row_offset) for t in toks if t.kind == "FIELD"]
        assert fields == [("Sales", 0), ("Sales", -1), ("X", 2)]

    def test_string_escapes(self):
        toks = tokenize("'it''s' + \"a\\\"b\"")
        strings = [t.value for t in toks if t.kind == "STRING"]
        assert strings == ["it's", 'a"b']

    def test_comments_stripped(self):
        toks = tokenize("1 // line comment\n + /* block */ 2")
        assert [t.value for t in toks if t.kind == "NUMBER"] == ["1", "2"]

    def test_number_forms(self):
        toks = tokenize("1 2.5 .5 1e3 2.5E-2")
        assert [t.value for t in toks if t.kind == "NUMBER"] == \
            ["1", "2.5", ".5", "1e3", "2.5E-2"]

    @pytest.mark.parametrize("bad", ["'unterminated", "[unclosed", "/* nope", "@"])
    def test_lex_errors(self, bad):
        with pytest.raises(FormulaError):
            tokenize(bad)


# ---------------------------------------------------------------------------
# Parser structure
# ---------------------------------------------------------------------------

class TestParser:
    def test_precedence(self):
        tree = parse("1 + 2 * 3 = 7 AND NOT [x] OR [y]")
        assert isinstance(tree, A.Binary) and tree.op == "OR"
        assert isinstance(tree.left, A.Binary) and tree.left.op == "AND"

    def test_if_chain(self):
        tree = parse("IF [a] THEN 1 ELSEIF [b] THEN 2 ELSE 3 ENDIF")
        assert isinstance(tree, A.IfExpr)
        assert len(tree.branches) == 2
        assert isinstance(tree.orelse, A.Number)

    def test_if_without_else(self):
        tree = parse("IF [a] > 0 THEN 'x' ENDIF")
        assert isinstance(tree, A.IfExpr) and tree.orelse is None

    def test_in_and_not_in(self):
        tree = parse("[x] IN (1, 2, 3)")
        assert isinstance(tree, A.InList) and not tree.negated
        tree = parse("[x] NOT IN ('a', 'b')")
        assert isinstance(tree, A.InList) and tree.negated

    def test_case_insensitive_keywords(self):
        tree = parse("if [a] then 1 else 2 endif")
        assert isinstance(tree, A.IfExpr)

    def test_fields_referenced(self):
        tree = parse("IIF([a] > [Row-1:b], Uppercase([c]), [a])")
        assert tree.fields_referenced() == {("a", 0), ("b", -1), ("c", 0)}

    @pytest.mark.parametrize("bad", [
        "1 +", "IF [a] THEN 1", "foo", "Uppercase(", "[x] IN 1", "1 2",
        "IF [a] 1 ENDIF",
    ])
    def test_parse_errors(self, bad):
        with pytest.raises(FormulaError):
            parse(bad)

    def test_unsupported_function(self):
        with pytest.raises(FormulaError, match="Unsupported Alteryx function"):
            translate("SpatialObjArea([g])", EmitContext())


# ---------------------------------------------------------------------------
# Vector-mode evaluation
# ---------------------------------------------------------------------------

class TestVectorMode:
    @pytest.fixture
    def df(self):
        return pd.DataFrame({
            "n": [1.0, 2.0, None, 4.0],
            "s": ["Foo", "bar", None, "Baz qux"],
            "d": pd.to_datetime(["2024-03-01", "2024-06-15", None, "2025-02-28"]),
        })

    def test_arithmetic_null_propagation(self, df):
        out = vec("[n] * 2 + 1", df)
        assert out.tolist()[:2] == [3.0, 5.0]
        assert pd.isna(out.iloc[2])

    def test_iif_and_comparison(self, df):
        out = vec("IIF([n] >= 2, 'big', 'small')", df)
        # NULL comparison is falsy -> 'small' branch, matching Alteryx IIF.
        assert out.tolist() == ["small", "big", "small", "big"]

    def test_if_chain(self, df):
        out = vec("IF [n] > 3 THEN 'hi' ELSEIF [n] > 1 THEN 'mid' ELSE 'lo' ENDIF", df)
        assert out.tolist() == ["lo", "mid", "lo", "hi"]

    def test_string_functions(self, df):
        assert vec("Uppercase([s])", df).tolist()[:2] == ["FOO", "BAR"]
        assert vec("Length([s])", df).tolist()[0] == 3
        assert vec("Left([s], 2)", df).tolist()[:2] == ["Fo", "ba"]
        assert vec("Contains([s], 'FOO')", df).tolist()[0] is True  # case-insensitive
        assert vec("Contains([s], 'FOO', 0)", df).tolist()[0] is False

    def test_in_list(self, df):
        out = vec("[s] IN ('Foo', 'Baz qux')", df)
        # NULL IN (...) stays NULL, like Alteryx.
        assert nulls(out) == [True, False, None, True]

    def test_not_in(self, df):
        out = vec("[s] NOT IN ('Foo')", df)
        assert nulls(out) == [False, True, None, True]

    def test_and_or_not(self, df):
        out = vec("[n] > 1 AND [n] < 4 OR NOT [n] >= 1", df)
        # Kleene logic: the NULL row stays NULL (falsy once filtered).
        assert nulls(out) == [False, True, None, False]

    def test_not_of_null_comparison_stays_null(self, df):
        # Alteryx: NOT (NULL >= 1) is NULL, not True.
        out = vec("NOT [n] >= 1", df)
        assert nulls(out) == [False, False, None, False]

    def test_row_offset_shift(self, df):
        out = vec("[n] - [Row-1:n]", df)
        assert pd.isna(out.iloc[0])
        assert out.iloc[1] == 1.0

    def test_datetime_functions(self, df):
        assert vec("DateTimeYear([d])", df).tolist()[0] == 2024
        assert vec("DateTimeFormat([d], 'yyyy/MM')", df).tolist()[0] == "2024/03"
        diff = vec("DateTimeDiff([d], ToDate('2024-01-01'), 'days')", df)
        assert diff.tolist()[0] == 60

    def test_math_functions(self, df):
        assert vec("Pow([n], 2)", df).tolist()[:2] == [1.0, 4.0]
        assert vec("Ceil([n] / 2)", df).tolist()[1] == 1.0
        assert vec("Min([n], 1.5)", df).tolist()[:2] == [1.0, 1.5]

    def test_unary_minus_and_bang(self, df):
        assert vec("-[n]", df).tolist()[0] == -1.0
        assert vec("![n] > 2", df).tolist()[0] is True  # !( n>2 ) via NOT precedence

    def test_boolean_literals(self, df):
        out = vec("IIF(True, 1, 0)", df)
        assert out == 1


# ---------------------------------------------------------------------------
# Scalar-mode evaluation (null-safe operators)
# ---------------------------------------------------------------------------

class TestScalarMode:
    def test_null_plus_one_is_null(self):
        assert sca("[x] + 1", {"x": None}) is None

    def test_null_arith_all_ops(self):
        for op in "+-*/":
            assert sca(f"[x] {op} 2", {"x": None}) is None

    def test_division_by_zero_is_null(self):
        assert sca("[x] / 0", {"x": 4}) is None

    def test_normal_arithmetic(self):
        assert sca("([x] + 1) * 3", {"x": 2}) == 9

    def test_string_concat(self):
        assert sca("[a] + '-' + [b]", {"a": "x", "b": "y"}) == "x-y"
        assert sca("[a] + '-' + [b]", {"a": "x", "b": None}) is None

    def test_comparisons_null(self):
        assert sca("[x] > 1", {"x": None}) is None
        assert sca("[x] > 1", {"x": 5}) is True

    def test_three_valued_logic(self):
        assert sca("[x] > 1 AND [y] > 1", {"x": 0, "y": None}) is False
        assert sca("[x] > 1 AND [y] > 1", {"x": 5, "y": None}) is None
        assert sca("[x] > 1 OR [y] > 1", {"x": 5, "y": None}) is True
        assert sca("NOT [x]", {"x": None}) is None

    def test_if_chain_scalar(self):
        expr = "IF [x] > 10 THEN 'big' ELSEIF [x] > 5 THEN 'mid' ELSE 'small' ENDIF"
        assert sca(expr, {"x": 20}) == "big"
        assert sca(expr, {"x": 7}) == "mid"
        assert sca(expr, {"x": None}) == "small"  # null condition falls through

    def test_in_scalar(self):
        assert sca("[x] IN (1, 2)", {"x": 2}) is True
        assert sca("[x] NOT IN (1, 2)", {"x": 3}) is True
        assert sca("[x] IN (1, 2)", {"x": None}) is None

    def test_functions_dispatch_scalar(self):
        assert sca("Uppercase([s])", {"s": "ab"}) == "AB"
        assert sca("Uppercase([s])", {"s": None}) is None
        assert sca("Round([x], 0.5)", {"x": 1.3}) == 1.5
        assert math.isclose(sca("Sqrt([x])", {"x": 9}), 3.0)

    def test_iif_scalar(self):
        assert sca("IIF(IsNull([x]), 'none', 'some')", {"x": None}) == "none"
