"""Programmatic API for converting workflows."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from alteryx2py.codegen import CodeGenerator
from alteryx2py.workflow import Workflow, parse_workflow_file, parse_workflow_xml


@dataclass
class ConversionResult:
    """The outcome of a workflow conversion.

    Attributes:
        code: Generated Python script text.
        warnings: Human-readable conversion warnings (unsupported tools,
            ignored options, ...). Empty when the conversion was exact.
        workflow: The parsed workflow, for inspection.
    """

    code: str
    warnings: list[str] = field(default_factory=list)
    workflow: Workflow | None = None

    def write(self, output_path: str | Path, runtime: bool = True) -> Path:
        """Write the script to disk, copying axruntime.py next to it.

        Args:
            output_path: Destination .py file.
            runtime: Also copy the standalone runtime module alongside.

        Returns:
            The output path.
        """
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.code, encoding="utf-8")
        if runtime:
            copy_runtime(out.parent)
        return out


def copy_runtime(directory: str | Path) -> Path:
    """Copy the standalone axruntime.py module into ``directory``."""
    target = Path(directory) / "axruntime.py"
    source = resources.files("alteryx2py.runtime") / "axruntime.py"
    with resources.as_file(source) as src_path:
        shutil.copyfile(src_path, target)
    return target


def convert_xml(xml_text: str, name: str = "workflow", strict: bool = False) -> ConversionResult:
    """Convert workflow XML text to a Python script.

    Args:
        xml_text: Contents of a .yxmd file.
        name: Workflow name used in the generated header.
        strict: Raise on unsupported tools instead of passing data through.

    Raises:
        WorkflowParseError: on malformed XML.
        UnsupportedToolError, ConversionError: in strict mode.
    """
    wf = parse_workflow_xml(xml_text, name=name)
    code, warnings = CodeGenerator(wf, strict=strict).generate()
    return ConversionResult(code=code, warnings=warnings, workflow=wf)


def convert_file(path: str | Path, strict: bool = False) -> ConversionResult:
    """Convert a .yxmd file to a Python script. See :func:`convert_xml`."""
    wf = parse_workflow_file(path)
    code, warnings = CodeGenerator(wf, strict=strict).generate()
    return ConversionResult(code=code, warnings=warnings, workflow=wf)
