"""Direct tests of axruntime functions in vector and scalar dispatch."""

from __future__ import annotations

import math

import pandas as pd
import pytest

import alteryx2py.runtime.axruntime as ax

S = pd.Series


class TestStringFunctions:
    def test_case_functions(self):
        s = S(["hello World", None])
        assert ax.uppercase(s).tolist()[0] == "HELLO WORLD"
        assert ax.lowercase(s).tolist()[0] == "hello world"
        assert ax.titlecase(s).tolist()[0] == "Hello World"
        assert pd.isna(ax.uppercase(s).iloc[1])
        assert ax.titlecase("a b") == "A B"

    def test_trim_family(self):
        assert ax.trim("  x  ") == "x"
        assert ax.trimleft("  x  ") == "x  "
        assert ax.trimright("  x  ") == "  x"
        assert ax.trim("xxaxx", "x") == "a"
        assert ax.trim(S([" a "])).tolist() == ["a"]

    def test_substring_left_right(self):
        assert ax.substring("abcdef", 1, 3) == "bcd"
        assert ax.substring("abcdef", 2) == "cdef"
        assert ax.left("abc", 2) == "ab"
        assert ax.right("abc", 2) == "bc"
        assert ax.right("abc", 0) == ""
        assert ax.left(S(["abcd"]), 2).tolist() == ["ab"]
        assert ax.right(S(["abcd"]), 2).tolist() == ["cd"]

    def test_findstring_and_replace(self):
        assert ax.findstring("hello", "ll") == 2
        assert ax.findstring("hello", "zz") == -1
        assert ax.findstring(S(["hello"]), "ll").tolist() == [2]
        assert ax.replace("a-b-c", "-", "+") == "a+b+c"
        assert ax.replace(S(["a-b"]), "-", "+").tolist() == ["a+b"]
        assert ax.replacechar("a-b_c", "-_", ".") == "a.b.c"
        assert ax.replacechar(S(["a-b_c"]), "-_", ".").tolist() == ["a.b.c"]

    def test_pad_and_reverse(self):
        assert ax.padleft("7", 3, "0") == "007"
        assert ax.padright("7", 3, "0") == "700"
        assert ax.padleft(S(["7"]), 3, "0").tolist() == ["007"]
        assert ax.reversestring("abc") == "cba"
        assert ax.reversestring(S(["abc"])).tolist() == ["cba"]

    def test_words(self):
        assert ax.getword("alpha beta gamma", 1) == "beta"
        assert ax.getword("alpha", 5) == ""
        assert ax.countwords("a b  c") == 3
        assert ax.countwords(S(["a b"])).tolist() == [2]
        assert ax.getword(S(["x y"]), 0).tolist() == ["x"]

    def test_startswith_endswith(self):
        assert ax.startswith("Hello", "he") is True  # case-insensitive default
        assert ax.startswith("Hello", "he", 0) is False
        assert ax.endswith("Hello", "LO") is True
        assert ax.startswith(S(["Hello"]), "he").tolist() == [True]
        assert ax.endswith(S(["Hello"]), "lo", 0).tolist() == [True]

    def test_regex_functions(self):
        assert ax.regex_match("abc123", r"[a-z]+\d+") is True
        assert ax.regex_match("abc", r"\d+") is False
        assert ax.regex_replace("a1b2", r"\d", "#") == "a#b#"
        assert ax.regex_replace("john smith", r"(\w+) (\w+)", "$2 $1") == "smith john"
        assert ax.regex_countmatches("a1b22", r"\d") == 3
        s = S(["abc123", None])
        assert ax.regex_match(s, r"[a-z]+\d+").tolist()[0] is True
        assert ax.regex_countmatches(s, r"\d").tolist()[0] == 3

    def test_char_functions(self):
        assert ax.charfromint(65) == "A"
        assert ax.chartoint("A") == 65
        assert ax.chartoint("") is None
        assert len(ax.uuidcreate()) == 36


class TestMathFunctions:
    def test_rounding(self):
        assert ax.round_(7.3, 2) == 8
        assert ax.round_(122, 50) == 100
        assert ax.round_(1.25, 0.1) == 1.3
        assert ax.round_(5, 0) is None
        assert ax.round_(S([7.3]), 2).tolist() == [8.0]

    def test_mod_truncates_toward_zero(self):
        assert ax.mod(7, 3) == 1
        assert ax.mod(-7, 3) == -1  # C semantics, unlike Python -7 % 3 == 2
        assert ax.mod(7, 0) is None
        out = ax.mod(S([-7.0, 7.0]), 3)
        assert out.tolist() == [-1.0, 1.0]
        assert pd.isna(ax.mod(S([1.0]), 0).iloc[0])

    def test_min_max_avg_median(self):
        assert ax.minimum(3, 1, 2) == 1
        assert ax.maximum(3, None, 2) == 3
        assert ax.average(1, 2, 3) == 2
        assert ax.median(1, 2, 3, 4) == 2.5
        assert ax.minimum(S([1, 5]), 3).tolist() == [1, 3]
        assert ax.maximum(S([1, 5]), 3).tolist() == [3, 5]
        assert ax.average(S([1.0]), 3).tolist() == [2.0]
        assert ax.median(S([1.0]), 3, 5).tolist() == [3.0]

    def test_transcendental(self):
        assert math.isclose(ax.exp(0), 1)
        assert math.isclose(ax.log(math.e), 1)
        assert math.isclose(ax.log10(100), 2)
        assert math.isclose(ax.atan2(1, 1), math.pi / 4)
        assert math.isclose(ax.pi(), math.pi)
        assert ax.sqrt(None) is None
        for fn in (ax.sin, ax.cos, ax.tan, ax.asin, ax.acos, ax.atan):
            assert fn(None) is None
            assert isinstance(fn(S([0.5])), pd.Series)
        assert math.isclose(ax.atan2(S([1.0]), 1).iloc[0], math.pi / 4)

    def test_floor_ceil_abs(self):
        assert ax.floor(1.7) == 1.0
        assert ax.ceil(1.2) == 2.0
        assert ax.absolute(-3) == 3
        assert ax.absolute(S([-3])).tolist() == [3]
        assert ax.floor(None) is None and ax.ceil(None) is None

    def test_random(self):
        assert 0 <= ax.rand() < 1
        assert ax.randint(5) in range(6)

    def test_pow(self):
        assert ax.pow_(2, 10) == 1024
        assert ax.pow_(None, 2) is None
        assert ax.pow_(S([2.0]), 3).tolist() == [8.0]


class TestConversionAndNulls:
    def test_tonumber(self):
        assert ax.tonumber("3.5") == 3.5
        assert ax.tonumber("abc") == 0.0  # Alteryx warns & yields 0
        assert ax.tonumber(None) is None
        out = ax.tonumber(S(["1", "x"]))
        assert out.tolist()[0] == 1.0 and pd.isna(out.iloc[1])

    def test_tostring(self):
        assert ax.tostring(3.0) == "3"
        assert ax.tostring(3.14159, 2) == "3.14"
        assert ax.tostring(None) is None
        assert ax.tostring(S([1.5])).tolist() == ["1.5"]

    def test_todate_todatetime(self):
        assert ax.todate("2024-05-04 10:30:00") == pd.Timestamp("2024-05-04")
        assert ax.todatetime("2024-05-04 10:30:00").hour == 10
        assert ax.todate("nonsense") is None
        assert ax.todate(None) is None
        s = ax.todate(S(["2024-05-04 10:00:00"]))
        assert s.iloc[0] == pd.Timestamp("2024-05-04")

    def test_null_tests(self):
        assert ax.isnull(None) is True
        assert ax.isnull(float("nan")) is True
        assert ax.isnull(0) is False
        assert ax.isempty("") is True
        assert ax.isempty(None) is True
        assert ax.isempty("x") is False
        assert ax.isempty(S(["", "x", None])).tolist() == [True, False, True]
        assert ax.null() is None

    def test_type_probes(self):
        assert ax.isinteger("42") is True
        assert ax.isinteger("4.2") is False
        assert ax.isnumber("4.2") is True
        assert ax.isnumber("abc") is False
        assert ax.isstring("x") is True and ax.isstring(1) is False
        assert ax.isinteger(S(["1", "x"])).tolist() == [True, False]
        assert ax.isnumber(S(["1.5"])).tolist() == [True]
        assert ax.isstring(S(["a", 1])).tolist() == [True, False]

    def test_convert_type(self):
        assert str(ax.convert_type(S(["1", "2"]), "Int32").dtype) == "Int64"
        assert str(ax.convert_type(S([1.5]), "Double").dtype) == "float64"
        assert str(ax.convert_type(S(["2024-01-01"]), "Date").dtype).startswith("datetime")
        assert str(ax.convert_type(S([1.6]), "Int64").dtype) == "Int64"
        assert ax.convert_type(S([1.6]), "Int64").tolist() == [2]
        # Unknown types pass through untouched.
        assert ax.convert_type(S([1]), "Blob").tolist() == [1]


class TestConditionals:
    def test_iif_scalar_and_vector(self):
        assert ax.iif(True, 1, 2) == 1
        assert ax.iif(None, 1, 2) == 2
        cond = S([True, False, None])
        out = ax.iif(cond, "y", "n")
        assert out.tolist() == ["y", "n", "n"]

    def test_iif_broadcasts_scalar_condition(self):
        out = ax.iif(True, S([1, 2]), 0)
        assert out.tolist() == [1, 2]

    def test_select_chain(self):
        n = S([1.0, 5.0, 20.0])
        out = ax.select_chain([(n > 10, "big"), (n > 2, "mid")], "small")
        assert out.tolist() == ["small", "mid", "big"]

    def test_switch(self):
        s = S(["a", "b", "z"])
        out = ax.switch(s, "other", "a", 1, "b", 2)
        assert out.tolist() == [1, 2, "other"]
        assert ax.switch("b", 0, "a", 1, "b", 2) == 2

    def test_truthy_and_b(self):
        assert ax.truthy(None) is False
        assert ax.truthy(0) is False
        assert ax.truthy(2) is True
        assert ax.b(S([True, None])).tolist() == [True, False]
        assert ax.b(1) is True


class TestScalarOperators:
    def test_null_safety_matrix(self):
        assert ax.s_add(None, 1) is None
        assert ax.s_sub(1, None) is None
        assert ax.s_mul(None, None) is None
        assert ax.s_div(1, None) is None
        assert ax.s_div(1, 0) is None
        assert ax.s_neg(None) is None
        assert ax.s_neg(3) == -3
        assert ax.s_add(2, 3) == 5

    def test_comparison_ops(self):
        assert ax.s_eq(1, 1) is True
        assert ax.s_ne(1, 2) is True
        assert ax.s_lt(1, 2) is True
        assert ax.s_le(2, 2) is True
        assert ax.s_gt(3, 2) is True
        assert ax.s_ge(3, 3) is True
        for fn in (ax.s_eq, ax.s_ne, ax.s_lt, ax.s_le, ax.s_gt, ax.s_ge):
            assert fn(None, 1) is None

    def test_logic_ops(self):
        assert ax.s_and(True, True) is True
        assert ax.s_and(False, None) is False
        assert ax.s_and(None, True) is None
        assert ax.s_or(False, None) is None
        assert ax.s_or(None, True) is True
        assert ax.s_not(True) is False
        assert ax.s_not(None) is None
        assert ax.s_in("a", ("a", "b")) is True
        assert ax.s_in(None, ("a",)) is None
        assert ax.isin("a", ("a",)) is True


class TestDateTimeFunctions:
    TS = pd.Timestamp("2024-03-15 14:30:45")

    def test_parts(self):
        assert ax.datetimeyear(self.TS) == 2024
        assert ax.datetimemonth(self.TS) == 3
        assert ax.datetimeday(self.TS) == 15
        assert ax.datetimehour(self.TS) == 14
        assert ax.datetimeminutes(self.TS) == 30
        assert ax.datetimeseconds(self.TS) == 45
        s = S([self.TS])
        assert ax.datetimeyear(s).tolist() == [2024]
        assert ax.datetimeminutes(s).tolist() == [30]
        assert ax.datetimeyear(None) is None

    def test_format_tokens(self):
        assert ax.convert_date_format("dd/MM/yyyy") == "%d/%m/%Y"
        assert ax.convert_date_format("yyyy-MM-dd HH:mm:ss") == "%Y-%m-%d %H:%M:%S"
        assert ax.convert_date_format("Mon dd, yy") == "%b %d, %y"
        assert ax.convert_date_format("day") == "%A"
        assert ax.convert_date_format("hh:mm ampm") == "%I:%M %p"

    def test_parse_and_format(self):
        assert ax.datetimeparse("15/03/2024", "dd/MM/yyyy") == pd.Timestamp("2024-03-15")
        assert ax.datetimeparse("bad", "dd/MM/yyyy") is None
        assert ax.datetimeformat(self.TS, "yyyy-MM-dd") == "2024-03-15"
        s = ax.datetimeparse(S(["15/03/2024"]), "dd/MM/yyyy")
        assert s.iloc[0] == pd.Timestamp("2024-03-15")
        assert ax.datetimeformat(s, "MM").tolist() == ["03"]

    def test_add(self):
        assert ax.datetimeadd(self.TS, 3, "days") == self.TS + pd.Timedelta(days=3)
        assert ax.datetimeadd(self.TS, 1, "months").month == 4
        assert ax.datetimeadd(self.TS, -1, "years").year == 2023
        assert ax.datetimeadd(None, 1, "days") is None
        s = ax.datetimeadd(S([self.TS]), 2, "hours")
        assert s.iloc[0].hour == 16
        assert ax.datetimeadd(S([self.TS]), 1, "months").iloc[0].month == 4

    def test_diff(self):
        a, b = pd.Timestamp("2024-03-15"), pd.Timestamp("2024-01-15")
        assert ax.datetimediff(a, b, "months") == 2
        assert ax.datetimediff(a, b, "days") == 60
        assert ax.datetimediff(b, a, "months") == -2
        assert ax.datetimediff(pd.Timestamp("2024-03-14"), b, "months") == 1
        assert ax.datetimediff("2025-01-01", "2024-01-01", "years") == 1
        assert ax.datetimediff("2024-12-31", "2024-01-01", "years") == 0
        assert ax.datetimediff(None, b, "days") is None
        s = ax.datetimediff(S([a]), b, "days")
        assert s.tolist() == [60]

    def test_now_today(self):
        assert ax.datetimenow() <= pd.Timestamp.now()
        assert ax.datetimetoday().hour == 0

    def test_first_last_of_month(self):
        assert ax.datetimefirstofmonth(self.TS) == pd.Timestamp("2024-03-01")
        assert ax.datetimelastofmonth(self.TS) == pd.Timestamp("2024-03-31 23:59:59")
        s = S([self.TS])
        assert ax.datetimefirstofmonth(s).iloc[0] == pd.Timestamp("2024-03-01")
        assert ax.datetimelastofmonth(s).iloc[0] == pd.Timestamp("2024-03-31 23:59:59")
        assert ax.datetimefirstofmonth().day == 1

    def test_trim(self):
        assert ax.datetimetrim(self.TS, "year") == pd.Timestamp("2024-01-01")
        assert ax.datetimetrim(self.TS, "month") == pd.Timestamp("2024-03-01")
        assert ax.datetimetrim(self.TS, "day") == pd.Timestamp("2024-03-15")
        assert ax.datetimetrim(self.TS, "hour") == pd.Timestamp("2024-03-15 14:00")
        assert ax.datetimetrim(S([self.TS]), "month").iloc[0] == pd.Timestamp("2024-03-01")
        assert ax.datetimetrim(S([self.TS]), "year").iloc[0] == pd.Timestamp("2024-01-01")
        with pytest.raises(ValueError):
            ax.datetimetrim(self.TS, "century")


class TestReadCsv:
    def test_read_csv_prefers_pyarrow(self, tmp_path):
        p = tmp_path / "t.csv"
        p.write_text("a,b\n1,x\n2,y\n")
        df = ax.read_csv(str(p))
        assert df["a"].tolist() == [1, 2]

    def test_read_csv_falls_back(self, tmp_path):
        p = tmp_path / "t.csv"
        p.write_text("a;b\n1;x\n")
        # skipinitialspace is unsupported by the pyarrow engine -> fallback path
        df = ax.read_csv(str(p), sep=";", skipinitialspace=True)
        assert df["a"].tolist() == [1]
