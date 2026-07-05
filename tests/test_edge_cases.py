"""Edge cases: non-strict fallback paths, odd configs, runtime dispatch corners."""

from __future__ import annotations

import pandas as pd
import pytest
from tests.conftest import run_xml
from tests.wfbuild import conn, node, text_input, workflow

import alteryx2py.runtime.axruntime as ax
from alteryx2py import convert_xml
from alteryx2py.formula import parse

S = pd.Series
D1 = {"a": [1, 2]}


def warns_of(xml: str) -> list[str]:
    return convert_xml(xml).warnings


def wf1(tool, cfg="", data=D1):
    return workflow([text_input(1, data), node(2, tool, cfg)], [conn(1, 2)])


class TestNonStrictFallbacks:
    """Every handler must degrade with a warning, never crash, in non-strict mode."""

    @pytest.mark.parametrize("tool,cfg", [
        ("Filter", "<Mode>Simple</Mode>"),
        ("Filter", "<Mode>Simple</Mode><Simple><Operator>=</Operator></Simple>"),
        ("Filter", "<Mode>Simple</Mode><Simple><Operator>Between</Operator>"
                   "<Field>a</Field></Simple>"),
        ("Formula", ""),
        ("Formula", "<FormulaFields><FormulaField expression='1' /></FormulaFields>"),
        ("MultiFieldFormula", "<Expression>1</Expression>"),
        ("MultiRowFormula", "<Expression>1</Expression>"),
        ("GenerateRows", ""),
        ("Sort", ""),
        ("Sample", "<Mode>Bogus</Mode>"),
        ("SelectRecords", ""),
        ("Summarize", ""),
        ("CrossTab", ""),
        ("CrossTab", '<HeaderField field="a" /><DataField field="a" />'
                     '<Methods><Method method="Weird" /></Methods>'),
        ("RunningTotal", ""),
        ("TextToColumns", ""),
        ("RegEx", ""),
        ("DateTime", ""),
        ("TextInput", None),  # no fields defined
    ])
    def test_bad_config_warns_and_runs(self, tool, cfg):
        if tool == "TextInput":
            xml = workflow([node(1, "TextInput", "")], [])
        else:
            xml = wf1(tool, cfg)
        assert warns_of(xml)  # warning recorded
        run_xml(xml)  # generated script still executes

    @pytest.mark.parametrize("tool", [
        "Filter", "Formula", "Sort", "Unique", "Sample", "RecordID",
        "SelectRecords", "Summarize", "CrossTab", "Transpose", "RunningTotal",
        "CountRecords", "TextToColumns", "RegEx", "DateTime", "MultiRowFormula",
        "MultiFieldFormula", "AlteryxSelect", "RandomRecords", "AppendFields",
        "DbFileOutput",
    ])
    def test_unconnected_input_never_crashes(self, tool):
        xml = workflow([node(2, tool, "")], [])
        assert warns_of(xml)
        run_xml(xml)

    def test_union_unconnected(self):
        xml = workflow([node(2, "Union", "")], [])
        assert any("no connected inputs" in w for w in warns_of(xml))

    def test_join_multiple_zero_inputs(self):
        xml = workflow([node(2, "JoinMultiple", "")], [])
        assert warns_of(xml)
        run_xml(xml)

    def test_find_replace_positional_inputs(self):
        cfg = ("<FindField>a</FindField><LookupField>k</LookupField>"
               "<Mode>Replace</Mode><ReplaceField>r</ReplaceField>")
        xml = workflow(
            [text_input(1, {"a": ["x"]}), text_input(2, {"k": ["x"], "r": ["y"]}),
             node(3, "FindReplace", cfg)],
            [conn(1, 3, d_anchor="Input"), conn(2, 3, d_anchor="Input2")],
        )
        out = run_xml(xml, key="3")
        assert out["a"].tolist() == ["y"]

    def test_find_replace_replace_mode_without_field(self):
        cfg = "<FindField>a</FindField><LookupField>k</LookupField><Mode>Replace</Mode>"
        xml = workflow(
            [text_input(1, {"a": ["x"]}), text_input(2, {"k": ["x"]}),
             node(3, "FindReplace", cfg)],
            [conn(1, 3, d_anchor="F"), conn(2, 3, d_anchor="R")],
        )
        assert any("replace field" in w for w in warns_of(xml))
        run_xml(xml)

    def test_input_data_no_path(self):
        xml = workflow([node(1, "DbFileInput", "<File></File>")], [])
        assert any("no file path" in w for w in warns_of(xml))

    def test_input_csv_options(self):
        cfg = ('<File>d.csv</File><FormatSpecificOptions>'
               '<Delimeter value=";" /><FirstRowData>True</FirstRowData>'
               "</FormatSpecificOptions>")
        xml = workflow([node(1, "DbFileInput", cfg)], [])
        code = convert_xml(xml).code
        assert "sep=';'" in code and "header=None" in code

    def test_output_excel(self):
        xml = workflow(
            [text_input(1, D1), node(2, "DbFileOutput",
             "<File>o.xlsx|||Sheet1</File>")], [conn(1, 2)])
        assert "to_excel('o.xlsx'" in convert_xml(xml).code

    def test_output_unknown_format(self):
        xml = workflow(
            [text_input(1, D1), node(2, "DbFileOutput", "<File>o.yxdb</File>")],
            [conn(1, 2)])
        assert any("unsupported output" in w for w in warns_of(xml))


class TestMoreToolPaths:
    def test_multifield_prefix_copy(self):
        cfg = ("<Fields><Field name=\"a\" /></Fields>"
               "<Expression>[_CurrentField_] * 2</Expression>"
               '<CopyOutput value="True" /><NewFieldAddOn>new_</NewFieldAddOn>'
               "<NewFieldPosition>Prefix</NewFieldPosition>")
        out = run_xml(wf1("MultiFieldFormula", cfg), key="2")
        assert out["new_a"].tolist() == [2, 4]

    def test_multirow_num_rows_2(self):
        cfg = ('<UpdateField value="False" />'
               "<CreateField_Name>TwoBack</CreateField_Name>"
               "<Expression>[Row-2:a]</Expression>")
        out = run_xml(wf1("MultiRowFormula", cfg, {"a": [1, 2, 3]}), key="2")
        assert pd.isna(out["TwoBack"].iloc[1]) and out["TwoBack"].iloc[2] == 1

    def test_record_id_back_position(self):
        cfg = "<FieldName>ID</FieldName><StartValue>5</StartValue><Position>1</Position>"
        out = run_xml(wf1("RecordID", cfg), key="2")
        assert list(out.columns) == ["a", "ID"]

    def test_sample_grouped_last_and_skip(self):
        data = {"g": ["x", "x", "y"], "v": [1, 2, 3]}
        cfg = ('<Mode>Last</Mode><N value="1" />'
               '<GroupFields><Field field="g" /></GroupFields>')
        out = run_xml(wf1("Sample", cfg, data), key="2")
        assert out["v"].tolist() == [2, 3]
        cfg2 = ('<Mode>Skip</Mode><N value="1" />'
                '<GroupFields><Field field="g" /></GroupFields>')
        out2 = run_xml(wf1("Sample", cfg2, data), key="2")
        assert out2["v"].tolist() == [2]

    def test_random_percent(self):
        cfg = '<Percent value="100" /><Seed value="3" />'
        out = run_xml(wf1("RandomRecords", cfg, {"v": [1, 2, 3]}), key="2")
        assert out["v"].tolist() == [1, 2, 3]

    def test_unique_all_columns_when_no_fields(self):
        out = run_xml(wf1("Unique", "", {"v": [1, 1, 2]}))
        assert out["2:Unique"]["v"].tolist() == [1, 2]

    def test_running_total_ungrouped(self):
        cfg = '<RunningTotalFields><Field field="a" /></RunningTotalFields>'
        out = run_xml(wf1("RunningTotal", cfg), key="2")
        assert out["RunTot_a"].tolist() == [1, 3]

    def test_transpose_unknown_data_fields(self):
        cfg = ('<KeyFields><Field field="id" /></KeyFields>'
               '<DataFields><Field field="*Unknown" /></DataFields>')
        out = run_xml(wf1("Transpose", cfg, {"id": [1], "x": [9], "y": [8]}), key="2")
        assert sorted(out["Name"].tolist()) == ["x", "y"]

    def test_summarize_groupby_rename(self):
        cfg = ('<SummarizeFields>'
               '<SummarizeField field="g" action="GroupBy" rename="grp" />'
               '<SummarizeField field="v" action="Sum" />'
               "</SummarizeFields>")
        out = run_xml(wf1("Summarize", cfg, {"g": ["a"], "v": [1]}), key="2")
        assert list(out.columns) == ["grp", "Sum_v"]

    def test_summarize_stddev_var_median_countnull(self):
        cfg = ('<SummarizeFields>'
               '<SummarizeField field="g" action="GroupBy" />'
               '<SummarizeField field="v" action="StdDev" />'
               '<SummarizeField field="v" action="Var" />'
               '<SummarizeField field="v" action="Median" />'
               '<SummarizeField field="v" action="CountNull" />'
               '<SummarizeField field="v" action="CountNonNull" />'
               "</SummarizeFields>")
        data = {"g": ["a", "a", "a"], "v": [1.0, 3.0, None]}
        out = run_xml(wf1("Summarize", cfg, data), key="2")
        assert out["Median_v"].tolist() == [2.0]
        assert out["CountNull_v"].tolist() == [1]
        assert out["CountNonNull_v"].tolist() == [2]

    def test_crosstab_concat_method(self):
        cfg = ('<GroupFields><Field field="g" /></GroupFields>'
               '<HeaderField field="h" /><DataField field="v" />'
               "<Methods><Method method=\"Concat\" /></Methods>")
        data = {"g": ["a", "a"], "h": ["c1", "c1"], "v": ["x", "y"]}
        out = run_xml(wf1("CrossTab", cfg, data), key="2")
        assert out["c1"].tolist() == ["x,y"]

    def test_formula_scalar_literal_broadcast(self):
        cfg = ("<FormulaFields>"
               "<FormulaField expression=\"'flag'\" field=\"tag\" />"
               "</FormulaFields>")
        out = run_xml(wf1("Formula", cfg), key="2")
        assert out["tag"].tolist() == ["flag", "flag"]


class TestAstIntrospection:
    def test_fields_referenced_covers_all_nodes(self):
        tree = parse(
            "IF [a] IN (1, [b]) THEN -[c] ELSE Uppercase([d]) + [Row-1:e] ENDIF"
        )
        assert tree.fields_referenced() == {
            ("a", 0), ("b", 0), ("c", 0), ("d", 0), ("e", -1),
        }


class TestRuntimeDispatchCorners:
    def test_left_right_with_series_n(self):
        s = S(["abcd", "xy"])
        n = S([2, 1])
        assert ax.left(s, n).tolist() == ["ab", "x"]
        assert ax.right(s, n).tolist() == ["cd", "y"]

    def test_substring_series_args(self):
        s = S(["abcdef"])
        assert ax.substring(s, S([1]), S([2])).tolist() == ["bc"]

    def test_contains_series_target(self):
        assert ax.contains(S(["abc"]), S(["B"])).tolist() == [True]
        assert ax.findstring(S(["abc"]), S(["c"])).tolist() == [2]

    def test_startswith_endswith_series_target(self):
        assert ax.startswith(S(["abc"]), S(["AB"])).tolist() == [True]
        assert ax.endswith(S(["abc"]), S(["BC"])).tolist() == [True]

    def test_replace_series_args(self):
        assert ax.replace(S(["aa"]), S(["a"]), S(["b"])).tolist() == ["bb"]

    def test_charfromint_series(self):
        assert ax.charfromint(S([65, 66])).tolist() == ["A", "B"]
        assert ax.chartoint(S(["A"])).tolist() == [65]

    def test_getword_null(self):
        assert ax.getword(None, 0) is None
        assert ax.countwords(None) is None

    def test_scalar_nulls_string_family(self):
        for fn in (ax.trim, ax.trimleft, ax.trimright, ax.length,
                   ax.reversestring, ax.titlecase, ax.lowercase):
            assert fn(None) is None
        assert ax.left(None, 1) is None
        assert ax.right(None, 1) is None
        assert ax.substring(None, 0) is None
        assert ax.replace(None, "a", "b") is None
        assert ax.replacechar(None, "a", "b") is None
        assert ax.padleft(None, 2, "0") is None
        assert ax.padright(None, 2, "0") is None
        assert ax.regex_match(None, "a") is None
        assert ax.regex_replace(None, "a", "b") is None
        assert ax.regex_countmatches(None, "a") is None
        assert ax.charfromint(None) is None
        assert ax.chartoint(None) is None
        assert ax.contains(None, "a") is None
        assert ax.startswith(None, "a") is None
        assert ax.endswith(None, "a") is None
        assert ax.findstring(None, "a") is None

    def test_minmax_all_null(self):
        assert ax.minimum(None, None) is None
        assert ax.maximum(None) is None
        assert ax.average(None) is None
        assert ax.median(None) is None
        assert ax.median(1, 2) == 1.5

    def test_iif_with_series_branches_only(self):
        out = ax.iif(S([True, False]), S([1, 2]), S([9, 8]))
        assert out.tolist() == [1, 8]

    def test_eq_helper(self):
        assert ax.eq(None, 1) is None
        assert ax.eq(1, 1) is True
        assert ax.eq(S([1, 2]), 2).tolist() == [False, True]

    def test_tostring_datetime_and_int(self):
        assert ax.tostring(pd.Timestamp("2024-01-02 03:04:05")) == "2024-01-02 03:04:05"
        assert ax.tostring(7) == "7"

    def test_datetimediff_year_negative_edge(self):
        assert ax.datetimediff("2023-06-01", "2024-01-01", "years") == 0
        assert ax.datetimediff("2022-01-01", "2024-06-01", "years") == -2

    def test_datetimetrim_lastofmonth(self):
        out = ax.datetimetrim("2024-02-10", "lastofmonth")
        assert out == pd.Timestamp("2024-02-29 23:59:59")

    def test_datetime_parts_of_string_input(self):
        assert ax.datetimemonth("2024-07-09") == 7
        assert ax.datetimeday("2024-07-09") == 9
        assert ax.datetimehour("2024-07-09 13:00") == 13
        assert ax.datetimeseconds("2024-07-09 13:00:31") == 31

    def test_convert_type_bad_values_pass_through(self):
        s = S(["a", "b"])
        out = ax.convert_type(s, "Int32")  # not castable -> coerced to NaN
        assert pd.isna(out).all()

    def test_kb_object_series(self):
        out = ax.kb(S([1, 0, None]))
        assert out.tolist()[:2] == [True, False]
        assert pd.isna(out.iloc[2])
        assert ax.kb(True) is True and ax.kb(None) is None

    def test_v_cmp_scalar_paths(self):
        assert ax.v_eq(1, 1) is True
        assert ax.v_ne(None, 1) is None
        assert ax.v_lt(1, 2) is True
        assert ax.v_le(2, 2) is True
        assert ax.v_gt(1, 2) is False
        assert ax.v_ge(1, 2) is False
