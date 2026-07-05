"""Handlers for Join-category tools (Join, Union, Append Fields, Find Replace)."""

from __future__ import annotations

import re

from alteryx2py.codegen import GenContext
from alteryx2py.tools.base import (
    ToolHandler,
    bool_attr,
    pylist,
    register,
    text_of,
)
from alteryx2py.workflow import ToolNode


def _join_keys(node: ToolNode, connection: str) -> list[str]:
    keys = []
    for info in node.config.findall("JoinInfo"):
        if info.get("connection") == connection:
            keys = [f.get("field") for f in info.findall("Field") if f.get("field")]
    return keys


@register("Join")
class JoinHandler(ToolHandler):
    """Join: inner match to 'Join', unmatched rows to 'Left'/'Right'.

    Mirrors Alteryx semantics: NULL keys never match, and right-side columns
    clashing with left-side names are prefixed with ``Right_`` in the joined
    output.
    """

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Join")
        l_var = self.require_input(node, ctx, "Left")
        r_var = self.require_input(node, ctx, "Right")
        j_out = ctx.new_output(node, "Join")
        l_out = ctx.new_output(node, "Left")
        r_out = ctx.new_output(node, "Right")
        if l_var is None or r_var is None:
            for out in (j_out, l_out, r_out):
                ctx.emit(f"{out} = pd.DataFrame()")
            return
        lk = _join_keys(node, "Left")
        rk = _join_keys(node, "Right")
        if bool_attr(node.config, "JoinByRecordPos"):
            self._join_by_position(node, ctx, l_var, r_var, j_out, l_out, r_out)
            return
        if not lk or not rk or len(lk) != len(rk):
            self.fail(node, ctx, "Join tool has no (or mismatched) join fields configured")
            for out in (j_out, l_out, r_out):
                ctx.emit(f"{out} = pd.DataFrame()")
            return

        tid = node.tool_id
        ren = f"_ren_{tid}"
        r2 = f"_r_{tid}"
        rk2 = f"_rk_{tid}"
        ctx.emit(f"{ren} = {{c: 'Right_' + c for c in {r_var}.columns "
                 f"if c in set({l_var}.columns)}}")
        ctx.emit(f"{r2} = {r_var}.rename(columns={ren})")
        ctx.emit(f"{rk2} = [{ren}.get(c, c) for c in {pylist(rk)}]")
        # Inner join; drop NULL keys first (Alteryx never matches NULLs).
        ctx.emit(f"{j_out} = ({l_var}.dropna(subset={pylist(lk)})")
        ctx.emit(f"    .merge({r2}.dropna(subset={rk2}), left_on={pylist(lk)}, "
                 f"right_on={rk2}, how='inner'))")
        # Unmatched left rows: probe against distinct right keys.
        probe = f"_probe_{tid}"
        ctx.emit(f"{probe} = {l_var}.merge(")
        ctx.emit(f"    {r2}[{rk2}].dropna().drop_duplicates(),")
        ctx.emit(f"    left_on={pylist(lk)}, right_on={rk2}, how='left', indicator=True)")
        ctx.emit(f"{l_out} = {l_var}[({probe}['_merge'] == 'left_only').to_numpy()].copy()")
        # Unmatched right rows: probe the other way, back in original schema.
        probe_r = f"_prober_{tid}"
        ctx.emit(f"{probe_r} = {r2}.merge(")
        ctx.emit(f"    {l_var}[{pylist(lk)}].dropna().drop_duplicates(),")
        ctx.emit(f"    left_on={rk2}, right_on={pylist(lk)}, how='left', indicator=True)")
        ctx.emit(f"{r_out} = {r_var}[({probe_r}['_merge'] == 'left_only').to_numpy()].copy()")

    def _join_by_position(self, node: ToolNode, ctx: GenContext, l_var: str, r_var: str,
                          j_out: str, l_out: str, r_out: str) -> None:
        tid = node.tool_id
        n = f"_n_{tid}"
        ctx.emit(f"{n} = min(len({l_var}), len({r_var}))")
        ctx.emit(f"_rr_{tid} = {r_var}.rename(columns={{c: 'Right_' + c "
                 f"for c in {r_var}.columns if c in set({l_var}.columns)}})")
        ctx.emit(f"{j_out} = pd.concat([{l_var}.head({n}).reset_index(drop=True), "
                 f"_rr_{tid}.head({n}).reset_index(drop=True)], axis=1)")
        ctx.emit(f"{l_out} = {l_var}.iloc[{n}:].copy()")
        ctx.emit(f"{r_out} = {r_var}.iloc[{n}:].copy()")


@register("Union")
class UnionHandler(ToolHandler):
    """Union: stacks all inputs, aligning by column name or by position."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Union")
        conns = ctx.input_conns(node)

        def anchor_key(conn):
            m = re.fullmatch(r"#(\d+)", conn.dst_anchor)
            return (0, int(m.group(1))) if m else (1, conn.dst_anchor)

        in_vars = [ctx.var_of(c) for c in sorted(conns, key=anchor_key)]
        in_vars = [v for v in in_vars if v is not None]
        var = ctx.new_output(node)
        if not in_vars:
            self.fail(node, ctx, "Union has no connected inputs")
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        mode = (text_of(node.config, "Mode", "ByName") or "ByName").strip().lower()
        if mode.startswith("bypos"):
            first = in_vars[0]
            renamed = [first] + [
                f"{v}.rename(columns=dict(zip({v}.columns, {first}.columns)))"
                for v in in_vars[1:]
            ]
            ctx.emit(f"{var} = pd.concat([{', '.join(renamed)}], "
                     "ignore_index=True)")
        else:
            ctx.emit(f"{var} = pd.concat([{', '.join(in_vars)}], ignore_index=True)")


@register("AppendFields")
class AppendFieldsHandler(ToolHandler):
    """Append Fields: cartesian product of Targets x Sources."""

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Append Fields")
        t_var = self.require_input(node, ctx, "Targets") or ctx.input_var(node)
        s_var = self.require_input(node, ctx, "Sources")
        var = ctx.new_output(node)
        if t_var is None or s_var is None:
            ctx.emit(f"{var} = pd.DataFrame()")
            return
        tid = node.tool_id
        ctx.emit(f"_src_{tid} = {s_var}.rename(columns={{c: 'Right_' + c "
                 f"for c in {s_var}.columns if c in set({t_var}.columns)}})")
        ctx.emit(f"{var} = {t_var}.merge(_src_{tid}, how='cross')")


@register("JoinMultiple")
class JoinMultipleHandler(ToolHandler):
    """Join Multiple: full outer join of all inputs on their key fields.

    Key columns are coalesced into the first input's key names; clashing
    non-key columns get an ``Input_N_`` prefix.
    """

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Join Multiple")
        conns = ctx.input_conns(node)

        def anchor_key(conn):
            m = re.fullmatch(r"#(\d+)", conn.dst_anchor)
            return (0, int(m.group(1))) if m else (1, conn.dst_anchor)

        conns = sorted(conns, key=anchor_key)
        var = ctx.new_output(node)
        inputs: list[tuple[str, list[str]]] = []
        for conn in conns:
            v = ctx.var_of(conn)
            if v is None:
                continue
            keys = _join_keys(node, conn.dst_anchor)
            if not keys:
                self.fail(node, ctx,
                          f"no join fields configured for input {conn.dst_anchor!r}")
                ctx.emit(f"{var} = pd.DataFrame()")
                return
            inputs.append((v, keys))
        if len(inputs) < 2:
            self.fail(node, ctx, "Join Multiple needs at least two connected inputs")
            ctx.emit(f"{var} = pd.DataFrame()" if not inputs
                     else f"{var} = {inputs[0][0]}.copy()")
            return

        tid = node.tool_id
        base_var, base_keys = inputs[0]
        ctx.emit(f"{var} = {base_var}.copy()")
        for i, (v, keys) in enumerate(inputs[1:], start=2):
            nxt = f"_jm_{tid}_{i}"
            key_map = dict(zip(keys, base_keys, strict=False))
            ctx.emit(f"{nxt} = {v}.rename(columns={key_map!r})")
            ctx.emit(f"{nxt} = {nxt}.rename(columns={{c: 'Input{i}_' + c "
                     f"for c in {nxt}.columns "
                     f"if c in set({var}.columns) and c not in {pylist(base_keys)}}})")
            ctx.emit(f"{var} = {var}.merge({nxt}, on={pylist(base_keys)}, how='outer')")
        ctx.emit(f"{var} = {var}.sort_values(by={pylist(base_keys)})"
                 ".reset_index(drop=True)")


@register("FindReplace")
class FindReplaceHandler(ToolHandler):
    """Find Replace (whole-field mode): lookup-driven replace or append.

    Input anchors: the data stream ('F') and the lookup stream ('R').
    Supports whole-field matches; partial-text replacement is not converted.
    """

    def emit(self, node: ToolNode, ctx: GenContext) -> None:
        ctx.comment_header(node, "Find Replace")
        f_var = (ctx.input_var(node, "F") or ctx.input_var(node, "Targets")
                 or ctx.input_var(node))
        r_var = ctx.input_var(node, "R") or ctx.input_var(node, "Sources")
        if r_var is None:
            conns = ctx.input_conns(node)
            if len(conns) > 1:
                r_var = ctx.var_of(conns[1])
        var = ctx.new_output(node)
        if f_var is None or r_var is None:
            self.fail(node, ctx, "Find Replace needs both a data and a lookup input")
            ctx.emit(f"{var} = pd.DataFrame()" if f_var is None else f"{var} = {f_var}.copy()")
            return
        find_field = text_of(node.config, "FieldFind") or text_of(node.config, "FindField")
        lookup_field = (text_of(node.config, "FieldSearch")
                        or text_of(node.config, "LookupField"))
        replace_field = (text_of(node.config, "FieldReplace")
                         or text_of(node.config, "ReplaceField"))
        mode = (text_of(node.config, "Mode", "Replace") or "Replace").strip().lower()
        case_insensitive = bool_attr(node.config, "CaseInsensitive", default=False)
        if not find_field or not lookup_field:
            self.fail(node, ctx, "Find Replace is missing the find/lookup field names")
            ctx.emit(f"{var} = {f_var}.copy()")
            return

        tid = node.tool_id
        lookup = f"_lkp_{tid}"
        key = f"_key_{tid}"
        norm = ".astype('string').str.lower()" if case_insensitive else ".astype('string')"
        ctx.emit(f"{lookup} = {r_var}.drop_duplicates(subset=[{lookup_field!r}]).copy()")
        ctx.emit(f"{lookup}[{key!r}] = {lookup}[{lookup_field!r}]{norm}")
        ctx.emit(f"{var} = {f_var}.copy()")
        ctx.emit(f"{var}[{key!r}] = {var}[{find_field!r}]{norm}")
        if mode == "append":
            keep = f"_keep_{tid}"
            ctx.emit(f"{keep} = [{key!r}] + [c for c in {lookup}.columns "
                     f"if c not in ({key!r}, {lookup_field!r}) "
                     f"and c not in set({var}.columns)]")
            ctx.emit(f"{var} = {var}.merge({lookup}[{keep}], on={key!r}, how='left')")
        else:
            if not replace_field:
                self.fail(node, ctx, "Find Replace (replace mode) needs a replace field")
                ctx.emit(f"{var} = {var}.drop(columns=[{key!r}])")
                return
            mapping = f"_map_{tid}"
            ctx.emit(f"{mapping} = {lookup}.set_index({key!r})[{replace_field!r}]")
            ctx.emit(f"_hit_{tid} = {var}[{key!r}].isin({mapping}.index)")
            ctx.emit(f"{var}.loc[_hit_{tid}, {find_field!r}] = "
                     f"{var}.loc[_hit_{tid}, {key!r}].map({mapping})")
        ctx.emit(f"{var} = {var}.drop(columns=[{key!r}])")
