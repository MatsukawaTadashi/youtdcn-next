from bisect import bisect_right
from collections import defaultdict

from pydantic import BaseModel, ConfigDict, Field
from tree_sitter import Node

from ..parse.jass import (JassFile, call_args, callee_of, param_names, strip_parens,
                          walk_preorder)

DISPLAY = {
    "DisplayTimedTextToPlayer": (4,),
    "DisplayTextToPlayer": (3,),
    "DisplayTimedTextToForce": (2,),
    "DisplayTextToForce": (1,),
    "SetTextTagText": (1,),
    "QuestSetDescription": (1,),
    "QuestSetTitle": (1,),
    "MultiboardSetItemValue": (1,),
    "MultiboardSetTitle": (1,),
    "MultiboardSetTitleText": (1,),
    "TimerDialogSetTitle": (1,),
    "DialogAddButton": (1,),
    "DialogSetMessage": (1,),
    "SetMapDescription": (0,),
    "SetPlayerName": (1,),
    "BJDebugMsg": (0,),
    "Preload": (0,),
}
SEMANTIC = {
    "ExecuteFunc": (0,),
    "StringHash": (0,),
    "InitGameCache": (0,),
    "TriggerRegisterPlayerChatEvent": (2,),
}



def dec(node):
    return node.text.decode("utf-8", "surrogateescape")


def direct_items(expr):
    out = []
    stack = [expr]
    while stack:
        n = stack.pop()
        if n is not expr and n.type == "function_call":
            continue
        kids = n.children
        for i, c in enumerate(kids):
            nxt = kids[i + 1].type if i + 1 < len(kids) else None
            t = c.type
            if t == "string":
                out.append(("string", c))
            elif t == "id":
                out.append(("arrayread" if nxt == "[" else "id", c))
            elif t == "expr" and nxt == "[":
                out.append(("arrayread", c))
            if c.child_count:
                stack.append(c)
    return out


def string_array_names(decl):
    t = decl.child_by_field_name("type")
    if t is None or dec(t) != "string":
        return []
    if not any(c.type == "array" for c in decl.children):
        return []
    if decl.type == "var_stmt":
        return [dec(vd.child_by_field_name("name"))
                for vd in decl.children if vd.type == "var_decl"]
    nm = decl.child_by_field_name("name")
    return [dec(nm)] if nm is not None else []


def flow_sources(expr, func, declared):
    for typ, c in direct_items(expr):
        if typ == "string":
            yield ("lit", c.start_byte)
        elif dec(c) in declared:
            yield ("array", dec(c))
        else:
            yield ("var", func, dec(c))


class Facts(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    cmp_bytes: set[int] = Field(default_factory=set)
    sets: list[tuple[str, str, bool, Node]] = Field(default_factory=list)
    rets: list[tuple[str, Node]] = Field(default_factory=list)


def collect(jf, declared):
    facts = Facts()
    strings_of, sets_of = {}, {}
    for func, node in jf.functions.items():
        strings, sets = [], []
        strings_of[func], sets_of[func] = strings, sets
        for n in walk_preorder(node):
            t = n.type
            if t == "string":
                strings.append(n)
            elif t == "==":
                for c in walk_preorder(n):
                    if c.type == "string":
                        facts.cmp_bytes.add(c.start_byte)
            elif t == "set_statement":
                sets.append(n)
                lhs = n.child_by_field_name("variable")
                if lhs is not None:
                    facts.sets.append((func, dec(lhs),
                                       n.child_by_field_name("index") is not None,
                                       n.child_by_field_name("value")))
            elif t == "local_statement":
                declared.update(string_array_names(n))
                name = n.child_by_field_name("name")
                value = n.child_by_field_name("value")
                if name is not None and value is not None:
                    facts.sets.append((func, dec(name), False, value))
            elif t == "return_statement":
                if len(n.children) >= 2:
                    facts.rets.append((func, n.children[-1]))
    return facts, strings_of, sets_of


def add_set_edges(facts, declared):
    edges = []
    for func, lhs, is_index, rhs in facts.sets:
        if is_index:
            if lhs in declared:
                for src in flow_sources(rhs, func, declared):
                    edges.append((src, ("array", lhs)))
        else:
            for src in flow_sources(rhs, func, declared):
                edges.append((src, ("var", func, lhs)))
        for c in walk_preorder(rhs):
            if c.type != "function_call" or callee_of(c) != "SubString":
                continue
            args = call_args(c)
            if not args:
                continue
            for typ, c2 in direct_items(args[0]):
                if typ == "string":
                    edges.append((("lit", c2.start_byte), ("var", func, lhs)))
                elif typ == "id":
                    edges.append((("var", func, dec(c2)), ("var", func, lhs)))
    return edges


def add_call_edges(jf, declared):
    edges = []
    for c in jf.calls:
        if c.enclosing == "<global>":
            continue
        for i, arg in enumerate(c.arg_nodes):
            for src in flow_sources(arg, c.enclosing, declared):
                edges.append((src, ("param", c.callee, i)))
    return edges


def arg_position(outer, inner):
    for i, arg in enumerate(call_args(outer)):
        stack = [arg]
        while stack:
            c = stack.pop()
            if c.start_byte == inner.start_byte and c.end_byte == inner.end_byte:
                return i
            if c.type == "function_call":
                continue
            stack.extend(c.children)
    return None


def add_return_edges(facts, declared, functions, jf):
    edges = []
    for func, ret_expr in facts.rets:
        for typ, c in direct_items(ret_expr):
            if typ == "string":
                edges.append((("lit", c.start_byte), ("ret", func)))
            elif typ == "arrayread":
                if dec(c) in declared:
                    edges.append((("array", dec(c)), ("ret", func)))
            else:
                edges.append((("var", func, dec(c)), ("ret", func)))
    for func, lhs, is_index, rhs in facts.sets:
        callees = {callee_of(c) for c in walk_preorder(rhs)
                   if c.type == "function_call" and callee_of(c) in functions}
        for callee in callees:
            dst = ("array", lhs) if is_index else ("var", func, lhs)
            edges.append((("ret", callee), dst))
    for c in jf.calls:
        if c.callee not in functions or c.enclosing == "<global>":
            continue
        outer = c.node.parent
        while outer is not None and outer.type != "function_call":
            outer = outer.parent
        if outer is None:
            continue
        pos = arg_position(outer, c.node)
        if pos is not None:
            edges.append((("ret", c.callee), ("param", callee_of(outer), pos)))
    return edges


def add_param_edges(jf):
    edges = []
    for func, node in jf.functions.items():
        for i, name in enumerate(param_names(node)):
            edges.append((("param", func, i), ("var", func, name)))
    return edges


def reachable(rev, seeds):
    seeds = list(seeds)
    seen = set(seeds)
    stack = list(seeds)
    while stack:
        for src in rev.get(stack.pop(), ()):
            if src not in seen:
                seen.add(src)
                stack.append(src)
    return seen


def sink_nodes(table):
    return (("param", name, i)
            for name, positions in table.items() for i in positions)


def line_starts(src: bytes):
    offs = [0]
    for line in src.splitlines(keepends=True):
        offs.append(offs[-1] + len(line))
    return offs


class Probe:
    def __init__(self, src):
        self.jf = src if isinstance(src, JassFile) else JassFile.parse(src)
        self.declared = set()
        for top in self.jf.tree.root_node.children:
            if top.type == "globals":
                for st in top.children:
                    if st.type == "var_stmt":
                        self.declared.update(string_array_names(st))
        self.facts, self.func_strings, self.func_sets = collect(self.jf, self.declared)
        rev = defaultdict(set)
        for s, d in (add_set_edges(self.facts, self.declared)
                     + add_call_edges(self.jf, self.declared)
                     + add_return_edges(self.facts, self.declared,
                                        self.jf.functions, self.jf)
                     + add_param_edges(self.jf)):
            rev[d].add(s)
        self.disp_reach = reachable(rev, sink_nodes(DISPLAY))
        self.sem_reach = reachable(rev, sink_nodes(SEMANTIC))
        self.LINE_STARTS = line_starts(self.jf.src)

    @property
    def cmp_bytes(self):
        return self.facts.cmp_bytes

    def line_of(self, node_or_byte):
        b = node_or_byte if isinstance(node_or_byte, int) \
            else node_or_byte.start_byte
        return bisect_right(self.LINE_STARTS, b)

    def verdict(self, b):
        if ("lit", b) in self.sem_reach or b in self.cmp_bytes:
            return "semantic"
        return "display" if ("lit", b) in self.disp_reach else "unknown"

    def col_of(self, node) -> int:
        line = self.line_of(node.start_byte)
        return len(self.jf.decode(self.jf.src[self.LINE_STARTS[line - 1]:node.start_byte])) + 1


def analyze(src):
    return Probe(src)


def plus_parts(value):
    v = strip_parens(value)
    if v is None or v.type != "expr" or len(v.children) != 3 \
            or v.children[1].type != "+":
        return None
    return strip_parens(v.children[0]), strip_parens(v.children[2])


def _adjacent(a, b):
    n = b.prev_sibling
    while n is not None and n.type == "comment":
        n = n.prev_sibling
    return n is not None and n.is_named and \
        (n.start_byte, n.end_byte, n.type) == (a.start_byte, a.end_byte, a.type)


def unwrap(jf, func, scanned=None):
    if scanned is None:
        strings, sets = [], []
        for n in walk_preorder(jf.functions[func]):
            t = n.type
            if t == "string":
                strings.append(n)
            elif t == "set_statement":
                sets.append(n)
    else:
        strings, sets = scanned[0].get(func, []), scanned[1].get(func, [])
    groups = [[n] for n in strings]
    owner = {n.start_byte: g for g in groups for n in g}
    prev = None
    for st in sets:
        var, value = st.child_by_field_name("variable"), st.child_by_field_name("value")
        if var is None or value is None:
            prev = None
            continue
        name = dec(var)
        parts = plus_parts(value)
        if prev and _adjacent(prev[0], st) and prev[2] is not None \
                and prev[1] == name and parts \
                and parts[0].type == "id" and dec(parts[0]) == name \
                and parts[1].type == "string":
            seg = parts[1]
            groups.remove(owner[seg.start_byte])
            prev[2].append(seg)
            owner[seg.start_byte] = prev[2]
            prev = (st, name, prev[2])
            continue
        strs = [n for n in walk_preorder(value) if n.type == "string"]
        prev = (st, name, owner[strs[-1].start_byte] if strs else None)
    return groups


def text_of(group):
    return "".join(dec(n)[1:-1] for n in group)


def jass_id(func: str, index: int) -> str:
    return f"jass/{func}/{index}"


def is_jass_id(eid: str) -> bool:
    parts = eid.split("/")
    return len(parts) >= 3 and parts[-3] == "jass"


def jass_extract(jf: JassFile) -> tuple:
    probe = analyze(jf)
    order = sorted(jf.functions, key=lambda f: jf.functions[f].start_byte)
    out, groups_of = [], {}
    scanned = (probe.func_strings, probe.func_sets)
    for func in order:
        groups = unwrap(jf, func, scanned)
        groups_of[func] = [text_of(g) for g in groups]
        for i, (g, raw) in enumerate(zip(groups, groups_of[func])):
            if probe.verdict(g[0].start_byte) != "display":
                continue
            out.append({"id": jass_id(func, i), "text": raw,
                        "loc": {"source": "jass", "func": func, "index": i,
                                "start": g[0].start_byte, "end": g[-1].end_byte,
                                "segments": len(g),
                                "ranges": [[n.start_byte, n.end_byte] for n in g]}})
    return out, groups_of
