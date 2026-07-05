"""Parse .yxmd workflow XML into a typed DAG of tool nodes."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import networkx as nx

from alteryx2py.errors import WorkflowParseError


@dataclass
class ToolNode:
    """One Alteryx tool instance in a workflow.

    Attributes:
        tool_id: The workflow-unique ToolID string.
        plugin: Full plugin path from GuiSettings (may be empty for macros).
        tool_type: Short type used to look up a handler — the last segment of
            the plugin path, or the macro file stem for macro nodes.
        config: The ``<Configuration>`` XML element (never None; empty element
            when the tool has no configuration).
        annotation: User annotation text, if any.
    """

    tool_id: str
    plugin: str
    tool_type: str
    config: ET.Element
    annotation: str = ""


@dataclass
class Connection:
    """A wire between two tool anchors."""

    src: str
    src_anchor: str
    dst: str
    dst_anchor: str


@dataclass
class Workflow:
    """A parsed workflow: nodes, connections and the derived execution order."""

    nodes: dict[str, ToolNode]
    connections: list[Connection]
    name: str = "workflow"
    graph: nx.MultiDiGraph = field(default_factory=nx.MultiDiGraph)

    def incoming(self, tool_id: str) -> list[Connection]:
        """Connections whose destination is ``tool_id``, in document order."""
        return [c for c in self.connections if c.dst == tool_id]

    def outgoing(self, tool_id: str) -> list[Connection]:
        """Connections whose origin is ``tool_id``, in document order."""
        return [c for c in self.connections if c.src == tool_id]

    def execution_order(self) -> list[ToolNode]:
        """Topologically sorted nodes; ties broken by numeric tool id."""
        def sort_key(tid: str):
            return (0, int(tid)) if tid.isdigit() else (1, tid)

        try:
            order = nx.lexicographical_topological_sort(self.graph, key=sort_key)
            return [self.nodes[tid] for tid in order]
        except nx.NetworkXUnfeasible as exc:
            raise WorkflowParseError("Workflow graph contains a cycle") from exc


_CONTAINER_TYPES = {"ToolContainer"}


def _iter_nodes(nodes_el: ET.Element):
    """Yield <Node> elements, descending into ToolContainer ChildNodes."""
    for node_el in nodes_el.findall("Node"):
        yield node_el
        child_nodes = node_el.find("ChildNodes")
        if child_nodes is not None:
            yield from _iter_nodes(child_nodes)


def _tool_type(node_el: ET.Element) -> tuple[str, str]:
    """Derive (plugin, tool_type) for a <Node>, handling macro nodes."""
    gui = node_el.find("GuiSettings")
    plugin = (gui.get("Plugin") or "") if gui is not None else ""
    engine = node_el.find("EngineSettings")
    macro = engine.get("Macro") if engine is not None else None
    if macro:
        # e.g. "Cleanse.yxmc" -> "Cleanse.yxmc" (keep extension: distinguishes macros)
        return plugin, Path(macro.replace("\\", "/")).name
    if plugin:
        return plugin, plugin.rsplit(".", 1)[-1]
    return plugin, "Unknown"


def parse_workflow_xml(xml_text: str, name: str = "workflow") -> Workflow:
    """Parse .yxmd XML text into a :class:`Workflow`.

    Args:
        xml_text: Full XML document text.
        name: Display name used in generated-code headers.

    Raises:
        WorkflowParseError: if the XML is malformed or missing required parts.
    """
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise WorkflowParseError(f"Invalid XML: {exc}") from exc

    if root.tag != "AlteryxDocument":
        raise WorkflowParseError(
            f"Root element is <{root.tag}>, expected <AlteryxDocument>"
        )

    nodes_el = root.find("Nodes")
    nodes: dict[str, ToolNode] = {}
    if nodes_el is not None:
        for node_el in _iter_nodes(nodes_el):
            tool_id = node_el.get("ToolID")
            if not tool_id:
                raise WorkflowParseError("Found a <Node> without a ToolID attribute")
            plugin, tool_type = _tool_type(node_el)
            props = node_el.find("Properties")
            config = props.find("Configuration") if props is not None else None
            if config is None:
                config = ET.Element("Configuration")
            annotation = ""
            if props is not None:
                ann = props.find("Annotation/AnnotationText")
                if ann is None:
                    ann = props.find("Annotation/DefaultAnnotationText")
                if ann is not None and ann.text:
                    annotation = ann.text.strip()
            nodes[tool_id] = ToolNode(tool_id, plugin, tool_type, config, annotation)

    connections: list[Connection] = []
    conns_el = root.find("Connections")
    if conns_el is not None:
        for conn_el in conns_el.findall("Connection"):
            origin = conn_el.find("Origin")
            dest = conn_el.find("Destination")
            if origin is None or dest is None:
                raise WorkflowParseError("<Connection> missing Origin or Destination")
            src, dst = origin.get("ToolID"), dest.get("ToolID")
            if src not in nodes or dst not in nodes:
                raise WorkflowParseError(
                    f"Connection references unknown tool id {src!r} or {dst!r}"
                )
            connections.append(
                Connection(
                    src=src,
                    src_anchor=origin.get("Connection") or "Output",
                    dst=dst,
                    dst_anchor=dest.get("Connection") or "Input",
                )
            )

    graph = nx.MultiDiGraph()
    for tid in nodes:
        graph.add_node(tid)
    for c in connections:
        graph.add_edge(c.src, c.dst, src_anchor=c.src_anchor, dst_anchor=c.dst_anchor)

    return Workflow(nodes=nodes, connections=connections, name=name, graph=graph)


def parse_workflow_file(path: str | Path) -> Workflow:
    """Read and parse a .yxmd (or workflow XML) file."""
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise WorkflowParseError(f"Cannot read {p}: {exc}") from exc
    return parse_workflow_xml(text, name=p.name)
