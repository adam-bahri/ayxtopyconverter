"""Unit tests for Join-category tool handlers."""

from __future__ import annotations

import pandas as pd
import pytest
from tests.conftest import run_xml
from tests.wfbuild import conn, node, text_input, workflow

from alteryx2py import convert_xml
from alteryx2py.errors import ConversionError

ORDERS = {"oid": [1, 2, 3, 4], "cust": ["C1", "C2", "C1", "C3"],
          "amt": [10, 20, 30, 40]}
CUSTS = {"cust": ["C1", "C2", "C9"], "region": ["N", "S", "W"]}

JOIN_CFG = ('<JoinInfo connection="Left"><Field field="cust" /></JoinInfo>'
            '<JoinInfo connection="Right"><Field field="cust" /></JoinInfo>')


def join_wf(join_cfg=JOIN_CFG, left=ORDERS, right=CUSTS):
    return workflow(
        [text_input(1, left), text_input(2, right), node(3, "Join", join_cfg)],
        [conn(1, 3, d_anchor="Left"), conn(2, 3, d_anchor="Right")],
    )


class TestJoin:
    def test_three_anchors(self):
        out = run_xml(join_wf())
        j = out["3:Join"]
        assert sorted(j["oid"].tolist()) == [1, 2, 3]
        assert "region" in j.columns
        left = out["3:Left"]
        assert left["oid"].tolist() == [4]
        assert list(left.columns) == ["oid", "cust", "amt"]  # left schema only
        right = out["3:Right"]
        assert right["cust"].tolist() == ["C9"]
        assert list(right.columns) == ["cust", "region"]  # original right schema

    def test_clashing_right_column_prefixed(self):
        right = {"cust": ["C1"], "amt": [999]}
        out = run_xml(join_wf(right=right))
        j = out["3:Join"]
        assert "Right_amt" in j.columns and j["Right_amt"].tolist() == [999, 999]

    def test_null_keys_never_match(self):
        # Numeric keys: None survives as a real null (string "" would not).
        left = {"k": [7, None], "v": [1, 2]}
        right = {"k": [7, None], "w": [10, 20]}
        cfg = ('<JoinInfo connection="Left"><Field field="k" /></JoinInfo>'
               '<JoinInfo connection="Right"><Field field="k" /></JoinInfo>')
        out = run_xml(join_wf(cfg, left, right))
        assert len(out["3:Join"]) == 1  # only 'a' matches; NULLs fall out
        assert out["3:Left"]["v"].tolist() == [2]
        assert out["3:Right"]["w"].tolist() == [20]

    def test_different_key_names(self):
        left = {"lk": ["a", "b"], "v": [1, 2]}
        right = {"rk": ["b", "c"], "w": [10, 20]}
        cfg = ('<JoinInfo connection="Left"><Field field="lk" /></JoinInfo>'
               '<JoinInfo connection="Right"><Field field="rk" /></JoinInfo>')
        out = run_xml(join_wf(cfg, left, right))
        assert out["3:Join"]["v"].tolist() == [2]
        assert out["3:Left"]["v"].tolist() == [1]
        assert out["3:Right"]["w"].tolist() == [20]

    def test_join_by_record_position(self):
        cfg = '<JoinByRecordPos value="True" />'
        left = {"a": [1, 2, 3]}
        right = {"b": [10, 20]}
        out = run_xml(join_wf(cfg, left, right))
        assert out["3:Join"]["b"].tolist() == [10, 20]
        assert out["3:Left"]["a"].tolist() == [3]
        assert len(out["3:Right"]) == 0

    def test_missing_join_fields_strict(self):
        with pytest.raises(ConversionError, match="Tool 3"):
            convert_xml(join_wf(join_cfg=""), strict=True)

    def test_unconnected_right_strict(self):
        xml = workflow(
            [text_input(1, ORDERS), node(3, "Join", JOIN_CFG)],
            [conn(1, 3, d_anchor="Left")],
        )
        with pytest.raises(ConversionError, match="not connected"):
            convert_xml(xml, strict=True)


class TestUnion:
    def test_by_name_aligns_columns(self):
        a = {"x": [1], "y": ["a"]}
        b = {"y": ["b"], "x": [2], "z": [9]}
        xml = workflow(
            [text_input(1, a), text_input(2, b), node(3, "Union", "<Mode>ByName</Mode>")],
            [conn(1, 3, d_anchor="#1"), conn(2, 3, d_anchor="#2")],
        )
        out = run_xml(xml, key="3")
        assert out["x"].tolist() == [1, 2]
        assert pd.isna(out["z"].iloc[0]) and out["z"].iloc[1] == 9

    def test_by_position_renames(self):
        a = {"x": [1], "y": ["a"]}
        b = {"p": [2], "q": ["b"]}
        xml = workflow(
            [text_input(1, a), text_input(2, b),
             node(3, "Union", "<Mode>ByPos</Mode>")],
            [conn(1, 3, d_anchor="#1"), conn(2, 3, d_anchor="#2")],
        )
        out = run_xml(xml, key="3")
        assert list(out.columns) == ["x", "y"]
        assert out["x"].tolist() == [1, 2]

    def test_input_order_follows_anchor_numbers(self):
        a, b = {"v": [1]}, {"v": [2]}
        xml = workflow(
            [text_input(1, a), text_input(2, b), node(3, "Union", "")],
            [conn(2, 3, d_anchor="#2"), conn(1, 3, d_anchor="#1")],
        )
        out = run_xml(xml, key="3")
        assert out["v"].tolist() == [1, 2]

    def test_no_inputs_strict(self):
        xml = workflow([node(3, "Union", "")], [])
        with pytest.raises(ConversionError):
            convert_xml(xml, strict=True)


class TestAppendFields:
    def test_cartesian(self):
        t = {"a": [1, 2]}
        s = {"b": ["x", "y"]}
        xml = workflow(
            [text_input(1, t), text_input(2, s), node(3, "AppendFields", "")],
            [conn(1, 3, d_anchor="Targets"), conn(2, 3, d_anchor="Sources")],
        )
        out = run_xml(xml, key="3")
        assert len(out) == 4
        assert out["b"].tolist() == ["x", "y", "x", "y"]

    def test_clash_renamed(self):
        xml = workflow(
            [text_input(1, {"a": [1]}), text_input(2, {"a": [2]}),
             node(3, "AppendFields", "")],
            [conn(1, 3, d_anchor="Targets"), conn(2, 3, d_anchor="Sources")],
        )
        out = run_xml(xml, key="3")
        assert out["Right_a"].tolist() == [2]


class TestJoinMultiple:
    def test_three_way_outer(self):
        a = {"k": ["x", "y"], "va": [1, 2]}
        b = {"k": ["y", "z"], "vb": [3, 4]}
        c = {"k": ["x"], "vc": [5]}
        cfg = ('<JoinInfo connection="#1"><Field field="k" /></JoinInfo>'
               '<JoinInfo connection="#2"><Field field="k" /></JoinInfo>'
               '<JoinInfo connection="#3"><Field field="k" /></JoinInfo>')
        xml = workflow(
            [text_input(1, a), text_input(2, b), text_input(3, c),
             node(4, "JoinMultiple", cfg)],
            [conn(1, 4, d_anchor="#1"), conn(2, 4, d_anchor="#2"),
             conn(3, 4, d_anchor="#3")],
        )
        out = run_xml(xml, key="4")
        assert out["k"].tolist() == ["x", "y", "z"]
        assert out["vc"].tolist()[0] == 5

    def test_needs_two_inputs(self):
        cfg = '<JoinInfo connection="#1"><Field field="k" /></JoinInfo>'
        xml = workflow(
            [text_input(1, {"k": ["x"]}), node(4, "JoinMultiple", cfg)],
            [conn(1, 4, d_anchor="#1")],
        )
        with pytest.raises(ConversionError, match="at least two"):
            convert_xml(xml, strict=True)


class TestFindReplace:
    DATA = {"code": ["FR", "DE", "XX"], "v": [1, 2, 3]}
    LOOKUP = {"abbr": ["fr", "de"], "country": ["France", "Germany"]}

    def _wf(self, mode: str, extra: str = ""):
        cfg = (f"<FindField>code</FindField><LookupField>abbr</LookupField>"
               f"<Mode>{mode}</Mode>{extra}"
               '<CaseInsensitive value="True" />')
        return workflow(
            [text_input(1, self.DATA), text_input(2, self.LOOKUP),
             node(3, "FindReplace", cfg)],
            [conn(1, 3, d_anchor="F"), conn(2, 3, d_anchor="R")],
        )

    def test_replace_whole_field(self):
        out = run_xml(self._wf("Replace", "<ReplaceField>country</ReplaceField>"),
                      key="3")
        assert out["code"].tolist() == ["France", "Germany", "XX"]

    def test_append_fields(self):
        out = run_xml(self._wf("Append"), key="3")
        assert out["country"].tolist()[:2] == ["France", "Germany"]
        assert pd.isna(out["country"].iloc[2])

    def test_missing_fields_strict(self):
        xml = workflow(
            [text_input(1, self.DATA), text_input(2, self.LOOKUP),
             node(3, "FindReplace", "<Mode>Replace</Mode>")],
            [conn(1, 3, d_anchor="F"), conn(2, 3, d_anchor="R")],
        )
        with pytest.raises(ConversionError):
            convert_xml(xml, strict=True)
