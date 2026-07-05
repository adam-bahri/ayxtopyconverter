"""Shared fixtures: run generated code in-process against the packaged runtime."""

from __future__ import annotations

import sys

import pandas as pd
import pytest

import alteryx2py.runtime.axruntime as axruntime
from alteryx2py import convert_xml

# Generated scripts do `import axruntime as ax`; point that name at the
# packaged copy so tests don't need files on disk.
sys.modules.setdefault("axruntime", axruntime)


def run_xml(xml: str, strict: bool = False, key: str | None = None):
    """Convert workflow XML, exec the generated script, return its outputs.

    Args:
        xml: Workflow XML text.
        strict: Convert in strict mode.
        key: When given, return only ``outputs[key]``.

    Returns:
        The generated script's outputs dict (``{tool_id[:anchor]: DataFrame}``),
        or a single DataFrame when ``key`` is passed.
    """
    result = convert_xml(xml, strict=strict)
    ns: dict = {}
    exec(compile(result.code, "<generated>", "exec"), ns)
    outputs = ns["main"]()
    if key is not None:
        return outputs[key]
    return outputs


@pytest.fixture
def run_workflow():
    """Fixture exposing :func:`run_xml`."""
    return run_xml


@pytest.fixture
def ax():
    """The standalone runtime module."""
    return axruntime


def assert_frame(df: pd.DataFrame, expected: dict, ignore_dtype: bool = True) -> None:
    """Assert DataFrame content column-by-column against plain lists.

    NaN/None/NaT are all treated as null for comparison purposes.
    """
    assert list(df.columns) == list(expected.keys()), (
        f"columns {list(df.columns)} != {list(expected.keys())}"
    )
    for col, values in expected.items():
        got = [None if pd.isna(v) else v for v in df[col].tolist()]
        want = list(values)
        assert got == want, f"column {col!r}: {got} != {want}"
