"""Unit tests for Parse and Transform tool handlers."""

from __future__ import annotations

import pandas as pd
import pytest
from tests.conftest import run_xml
from tests.wfbuild import conn, node, text_input, workflow

from alteryx2py import convert_xml
from alteryx2py.errors import ConversionError


def wf1(tool: str, config: str, data: dict[str, list]):
    return workflow([text_input(1, data), node(2, tool, config)], [conn(1, 2)])


class TestTextToColumns:
    def test_split_to_columns(self):
        cfg = ('<Field>raw</Field><Delimeters value=";" />'
               "<NumFields value=\"3\" /><RootName>P</RootName>")
        out = run_xml(wf1("TextToColumns", cfg, {"raw": ["a;b;c", "x;y"]}), key="2")
        assert out["P1"].tolist() == ["a", "x"]
        assert out["P3"].tolist()[0] == "c"
        assert pd.isna(out["P3"].iloc[1])

    def test_extra_text_stays_in_last(self):
        cfg = ('<Field>raw</Field><Delimeters value="," />'
               "<NumFields value=\"2\" /><RootName>P</RootName>")
        out = run_xml(wf1("TextToColumns", cfg, {"raw": ["a,b,c,d"]}), key="2")
        assert out["P2"].tolist() == ["b,c,d"]

    def test_split_to_rows(self):
        cfg = ('<Field>raw</Field><Delimeters value="|" />'
               '<SplitToRows value="True" />')
        out = run_xml(wf1("TextToColumns", cfg, {"raw": ["a|b", "c"], "id": [1, 2]}),
                      key="2")
        assert out["raw"].tolist() == ["a", "b", "c"]
        assert out["id"].tolist() == [1, 1, 2]

    def test_multichar_delimiter_class(self):
        cfg = ('<Field>raw</Field><Delimeters value=",;" />'
               "<NumFields value=\"3\" /><RootName>P</RootName>")
        out = run_xml(wf1("TextToColumns", cfg, {"raw": ["a,b;c"]}), key="2")
        assert out[["P1", "P2", "P3"]].iloc[0].tolist() == ["a", "b", "c"]


class TestRegExTool:
    def test_match(self):
        cfg = ('<Field>s</Field><RegExExpression value="\\d+" />'
               "<Method>Match</Method><Match><Field>HasDigits</Field></Match>")
        out = run_xml(wf1("RegEx", cfg, {"s": ["123", "abc"]}), key="2")
        assert out["HasDigits"].tolist() == [True, False]

    def test_replace_with_dollar_groups(self):
        cfg = ('<Field>s</Field><RegExExpression value="(\\w+)@(\\w+)" />'
               '<Method>Replace</Method><Replace expression="$2.$1" />')
        out = run_xml(wf1("RegEx", cfg, {"s": ["bob@corp"]}), key="2")
        assert out["s"].tolist() == ["corp.bob"]

    def test_parse_simple(self):
        cfg = ('<Field>s</Field><RegExExpression value="(\\d+)-(\\d+)" />'
               "<Method>ParseSimple</Method>"
               "<ParseSimple><RootName>Num</RootName></ParseSimple>")
        out = run_xml(wf1("RegEx", cfg, {"s": ["12-34"]}), key="2")
        assert out["Num1"].tolist() == ["12"] and out["Num2"].tolist() == ["34"]

    def test_case_insensitive_flag(self):
        cfg = ('<Field>s</Field><RegExExpression value="abc" />'
               '<CaseInsensitve value="True" />'
               "<Method>Match</Method><Match><Field>M</Field></Match>")
        out = run_xml(wf1("RegEx", cfg, {"s": ["ABC"]}), key="2")
        assert out["M"].tolist() == [True]

    def test_invalid_regex_strict(self):
        cfg = ('<Field>s</Field><RegExExpression value="(" /><Method>Match</Method>')
        with pytest.raises(ConversionError, match="invalid regular expression"):
            convert_xml(wf1("RegEx", cfg, {"s": ["x"]}), strict=True)

    def test_parse_needs_groups(self):
        cfg = ('<Field>s</Field><RegExExpression value="\\d+" />'
               "<Method>ParseSimple</Method>")
        with pytest.raises(ConversionError, match="capture groups"):
            convert_xml(wf1("RegEx", cfg, {"s": ["1"]}), strict=True)


class TestDateTimeTool:
    def test_string_to_datetime(self):
        cfg = ('<IsFrom value="True" /><InputFieldName>d</InputFieldName>'
               "<OutputFieldName>parsed</OutputFieldName><Format>dd/MM/yyyy</Format>")
        out = run_xml(wf1("DateTime", cfg, {"d": ["25/12/2024"]}), key="2")
        assert out["parsed"].iloc[0] == pd.Timestamp("2024-12-25")

    def test_datetime_to_string(self):
        cfg = ('<IsFrom value="False" /><InputFieldName>d</InputFieldName>'
               "<OutputFieldName>s</OutputFieldName><Format>yyyy-MM</Format>")
        out = run_xml(wf1("DateTime", cfg, {"d": ["2024-12-25"]}), key="2")
        assert out["s"].tolist() == ["2024-12"]


SALES = {"region": ["N", "N", "S", "S", "N"],
         "q": ["Q1", "Q2", "Q1", "Q2", "Q1"],
         "amt": [10.0, 15.0, 8.0, 12.0, 5.0]}


class TestSummarize:
    def test_group_and_aggregate(self):
        cfg = ('<SummarizeFields>'
               '<SummarizeField field="region" action="GroupBy" rename="region" />'
               '<SummarizeField field="amt" action="Sum" rename="Total" />'
               '<SummarizeField field="amt" action="Count" rename="N" />'
               '<SummarizeField field="amt" action="Avg" rename="Mean" />'
               "</SummarizeFields>")
        out = run_xml(wf1("Summarize", cfg, SALES), key="2")
        assert out["region"].tolist() == ["N", "S"]
        assert out["Total"].tolist() == [30.0, 20.0]
        assert out["N"].tolist() == [3, 2]
        assert out["Mean"].tolist() == [10.0, 10.0]

    def test_no_groupby_single_row(self):
        cfg = ('<SummarizeFields>'
               '<SummarizeField field="amt" action="Sum" />'
               '<SummarizeField field="amt" action="Max" rename="Biggest" />'
               '<SummarizeField field="region" action="CountDistinct" />'
               "</SummarizeFields>")
        out = run_xml(wf1("Summarize", cfg, SALES), key="2")
        assert len(out) == 1
        assert out["Sum_amt"].tolist() == [50.0]
        assert out["Biggest"].tolist() == [15.0]
        assert out["CountDistinct_region"].tolist() == [2]

    def test_concat_action(self):
        cfg = ('<SummarizeFields>'
               '<SummarizeField field="region" action="GroupBy" />'
               '<SummarizeField field="q" action="Concat" separator="+" />'
               "</SummarizeFields>")
        out = run_xml(wf1("Summarize", cfg, SALES), key="2")
        assert out["Concat_q"].tolist() == ["Q1+Q2+Q1", "Q1+Q2"]

    def test_first_last_min_max(self):
        cfg = ('<SummarizeFields>'
               '<SummarizeField field="region" action="GroupBy" />'
               '<SummarizeField field="amt" action="First" />'
               '<SummarizeField field="amt" action="Last" />'
               '<SummarizeField field="amt" action="Min" />'
               "</SummarizeFields>")
        out = run_xml(wf1("Summarize", cfg, SALES), key="2")
        assert out["First_amt"].tolist() == [10.0, 8.0]
        assert out["Last_amt"].tolist() == [5.0, 12.0]
        assert out["Min_amt"].tolist() == [5.0, 8.0]

    def test_unsupported_action_strict(self):
        cfg = ('<SummarizeFields>'
               '<SummarizeField field="amt" action="Mode" /></SummarizeFields>')
        with pytest.raises(ConversionError, match="unsupported summarize action"):
            convert_xml(wf1("Summarize", cfg, SALES), strict=True)


class TestCrossTab:
    def test_pivot_sum(self):
        cfg = ('<GroupFields><Field field="region" /></GroupFields>'
               '<HeaderField field="q" /><DataField field="amt" />'
               "<Methods><Method method=\"Sum\" /></Methods>")
        out = run_xml(wf1("CrossTab", cfg, SALES), key="2")
        assert out["region"].tolist() == ["N", "S"]
        assert out["Q1"].tolist() == [15.0, 8.0]
        assert out["Q2"].tolist() == [15.0, 12.0]

    def test_header_values_sanitized(self):
        data = {"g": ["a", "a"], "h": ["x y", "z-1"], "v": [1, 2]}
        cfg = ('<GroupFields><Field field="g" /></GroupFields>'
               '<HeaderField field="h" /><DataField field="v" />'
               "<Methods><Method method=\"Sum\" /></Methods>")
        out = run_xml(wf1("CrossTab", cfg, data), key="2")
        assert set(out.columns) == {"g", "x_y", "z_1"}

    def test_no_group_fields(self):
        cfg = ('<HeaderField field="q" /><DataField field="amt" />'
               "<Methods><Method method=\"Sum\" /></Methods>")
        out = run_xml(wf1("CrossTab", cfg, SALES), key="2")
        assert len(out) == 1
        assert out["Q1"].tolist() == [23.0]


class TestTransposeRunningTotalCount:
    def test_transpose(self):
        data = {"id": [1, 2], "a": [10, 20], "b": [30, 40]}
        cfg = ('<KeyFields><Field field="id" /></KeyFields>'
               '<DataFields><Field field="a" /><Field field="b" /></DataFields>')
        out = run_xml(wf1("Transpose", cfg, data), key="2")
        assert list(out.columns) == ["id", "Name", "Value"]
        assert len(out) == 4
        assert out[out["Name"] == "b"]["Value"].tolist() == [30, 40]

    def test_running_total_grouped(self):
        data = {"g": ["a", "a", "b"], "v": [1, 2, 5]}
        cfg = ('<GroupByFields><Field field="g" /></GroupByFields>'
               '<RunningTotalFields><Field field="v" /></RunningTotalFields>')
        out = run_xml(wf1("RunningTotal", cfg, data), key="2")
        assert out["RunTot_v"].tolist() == [1, 3, 5]

    def test_count_records(self):
        out = run_xml(wf1("CountRecords", "", {"v": [1, 2, 3]}), key="2")
        assert out["Count"].tolist() == [3]
