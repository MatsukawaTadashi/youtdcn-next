from bisect import bisect_left
from collections import defaultdict
from functools import cached_property

from pydantic import BaseModel, ConfigDict, Field
from tree_sitter import Node

from ..parse.jass import (CallSite, JassFile, callee_of, param_names, rawcode_of,
                          strip_parens, walk_preorder)
from .jass import jass_id
from .unit.objects import ITEM_REGISTRAR_PARAMS, TOWER_REGISTRAR_PARAMS

STMT_TYPES = {"set_statement", "call_statement", "local_statement", "if_statement", "loop_statement",
              "return_statement", "exitwhen_statement", "debug_statement"}
PRE = "pre"
TABLE_CALLS = ("TriggerAddAction", "TriggerAddCondition")
DISPATCH_CALLS = ("TriggerExecute", "TriggerEvaluate")
ITEM_REGISTRARS = (("equipment_registrar", "equipment"), ("oil_registrar", "oil"),
                   ("consumable_registrar", "consumable"), ("rune_registrar", "runes"))


def _set_parts(n: Node) -> tuple:
    return (n.child_by_field_name("variable"), n.child_by_field_name("index"),
            strip_parens(n.child_by_field_name("value")))


class Scan(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    params: list[str]
    calls: list[CallSite] = Field(default_factory=list)
    sets: list[Node] = Field(default_factory=list)
    refs: list[tuple[int, str]] = Field(default_factory=list)
    rets: list[Node] = Field(default_factory=list)

    @cached_property
    def call_pos(self) -> list[int]:
        return [c.node.start_byte for c in self.calls]

    @cached_property
    def set_pos(self) -> list[int]:
        return [n.start_byte for n in self.sets]

    @cached_property
    def ref_pos(self) -> list[int]:
        return [start for start, _ in self.refs]

    def calls_in(self, lo: int, hi: int) -> list[CallSite]:
        return self.calls[bisect_left(self.call_pos, lo):bisect_left(self.call_pos, hi)]

    def sets_in(self, lo: int, hi: int) -> list[Node]:
        return self.sets[bisect_left(self.set_pos, lo):bisect_left(self.set_pos, hi)]

    def refs_in(self, lo: int, hi: int) -> list[tuple[int, str]]:
        return self.refs[bisect_left(self.ref_pos, lo):bisect_left(self.ref_pos, hi)]


class Block(BaseModel):
    func: str
    holder: str
    regs: list[tuple[str, str | None, str | None]] = Field(default_factory=list)
    start: int
    end: int
    owners: list[tuple[str, str]] = Field(default_factory=list)


class TowerBinding:
    def __init__(self, jf: JassFile, roles: dict):
        self.jf = jf
        self.funcs = jf.functions
        self.creators = {roles["holder_creator"], roles["item_holder_creator"]}
        self.registrars = {"tower": (roles["tower_registrar"], TOWER_REGISTRAR_PARAMS["tower"],
                                     TOWER_REGISTRAR_PARAMS["holder"])}
        for role, tname in ITEM_REGISTRARS:
            if role in roles:
                self.registrars[tname] = (roles[role], ITEM_REGISTRAR_PARAMS[tname]["item"],
                                          ITEM_REGISTRAR_PARAMS[tname]["holder"])
        self.type_problems = []
        self._globals_types()
        self._scan()
        self._handlers()
        self._dispatchers()
        self._setters()
        self._blocks()
        self._edges()
        self._reach()
        problems = self.type_problems + self.unresolved + self.anomalies
        if problems:
            raise ValueError(f"{jf.path}: jass 字符串挂塔校验失败: " + "; ".join(problems))

    def _txt(self, n: Node) -> str:
        return self.jf.decode(n.text)

    def _ident(self, n) -> str | None:
        n = strip_parens(n)
        return self._txt(n) if n is not None and n.type == "id" else None

    def _const_int(self, n) -> int | None:
        n = strip_parens(n)
        if n is None:
            return None
        t = self._txt(n)
        if n.type == "rawcode" and len(t) >= 3 and t[0] == "'" and t[-1] == "'":
            v = 0
            for ch in t[1:-1].encode("latin-1", "replace"):
                v = v * 256 + ch
            return v
        if n.type in ("number", "float"):
            try:
                return int(t[1:], 16) if t.startswith("$") else int(t, 0)
            except ValueError:
                return None
        if n.type == "expr":
            kids = [c for c in n.children if c.is_named]
            if len(kids) == 2 and kids[0].type == "-":
                v = self._const_int(kids[1])
                return -v if v is not None else None
            if len(kids) == 1:
                return self._const_int(kids[0])
        return None

    def _array_parts(self, n) -> tuple | None:
        n = strip_parens(n)
        if n is None:
            return None
        kids = [c for c in n.children if c.is_named]
        if len(kids) == 2 and n.text.endswith(b"]") and kids[0].type == "expr" \
                and kids[1].type == "expr":
            return kids[0], kids[1]
        return None

    def _globals_types(self):
        self.var_types = {}
        for top in self.jf.tree.root_node.children:
            if top.type != "globals":
                continue
            for v in top.children:
                if v.type != "var_stmt":
                    continue
                t = v.child_by_field_name("type")
                d = next((c for c in v.children if c.type == "var_decl"), None)
                if t is None or d is None:
                    continue
                name = self._txt(d).split("=")[0].strip()
                self.var_types[name] = (self._txt(t), any(c.type == "array" for c in v.children))

    def _is_type(self, name: str, jtype: str, array: bool = True) -> bool:
        return self.var_types.get(name) == (jtype, array)

    def _check(self, cond: bool, msg: str) -> bool:
        if not cond:
            self.type_problems.append(msg)
        return cond

    def _scan(self):
        jf = self.jf
        calls_of = defaultdict(list)
        for c in jf.calls:
            calls_of[c.enclosing].append(c)
        self.scanned = {}
        for fn, node in self.funcs.items():
            sets, refs, rets = [], [], []
            for n in walk_preorder(node):
                t = n.type
                if t == "set_statement":
                    sets.append(n)
                elif t == "function_ref":
                    refs.append((n.start_byte, self._txt(n.child_by_field_name("name"))))
                elif t == "return_statement":
                    rets.append(n)
            self.scanned[fn] = Scan(params=param_names(node), calls=calls_of[fn], sets=sets,
                                     refs=refs, rets=rets)

    def _handlers(self):
        jf = self.jf
        slots = set()
        for fn, s in self.scanned.items():
            for n in s.sets:
                v, idx, val = _set_parts(n)
                if v is None or v.type != "id" or idx is None or val is None \
                        or val.type != "function_call" or callee_of(val) != "CreateTrigger":
                    continue
                i = self._const_int(idx)
                if i is None:
                    continue
                name = self._txt(v)
                self._check(self._is_type(name, "trigger"),
                            f"{fn}: CreateTrigger 存进了非 trigger array: {name}")
                slots.add((name, i))
        self.table_refs = set()
        handlers = defaultdict(set)
        for callee in TABLE_CALLS:
            for c in jf.call_by_callee.get(callee, ()):
                s = self.scanned.get(c.enclosing)
                if s is None:
                    continue
                args = c.arg_nodes
                if len(args) < 2:
                    continue
                parts = self._array_parts(args[0])
                if parts is None:
                    continue
                arr, i = self._ident(parts[0]), self._const_int(parts[1])
                if arr is None or i is None or (arr, i) not in slots:
                    continue
                self._check(self._is_type(arr, "trigger"),
                            f"{c.enclosing}: {callee} 的数组不是 trigger array: {arr}")
                for start, ref in s.refs_in(args[1].start_byte, args[1].end_byte):
                    self.table_refs.add(start)
                    handlers[(arr, i)].add(ref)
        self.handlers = dict(handlers)

    def _dispatchers(self):
        jf = self.jf
        self.dispatchers = {}
        for callee in DISPATCH_CALLS:
            for c in jf.call_by_callee.get(callee, ()):
                s = self.scanned.get(c.enclosing)
                if s is None:
                    continue
                args = c.arg_nodes
                parts = self._array_parts(args[0]) if args else None
                if parts is None:
                    continue
                arr, p = self._ident(parts[0]), self._ident(parts[1])
                if arr is None or p not in s.params:
                    continue
                self._check(self._is_type(arr, "trigger"),
                            f"{c.enclosing}: {callee} 的数组不是 trigger array: {arr}")
                fn = c.enclosing
                if self.dispatchers.get(fn) not in (None, (arr, s.params.index(p))):
                    raise ValueError(f"dispatcher {fn} 冲突: {self.dispatchers[fn]} "
                                     f"vs {(arr, s.params.index(p))}")
                self.dispatchers[fn] = (arr, s.params.index(p))

    def _param_offset(self, idx, p: str) -> bool:
        idx = strip_parens(idx)
        if idx is None:
            return False
        if idx.type == "id":
            return self._txt(idx) == p
        if idx.type == "expr":
            kids = [c for c in idx.children if c.is_named]
            if len(kids) == 2 and self._const_int(kids[1]) is not None:
                inner = strip_parens(kids[0])
                return inner is not None and inner.type == "id" and self._txt(inner) == p
        return False

    def _getters(self) -> dict:
        getters = {}
        for fn, s in self.scanned.items():
            if len(s.params) != 1 or not s.rets:
                continue
            arrs, ok = set(), True
            for r in s.rets:
                e = strip_parens(r.children[-1]) if r.children else None
                parts = self._array_parts(e)
                arr = self._ident(parts[0]) if parts else None
                if arr is None or not self._param_offset(parts[1], s.params[0]):
                    ok = False
                    break
                arrs.add(arr)
            if ok:
                getters[fn] = arrs
        return getters

    def _setters(self):
        jf = self.jf
        getters = self._getters()
        self.id_arrays = defaultdict(set)
        self.unresolved = []
        for callee, (arr, pos) in self.dispatchers.items():
            for c in jf.call_by_callee.get(callee, ()):
                args = c.arg_nodes
                if len(args) <= pos:
                    continue
                a0 = strip_parens(args[pos])
                if self._const_int(a0) is not None:
                    continue
                parts = self._array_parts(a0)
                name = self._ident(parts[0]) if parts else None
                if name is not None:
                    self._check(self._is_type(name, "integer"),
                                f"编号数组不是 integer array: {name} (被 {c.enclosing} 用于 {c.callee})")
                    self.id_arrays[arr].add(name)
                elif a0 is not None and a0.type == "function_call" and callee_of(a0) in getters:
                    for g in getters[callee_of(a0)]:
                        self._check(self._is_type(g, "integer"),
                                    f"getter 返回的数组不是 integer array: {g}")
                    self.id_arrays[arr] |= getters[callee_of(a0)]
                else:
                    self.unresolved.append(f"{c.enclosing}:{c.line}: 分发调用 {c.callee} 的编号实参无法解析: "
                                           f"{jf.decode(c.node.text)}")
        setters = defaultdict(set)
        for fn in self.funcs:
            s = self.scanned[fn]
            if not s.params:
                continue
            for n in s.sets:
                v, val = n.child_by_field_name("variable"), strip_parens(n.child_by_field_name("value"))
                if v is None or v.type != "id" or val is None or val.type != "id" \
                        or self._txt(val) not in s.params:
                    continue
                name = self._txt(v)
                for tarr, arrs in self.id_arrays.items():
                    if name in arrs:
                        self._check(self._is_type(name, "integer"),
                                    f"注册函数把参数写进非 integer array: {name} ({fn})")
                        setters[fn].add((tarr, s.params.index(self._txt(val))))
        changed = True
        while changed:
            changed = False
            for fn in self.funcs:
                s = self.scanned[fn]
                if not s.params:
                    continue
                for c in s.calls:
                    for tarr, pos in tuple(setters.get(c.callee, ())):
                        args = c.arg_nodes
                        if len(args) <= pos:
                            continue
                        a = self._ident(args[pos])
                        if a is None or a not in s.params:
                            continue
                        key = (tarr, s.params.index(a))
                        if key not in setters.get(fn, ()):
                            setters.setdefault(fn, set()).add(key)
                            changed = True
        self.setters = dict(setters)

    def _holder_of(self, st: Node) -> str | None:
        if st.type not in ("set_statement", "local_statement"):
            return None
        var = st.child_by_field_name("variable") or st.child_by_field_name("name")
        val = strip_parens(st.child_by_field_name("value"))
        if var is None or var.type != "id" or st.child_by_field_name("index") is not None \
                or val is None or val.type != "function_call" or callee_of(val) not in self.creators:
            return None
        return self._txt(var)

    def _blocks(self):
        reg_by_callee = {fname: (kind, ti, hi) for kind, (fname, ti, hi) in self.registrars.items()}
        self.blocks = []
        self.init_funcs = set()
        self.anomalies = []
        for fn, node in self.funcs.items():
            s = self.scanned[fn]
            ss = [c for c in node.children if c.type in STMT_TYPES]
            per_stmt = [[c for c in s.calls_in(st.start_byte, st.end_byte) if c.callee in reg_by_callee]
                        for st in ss]
            if not any(per_stmt):
                continue
            self.init_funcs.add(fn)
            cur = None
            for st, found in zip(ss, per_stmt):
                holder = self._holder_of(st)
                if holder is not None:
                    cur = Block(func=fn, holder=holder, start=st.start_byte, end=st.end_byte)
                    self.blocks.append(cur)
                if cur is None:
                    continue
                cur.end = st.end_byte
                for c in found:
                    kind, ti, hi = reg_by_callee[c.callee]
                    args = c.arg_nodes
                    cur.regs.append((kind, rawcode_of(args[ti]), self._ident(args[hi])))
        for b in self.blocks:
            holders = {h for _, _, h in b.regs if h is not None}
            b.owners = sorted({(k, c) for k, c, h in b.regs if c is not None and h == b.holder})
            if holders - {b.holder}:
                self.anomalies.append(f"{b.func}: 注册调用的 holder {sorted(holders - {b.holder})} "
                                      f"不是当前 block 的 holder {b.holder}")
            if holders and not b.owners:
                self.anomalies.append(f"{b.func}: block {b.holder} 的注册都没有归属到它")
            if len(b.owners) > 1:
                self.anomalies.append(f"{b.func}: block {b.holder} 注册了多个对象 {b.owners}")
        self.owner_blocks = [b for b in self.blocks if b.owners]

    def _funcs_in(self, s: Scan, lo: int, hi: int) -> set:
        out = {c.callee for c in s.calls_in(lo, hi) if c.callee in self.funcs}
        out.update(name for start, name in s.refs_in(lo, hi)
                   if start not in self.table_refs and name in self.funcs)
        return out

    def _registrations(self, s: Scan, lo: int, hi: int) -> set:
        out = set()
        for n in s.sets_in(lo, hi):
            v, idx, val = _set_parts(n)
            if v is None or v.type != "id" or idx is None or val is None:
                continue
            lit = self._const_int(val)
            if lit is None:
                continue
            name = self._txt(v)
            out.update((tarr, lit) for tarr, arrs in self.id_arrays.items() if name in arrs)
        for c in s.calls_in(lo, hi):
            for tarr, pos in self.setters.get(c.callee, ()):
                args = c.arg_nodes
                if len(args) > pos:
                    lit = self._const_int(args[pos])
                    if lit is not None:
                        out.add((tarr, lit))
        return out

    def _handler_funcs(self, regs: set) -> set:
        out = set()
        for key in regs:
            out |= self.handlers.get(key, set())
        return out

    def _edges(self):
        self.edges = defaultdict(set)
        first_block = {}
        for b in self.blocks:
            first_block[b.func] = min(first_block.get(b.func, b.start), b.start)
        for fn, node in self.funcs.items():
            ss = [c for c in node.children if c.type in STMT_TYPES]
            if not ss:
                continue
            s = self.scanned[fn]
            if fn in self.init_funcs:
                self.edges[(fn, PRE)] = self._funcs_in(s, ss[0].start_byte,
                                                       first_block.get(fn, ss[-1].end_byte))
            else:
                lo, hi = ss[0].start_byte, ss[-1].end_byte
                self.edges[(fn, None)] = (self._funcs_in(s, lo, hi)
                                          | self._handler_funcs(self._registrations(s, lo, hi)))
        for b in self.blocks:
            s = self.scanned[b.func]
            self.edges[(b.func, b.start)] = (self._funcs_in(s, b.start, b.end)
                                             | self._handler_funcs(self._registrations(s, b.start, b.end)))
        self.refs = defaultdict(set)
        for ctx, fs in self.edges.items():
            for f in fs:
                self.refs[f].add(ctx)

    def _reach(self):
        self.reach = defaultdict(set)
        for b in self.owner_blocks:
            for kind, code in b.owners:
                seen = set()
                stack = [(b.func, b.start)]
                while stack:
                    ctx = stack.pop()
                    if ctx in seen:
                        continue
                    seen.add(ctx)
                    for f in self.edges.get(ctx, ()):
                        if f in self.init_funcs:
                            continue
                        seen.add(f)
                        stack.append((f, None))
                self.reach[(kind, code)] |= {f for f in seen if not isinstance(f, tuple)}

    def _exclusivity(self) -> dict:
        ctx_of_owner = defaultdict(set)
        for b in self.owner_blocks:
            for kind, code in b.owners:
                ctx_of_owner[(kind, code)].add((b.func, b.start))
        excl = {}
        for key, fs in self.reach.items():
            alive = set(fs)
            changed = True
            while changed:
                changed = False
                for f in list(alive):
                    for ctx in self.refs.get(f, ()):
                        if ctx in ctx_of_owner[key]:
                            continue
                        g = ctx[0]
                        if ctx[1] is None and g in alive:
                            continue
                        alive.discard(f)
                        changed = True
                        break
            excl[key] = alive
        return excl

    def hook_ids(self, jass: list) -> dict:
        owner_of = {}
        for key, fs in self._exclusivity().items():
            for f in fs:
                if f in owner_of:
                    raise ValueError(f"{self.jf.path}: {f} 同时独属于 {owner_of[f]} 和 {key}")
                owner_of[f] = key
        blocks_of = defaultdict(list)
        for b in self.owner_blocks:
            if len(b.owners) == 1:
                blocks_of[b.func].append(b)
        out = {}
        for e in jass:
            func, start = e["loc"]["func"], e["loc"]["start"]
            hit = None
            for b in blocks_of.get(func, ()):
                if b.start <= start < b.end:
                    if hit is not None:
                        raise ValueError(f"{self.jf.path}: {e['id']} 落在多个 block 内")
                    hit = b.owners[0]
            own = hit if hit is not None else owner_of.get(func)
            if own is None or own[0] != "tower":
                continue
            if e["id"] != jass_id(func, e["loc"]["index"]):
                raise ValueError(f"{self.jf.path}: id 与 loc 不一致: {e['id']}")
            out[e["id"]] = f"slk/tower/{own[1]}/{e['id']}"
        return out
