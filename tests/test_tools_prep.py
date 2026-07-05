"""Unit tests for Preparation-category tool handlers (via generated code)."""

from __future__ import annotations

import pandas as pd
import pytest
from tests.conftest import assert_frame, run_xml
from tests.wfbuild import conn, macro_node, node, text_input, workflow

from alteryx2py import convert_xml
from alteryx2py.errors import ConversionError


def wf1(tool: str, config: str, data: dict[str, list], extra_conns=(), **nodekw):
    """One TextInput feeding one tool under test."""
    return workflow(
        [text_input(1, data), node(2, tool, config, **nodekw)],
        [conn(1, 2), *extra_conns],
    )


DATA = {"Name": ["alice", "bob", "carol"], "Score": [72, 45, 91]}


class TestFilter:
    def test_custom_expression(self):
        out = run_xml(wf1("Filter", "<Expression>[Score] &gt; 50</Expression>"
                          "<Mode>Custom</Mode>", DATA))
        assert out["2:True"]["Name"].tolist() == ["alice", "carol"]
        assert out["2:False"]["Name"].tolist() == ["bob"]

    def test_null_goes_false_side(self):
        data = {"x": [1, None, 3]}
        out = run_xml(wf1("Filter", "<Expression>[x] &gt; 2</Expression>"
                          "<Mode>Custom</Mode>", data))
        assert out["2:True"]["x"].tolist() == [3]
        assert len(out["2:False"]) == 2

    def test_simple_mode_operators(self):
        cfg = ("<Mode>Simple</Mode><Simple><Operator>&gt;=</Operator>"
               "<Field>Score</Field><Operands><Operand>72</Operand></Operands></Simple>")
        out = run_xml(wf1("Filter", cfg, DATA))
        assert out["2:True"]["Name"].tolist() == ["alice", "carol"]

    def test_simple_mode_isnull(self):
        cfg = ("<Mode>Simple</Mode><Simple><Operator>IsNull</Operator>"
               "<Field>x</Field></Simple>")
        out = run_xml(wf1("Filter", cfg, {"x": [1, None]}))
        assert len(out["2:True"]) == 1 and len(out["2:False"]) == 1

    def test_simple_mode_contains(self):
        cfg = ("<Mode>Simple</Mode><Simple><Operator>Contains</Operator>"
               "<Field>Name</Field><Operands><Operand>AR</Operand></Operands></Simple>")
        out = run_xml(wf1("Filter", cfg, DATA))
        assert out["2:True"]["Name"].tolist() == ["carol"]

    def test_bad_formula_strict_raises(self):
        xml = wf1("Filter", "<Expression>[Score] &gt;&gt; 1</Expression>"
                  "<Mode>Custom</Mode>", DATA)
        with pytest.raises(ConversionError, match="Tool 2"):
            convert_xml(xml, strict=True)

    def test_bad_formula_nonstrict_passthrough(self):
        xml = wf1("Filter", "<Expression>Bogus0Fn([Score])</Expression>"
                  "<Mode>Custom</Mode>", DATA)
        res = convert_xml(xml)
        assert any("cannot convert formula" in w for w in res.warnings)
        out = run_xml(xml)
        assert len(out["2:True"]) == 3  # passthrough keeps all rows on True side


class TestFormula:
    def test_sequential_fields_can_chain(self):
        cfg = ('<FormulaFields>'
               '<FormulaField expression="[Score] * 2" field="Double" type="Double" />'
               '<FormulaField expression="[Double] + 1" field="Plus" />'
               "</FormulaFields>")
        out = run_xml(wf1("Formula", cfg, DATA), key="2")
        assert out["Plus"].tolist() == [145.0, 91.0, 183.0]

    def test_overwrite_existing_column(self):
        cfg = ('<FormulaFields>'
               '<FormulaField expression="Uppercase([Name])" field="Name" />'
               "</FormulaFields>")
        out = run_xml(wf1("Formula", cfg, DATA), key="2")
        assert out["Name"].tolist() == ["ALICE", "BOB", "CAROL"]

    def test_no_fields_warns(self):
        res = convert_xml(wf1("Formula", "", DATA))
        assert any("no formula fields" in w for w in res.warnings)


class TestMultiFieldFormula:
    def test_inplace(self):
        cfg = ("<Fields><Field name=\"a\" /><Field name=\"b\" /></Fields>"
               "<Expression>[_CurrentField_] * 10</Expression>"
               '<CopyOutput value="False" />')
        out = run_xml(wf1("MultiFieldFormula", cfg, {"a": [1], "b": [2], "c": [3]}),
                      key="2")
        assert_frame(out, {"a": [10], "b": [20], "c": [3]})

    def test_copy_with_suffix(self):
        cfg = ("<Fields><Field name=\"a\" /></Fields>"
               "<Expression>[_CurrentField_] + 1</Expression>"
               '<CopyOutput value="True" /><NewFieldAddOn>_new</NewFieldAddOn>')
        out = run_xml(wf1("MultiFieldFormula", cfg, {"a": [1]}), key="2")
        assert out["a"].tolist() == [1] and out["a_new"].tolist() == [2]


class TestMultiRowFormula:
    def test_cumulative_with_groups_and_zero_fill(self):
        cfg = ('<UpdateField value="False" />'
               "<CreateField_Name>Cum</CreateField_Name>"
               "<OtherRows>0</OtherRows>"
               "<Expression>[Row-1:Cum] + [v]</Expression>"
               '<GroupByFields><Field field="g" /></GroupByFields>')
        data = {"g": ["a", "a", "b", "b"], "v": [1, 2, 10, 20]}
        out = run_xml(wf1("MultiRowFormula", cfg, data), key="2")
        assert out["Cum"].tolist() == [1, 3, 10, 30]

    def test_null_for_missing_rows(self):
        cfg = ('<UpdateField value="False" />'
               "<CreateField_Name>Prev</CreateField_Name>"
               "<OtherRows>NULL</OtherRows>"
               "<Expression>[Row-1:v]</Expression>")
        out = run_xml(wf1("MultiRowFormula", cfg, {"v": [5, 6]}), key="2")
        assert pd.isna(out["Prev"].iloc[0]) and out["Prev"].iloc[1] == 5

    def test_update_existing_field(self):
        cfg = ('<UpdateField value="True" />'
               "<UpdateField_Name>v</UpdateField_Name>"
               "<OtherRows>0</OtherRows>"
               "<Expression>[Row-1:v] + [v]</Expression>")
        out = run_xml(wf1("MultiRowFormula", cfg, {"v": [1, 2, 3]}), key="2")
        assert out["v"].tolist() == [1, 3, 6]

    def test_null_safe_inside_loop(self):
        cfg = ('<UpdateField value="False" />'
               "<CreateField_Name>Out</CreateField_Name>"
               "<Expression>[v] + 1</Expression>")
        out = run_xml(wf1("MultiRowFormula", cfg, {"v": [1, None]}), key="2")
        assert out["Out"].iloc[0] == 2 and pd.isna(out["Out"].iloc[1])


class TestGenerateRows:
    def test_standalone(self):
        cfg = ('<UpdateField value="False" />'
               "<CreateField_Name>N</CreateField_Name>"
               "<Expression_Init>1</Expression_Init>"
               "<Expression_Condition>[N] &lt;= 4</Expression_Condition>"
               "<Expression_Loop>[N] + 1</Expression_Loop>")
        xml = workflow([node(1, "GenerateRows", cfg)], [])
        out = run_xml(xml, key="1")
        assert out["N"].tolist() == [1, 2, 3, 4]

    def test_per_input_row(self):
        cfg = ('<UpdateField value="False" />'
               "<CreateField_Name>Step</CreateField_Name>"
               "<Expression_Init>1</Expression_Init>"
               "<Expression_Condition>[Step] &lt;= [reps]</Expression_Condition>"
               "<Expression_Loop>[Step] + 1</Expression_Loop>")
        out = run_xml(wf1("GenerateRows", cfg, {"id": ["x", "y"], "reps": [2, 3]}),
                      key="2")
        assert len(out) == 5
        assert out[out["id"] == "y"]["Step"].tolist() == [1, 2, 3]

    def test_missing_config_strict(self):
        xml = wf1("GenerateRows", "<CreateField_Name>N</CreateField_Name>", DATA)
        with pytest.raises(ConversionError):
            convert_xml(xml, strict=True)


class TestSelect:
    DATA = {"a": [1], "b": [2], "c": [3]}

    def test_keep_rename_retype(self):
        cfg = ('<SelectFields>'
               '<SelectField field="b" selected="True" rename="bee" type="Double" />'
               '<SelectField field="a" selected="True" />'
               '<SelectField field="*Unknown" selected="False" />'
               "</SelectFields>")
        out = run_xml(wf1("AlteryxSelect", cfg, self.DATA), key="2")
        assert list(out.columns) == ["bee", "a"]
        assert str(out["bee"].dtype) == "float64"

    def test_unknown_passthrough_order(self):
        cfg = ('<SelectFields>'
               '<SelectField field="c" selected="True" />'
               '<SelectField field="a" selected="False" />'
               '<SelectField field="*Unknown" selected="True" />'
               "</SelectFields>")
        out = run_xml(wf1("AlteryxSelect", cfg, self.DATA), key="2")
        assert list(out.columns) == ["c", "b"]


class TestSortUniqueSample:
    def test_sort_multi_key(self):
        cfg = ('<SortInfo><Field field="g" order="Ascending" />'
               '<Field field="v" order="Descending" /></SortInfo>')
        data = {"g": ["b", "a", "a"], "v": [1, 2, 9]}
        out = run_xml(wf1("Sort", cfg, data), key="2")
        assert out["v"].tolist() == [9, 2, 1]

    def test_unique_split(self):
        cfg = '<UniqueFields><Field field="k" /></UniqueFields>'
        data = {"k": ["x", "x", "y"], "v": [1, 2, 3]}
        out = run_xml(wf1("Unique", cfg, data))
        assert out["2:Unique"]["v"].tolist() == [1, 3]
        assert out["2:Dupes"]["v"].tolist() == [2]

    @pytest.mark.parametrize("mode,expect", [
        ("First", [1, 2]), ("Last", [4, 5]), ("Skip", [3, 4, 5]), ("OneInN", [1, 3, 5]),
    ])
    def test_sample_modes(self, mode, expect):
        cfg = f'<Mode>{mode}</Mode><N value="2" />'
        out = run_xml(wf1("Sample", cfg, {"v": [1, 2, 3, 4, 5]}), key="2")
        assert out["v"].tolist() == expect

    def test_sample_grouped_first(self):
        cfg = ('<Mode>First</Mode><N value="1" />'
               '<GroupFields><Field field="g" /></GroupFields>')
        out = run_xml(wf1("Sample", cfg, {"g": ["a", "a", "b"], "v": [1, 2, 3]}),
                      key="2")
        assert out["v"].tolist() == [1, 3]

    def test_random_sample_seeded(self):
        cfg = '<NRecords value="2" /><Seed value="7" />'
        out = run_xml(wf1("RandomRecords", cfg, {"v": [1, 2, 3, 4, 5]}), key="2")
        assert len(out) == 2


class TestRecordIDSelectRecords:
    def test_record_id_front(self):
        cfg = ("<FieldName>RID</FieldName><StartValue>10</StartValue>"
               "<Position>0</Position>")
        out = run_xml(wf1("RecordID", cfg, {"v": ["a", "b"]}), key="2")
        assert list(out.columns) == ["RID", "v"]
        assert out["RID"].tolist() == [10, 11]

    def test_select_records_ranges(self):
        cfg = "<Ranges>1,3-4,6+</Ranges>"
        out = run_xml(wf1("SelectRecords", cfg, {"v": [1, 2, 3, 4, 5, 6, 7]}), key="2")
        assert out["v"].tolist() == [1, 3, 4, 6, 7]


class TestDataCleansing:
    def test_common_options(self):
        cfg = ('<Value name="List Box (11)">"s"</Value>'
               '<Value name="Check Box (84)">True</Value>'
               '<Value name="Check Box (117)">True</Value>'
               '<Value name="Check Box (122)">True</Value>'
               '<Value name="Drop Down (81)">upper</Value>')
        data = {"s": ["  a ", "b", None], "dead": [None, None, None]}
        xml = workflow(
            [text_input(1, data), macro_node(2, "Cleanse.yxmc", cfg)],
            [conn(1, 2)],
        )
        out = run_xml(xml, key="2")
        assert "dead" not in out.columns
        assert out["s"].tolist()[:2] == ["A", "B"]

    def test_unknown_option_warns(self):
        cfg = '<Value name="Check Box (999)">True</Value>'
        xml = workflow(
            [text_input(1, {"s": ["x"]}), macro_node(2, "Cleanse.yxmc", cfg)],
            [conn(1, 2)],
        )
        res = convert_xml(xml)
        assert any("not supported" in w for w in res.warnings)
