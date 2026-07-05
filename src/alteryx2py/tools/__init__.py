"""Tool handler registry.

Importing this package registers every built-in handler; use
:func:`get_handler` to look one up by tool type.
"""

from alteryx2py.tools import (  # noqa: F401  (imports populate the registry)
    io_tools,
    joins,
    parse_tools,
    preparation,
    transform,
)
from alteryx2py.tools.base import REGISTRY, ToolHandler, register


def get_handler(tool_type: str) -> ToolHandler | None:
    """Return the handler registered for ``tool_type``, or None."""
    return REGISTRY.get(tool_type)


def supported_tools() -> list[str]:
    """Sorted list of registered tool type names."""
    return sorted(REGISTRY)


__all__ = ["get_handler", "supported_tools", "register", "ToolHandler", "REGISTRY"]
