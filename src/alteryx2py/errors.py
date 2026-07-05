"""Exception types for alteryx2py."""

from __future__ import annotations


class Alteryx2PyError(Exception):
    """Base class for all alteryx2py errors."""


class WorkflowParseError(Alteryx2PyError):
    """The .yxmd file could not be parsed into a workflow graph."""


class FormulaError(Alteryx2PyError):
    """An Alteryx formula could not be tokenized or parsed.

    Attributes:
        pos: 0-based character offset in the formula source, when known.
    """

    def __init__(self, message: str, pos: int | None = None):
        self.pos = pos
        if pos is not None:
            message = f"{message} (at position {pos})"
        super().__init__(message)


class UnsupportedToolError(Alteryx2PyError):
    """Raised in --strict mode when a workflow uses an unsupported tool."""

    def __init__(self, tool_id: str, tool_type: str, detail: str = ""):
        self.tool_id = tool_id
        self.tool_type = tool_type
        msg = f"Tool {tool_id} ({tool_type}) is not supported"
        if detail:
            msg += f": {detail}"
        super().__init__(msg)


class ConversionError(Alteryx2PyError):
    """A supported tool has a configuration alteryx2py cannot convert.

    Always carries the offending tool id/type so --strict failures point at
    the exact node in the workflow.
    """

    def __init__(self, tool_id: str, tool_type: str, detail: str):
        self.tool_id = tool_id
        self.tool_type = tool_type
        super().__init__(f"Tool {tool_id} ({tool_type}): {detail}")
