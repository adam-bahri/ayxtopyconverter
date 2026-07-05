"""End-to-end tests: the bundled example workflows, asserted on output data."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from tests.conftest import run_xml

from alteryx2py import convert_file

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def run_example(name: str):
    return run_xml((EXAMPLES / name).read_text())


class TestSimpleFilterFormula:
    def test_pipeline(self):
        out = run_example("simple_filter_formula.yxmd")
        final = out["4"]
        assert final["Name"].tolist() == ["carol", "alice", "erin"]
        assert final["Grade"].tolist() == ["A", "B", "C"]
        assert final["NameUpper"].tolist() == ["CAROL", "ALICE", "ERIN"]
        assert out["2:False"]["Name"].tolist() == ["bob", "dan"]


class TestJoinSummarize:
    def test_join_anchors_and_rollup(self):
        out = run_example("join_summarize.yxmd")
        summary = out["4"].set_index("Region")
        assert summary.loc["North", "TotalAmount"] == 160.0
        assert summary.loc["North", "Orders"] == 2
        assert summary.loc["South", "TotalAmount"] == 40.0
        # Union of the two unmatched sides: C3 order + C9 customer.
        union = out["5"]
        assert len(union) == 2
        assert set(union.columns) >= {"OrderID", "CustomerID", "Amount", "Region"}


class TestMultirowGenerate:
    def test_cumsum_and_generated_rows(self):
        out = run_example("multirow_generate.yxmd")
        with_id = out["4"]
        assert with_id["CumSum"].tolist() == [10.0, 30.0, 60.0, 5.0, 12.0]
        assert with_id["RowID"].tolist() == [1, 2, 3, 4, 5]
        gen = out["3"]
        assert gen["N"].tolist() == [1, 2, 3]


class TestParseDates:
    def test_split_and_dates(self):
        out = run_example("parse_dates.yxmd")
        final = out["4"]
        assert final["Part1"].tolist() == ["a", "b", "c"]
        assert final["Part3"].tolist() == ["x", "y", "z"]
        assert final["WhenParsed"].iloc[0] == pd.Timestamp("2024-01-03")
        assert final["Year"].tolist() == [2024, 2024, 2025]
        assert final["YearMonth"].tolist() == ["2024-01", "2024-06", "2025-02"]


class TestCrosstabTranspose:
    def test_chain(self):
        out = run_example("crosstab_transpose.yxmd")
        ct = out["2"].set_index("Region")
        assert ct.loc["North", "Q1"] == 15.0
        assert ct.loc["South", "Q2"] == 12.0
        melted = out["3"]
        assert list(melted.columns) == ["Region", "Name", "Value"]
        rt = out["4"]
        north = rt[rt["Region"] == "North"]
        assert north["RunTot_Value"].tolist() == [15.0, 30.0]
        assert out["5:Unique"]["Region"].tolist() == ["North", "South"]
        assert len(out["5:Dupes"]) == 2


class TestExamplesConvertClean:
    """Every bundled example must convert without warnings in strict mode."""

    @pytest.mark.parametrize("name", [
        "simple_filter_formula.yxmd",
        "join_summarize.yxmd",
        "multirow_generate.yxmd",
        "parse_dates.yxmd",
        "crosstab_transpose.yxmd",
        "csv_roundtrip.yxmd",
    ])
    def test_strict_conversion(self, name):
        result = convert_file(EXAMPLES / name, strict=True)
        assert result.warnings == []
        assert "def main():" in result.code
