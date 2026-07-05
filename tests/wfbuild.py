"""Tiny builder producing .yxmd XML strings for tests."""

from __future__ import annotations

from xml.sax.saxutils import escape

PLUGIN_PREFIX = "AlteryxBasePluginsGui"


def node(tool_id: int | str, tool: str, config: str = "", plugin: str | None = None) -> str:
    """Render one <Node>. ``tool`` is the short type (e.g. "Filter")."""
    plugin = plugin or f"{PLUGIN_PREFIX}.{tool}.{tool}"
    return (
        f'<Node ToolID="{tool_id}">'
        f'<GuiSettings Plugin="{plugin}" />'
        f"<Properties><Configuration>{config}</Configuration></Properties>"
        f"</Node>"
    )


def macro_node(tool_id: int | str, macro: str, config: str = "") -> str:
    """Render a macro <Node> (e.g. the Data Cleansing tool)."""
    return (
        f'<Node ToolID="{tool_id}">'
        f'<GuiSettings Plugin="AlteryxGuiToolkit.HtmlMacro.HtmlMacro" />'
        f"<Properties><Configuration>{config}</Configuration></Properties>"
        f'<EngineSettings Macro="{macro}" />'
        f"</Node>"
    )


def conn(src: int | str, dst: int | str,
         s_anchor: str = "Output", d_anchor: str = "Input") -> str:
    """Render one <Connection>."""
    return (
        f'<Connection><Origin ToolID="{src}" Connection="{s_anchor}" />'
        f'<Destination ToolID="{dst}" Connection="{d_anchor}" /></Connection>'
    )


def workflow(nodes: list[str], conns: list[str]) -> str:
    """Assemble a complete AlteryxDocument."""
    return (
        '<?xml version="1.0"?><AlteryxDocument yxmdVer="2021.4">'
        f"<Nodes>{''.join(nodes)}</Nodes>"
        f"<Connections>{''.join(conns)}</Connections>"
        "</AlteryxDocument>"
    )


def text_input(tool_id: int | str, columns: dict[str, list]) -> str:
    """A TextInput node from a {column: values} mapping."""
    fields = "".join(f'<Field name="{escape(str(c), {chr(34): "&quot;"})}" />'
                     for c in columns)
    n_rows = max((len(v) for v in columns.values()), default=0)
    rows = []
    for i in range(n_rows):
        cells = "".join(
            f"<c>{escape('' if columns[c][i] is None else str(columns[c][i]))}</c>"
            for c in columns
        )
        rows.append(f"<r>{cells}</r>")
    config = f"<Fields>{fields}</Fields><Data>{''.join(rows)}</Data>"
    return node(tool_id, "TextInput", config)
