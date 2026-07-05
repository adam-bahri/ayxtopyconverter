"""Tests for the XML->DAG parser, codegen policies, IO tools and the CLI."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
from tests.conftest import run_xml
from tests.wfbuild import conn, node, text_input, workflow

from alteryx2py import convert_file, convert_xml
from alteryx2py.cli import main as cli_main
from alteryx2py.errors import UnsupportedToolError, WorkflowParseError
from alteryx2py.tools import supported_tools
from alteryx2py.workflow import parse_workflow_xml

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


class TestWorkflowParser:
    def test_parse_nodes_and_connections(self):
        xml = workflow(
            [text_input(1, {"a": [1]}), node(2, "Filter",
             "<Expression>[a] &gt; 0</Expression><Mode>Custom</Mode>")],
            [conn(1, 2)],
        )
        wf = parse_workflow_xml(xml)
        assert set(wf.nodes) == {"1", "2"}
        assert wf.nodes["2"].tool_type == "Filter"
        assert wf.connections[0].src_anchor == "Output"
        assert [n.tool_id for n in wf.execution_order()] == ["1", "2"]

    def test_container_children_are_found(self):
        inner = text_input(5, {"a": [1]})
        xml = ('<?xml version="1.0"?><AlteryxDocument yxmdVer="2021.4"><Nodes>'
               '<Node ToolID="9">'
               '<GuiSettings Plugin="AlteryxGuiToolkit.ToolContainer.ToolContainer" />'
               "<Properties><Configuration /></Properties>"
               f"<ChildNodes>{inner}</ChildNodes>"
               "</Node></Nodes><Connections /></AlteryxDocument>")
        wf = parse_workflow_xml(xml)
        assert "5" in wf.nodes and wf.nodes["5"].tool_type == "TextInput"

    def test_macro_tool_type_is_file_name(self):
        xml = ('<?xml version="1.0"?><AlteryxDocument yxmdVer="2021.4"><Nodes>'
               '<Node ToolID="1"><GuiSettings Plugin="X.HtmlMacro" />'
               "<Properties><Configuration /></Properties>"
               '<EngineSettings Macro="Some\\Dir\\Cleanse.yxmc" /></Node>'
               "</Nodes><Connections /></AlteryxDocument>")
        wf = parse_workflow_xml(xml)
        assert wf.nodes["1"].tool_type == "Cleanse.yxmc"

    @pytest.mark.parametrize("bad_xml,match", [
        ("<oops>", "Invalid XML"),
        ("<NotAlteryx />", "expected <AlteryxDocument>"),
        ('<AlteryxDocument><Nodes><Node /></Nodes></AlteryxDocument>',
         "without a ToolID"),
        ('<AlteryxDocument><Nodes /><Connections><Connection>'
         '<Origin ToolID="1" /></Connection></Connections></AlteryxDocument>',
         "missing Origin or Destination"),
        ('<AlteryxDocument><Nodes /><Connections><Connection>'
         '<Origin ToolID="1" Connection="Output" />'
         '<Destination ToolID="2" Connection="Input" />'
         "</Connection></Connections></AlteryxDocument>",
         "unknown tool id"),
    ])
    def test_parse_errors(self, bad_xml, match):
        with pytest.raises(WorkflowParseError, match=match):
            parse_workflow_xml(bad_xml)

    def test_cycle_detection(self):
        xml = workflow(
            [node(1, "Formula", ""), node(2, "Formula", "")],
            [conn(1, 2), conn(2, 1)],
        )
        wf = parse_workflow_xml(xml)
        with pytest.raises(WorkflowParseError, match="cycle"):
            wf.execution_order()

    def test_missing_file(self, tmp_path):
        with pytest.raises(WorkflowParseError, match="Cannot read"):
            convert_file(tmp_path / "nope.yxmd")


class TestCodegenPolicies:
    def test_unsupported_tool_strict_raises(self):
        xml = workflow([text_input(1, {"a": [1]}),
                        node(2, "SpatialMatch")], [conn(1, 2)])
        with pytest.raises(UnsupportedToolError, match="SpatialMatch"):
            convert_xml(xml, strict=True)

    def test_unsupported_tool_nonstrict_passthrough(self):
        xml = workflow(
            [text_input(1, {"a": [1]}), node(2, "SpatialMatch"),
             node(3, "CountRecords", "")],
            [conn(1, 2), conn(2, 3)],
        )
        res = convert_xml(xml)
        assert any("SpatialMatch" in w for w in res.warnings)
        assert "UNSUPPORTED" in res.code and "CONVERSION WARNINGS" in res.code
        out = run_xml(xml)
        assert out["3"]["Count"].tolist() == [1]  # data flowed through

    def test_result_keys_cover_anchors(self):
        xml = workflow(
            [text_input(1, {"a": [1, 2]}),
             node(2, "Filter", "<Expression>[a] &gt; 1</Expression><Mode>Custom</Mode>")],
            [conn(1, 2)],
        )
        out = run_xml(xml)
        assert set(out) == {"1", "2:True", "2:False"}

    def test_registry_has_30_plus_tools(self):
        assert len(supported_tools()) >= 30

    def test_browse_and_container_noops(self):
        xml = workflow(
            [text_input(1, {"a": [1]}), node(2, "BrowseV2"), node(3, "TextBox")],
            [conn(1, 2)],
        )
        out = run_xml(xml)
        assert out["2"]["a"].tolist() == [1]
        assert "3" not in out


class TestIOTools:
    def test_csv_roundtrip(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        pd.DataFrame({"id": [1, 2], "name": ["a", "b"], "secret": ["x", "y"],
                      "extra": [9, 8]}).to_csv("input_data.csv", index=False)
        xml = (EXAMPLES / "csv_roundtrip.yxmd").read_text()
        out = run_xml(xml)
        written = pd.read_csv("output_data.csv")
        assert list(written.columns) == ["id", "customer_name", "extra"]
        assert written["customer_name"].tolist() == ["a", "b"]
        assert out["1"]["id"].tolist() == [1, 2]

    def test_excel_input_emits_read_excel(self):
        cfg = '<File>book.xlsx|||`Sheet1$`</File>'
        xml = workflow([node(1, "DbFileInput", cfg)], [])
        res = convert_xml(xml)
        assert "pd.read_excel('book.xlsx', sheet_name='Sheet1')" in res.code

    def test_unknown_format_warns(self):
        xml = workflow([node(1, "DbFileInput", "<File>data.yxdb</File>")], [])
        res = convert_xml(xml)
        assert any("unsupported input file format" in w for w in res.warnings)

    def test_missing_output_path_strict(self):
        xml = workflow(
            [text_input(1, {"a": [1]}), node(2, "DbFileOutput", "<File></File>")],
            [conn(1, 2)],
        )
        from alteryx2py.errors import ConversionError
        with pytest.raises(ConversionError, match="no file path"):
            convert_xml(xml, strict=True)


class TestCLI:
    def _write_example(self, tmp_path) -> Path:
        src = EXAMPLES / "simple_filter_formula.yxmd"
        dst = tmp_path / "wf.yxmd"
        dst.write_text(src.read_text())
        return dst

    def test_cli_writes_script_and_runtime(self, tmp_path, capsys):
        wf = self._write_example(tmp_path)
        rc = cli_main([str(wf), "-o", str(tmp_path / "out.py")])
        assert rc == 0
        assert (tmp_path / "out.py").exists()
        assert (tmp_path / "axruntime.py").exists()
        assert "wrote" in capsys.readouterr().out

    def test_cli_run_executes(self, tmp_path):
        wf = self._write_example(tmp_path)
        rc = cli_main([str(wf), "-o", str(tmp_path / "out.py"), "--run", "-q"])
        assert rc == 0

    def test_cli_strict_failure_exit_code(self, tmp_path, capsys):
        bad = workflow([node(1, "SpatialMatch")], [])
        p = tmp_path / "bad.yxmd"
        p.write_text(bad)
        rc = cli_main([str(p), "--strict"])
        assert rc == 2
        assert "SpatialMatch" in capsys.readouterr().err

    def test_cli_default_output_and_warnings(self, tmp_path, capsys):
        xml = workflow([text_input(1, {"a": [1]}), node(2, "SpatialMatch")],
                       [conn(1, 2)])
        p = tmp_path / "warns.yxmd"
        p.write_text(xml)
        rc = cli_main([str(p)])
        assert rc == 0
        assert (tmp_path / "warns.py").exists()
        assert "warning:" in capsys.readouterr().err

    def test_generated_script_runs_standalone(self, tmp_path):
        """Full black-box check: fresh process, no alteryx2py import."""
        wf = self._write_example(tmp_path)
        rc = cli_main([str(wf), "-o", str(tmp_path / "out.py"), "-q"])
        assert rc == 0
        code = (tmp_path / "out.py").read_text()
        # The generated script must never import the alteryx2py package.
        assert "import alteryx2py" not in code
        assert "from alteryx2py" not in code
        proc = subprocess.run(
            [sys.executable, "out.py"], cwd=tmp_path,
            capture_output=True, text=True, timeout=120,
        )
        assert proc.returncode == 0, proc.stderr

    def test_module_entry_point(self, tmp_path):
        wf = self._write_example(tmp_path)
        proc = subprocess.run(
            [sys.executable, "-m", "alteryx2py", str(wf), "-o",
             str(tmp_path / "m.py")],
            capture_output=True, text=True, timeout=120,
        )
        assert proc.returncode == 0, proc.stderr
        assert (tmp_path / "m.py").exists()
