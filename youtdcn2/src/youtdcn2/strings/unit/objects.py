import bisect
import re
from collections import defaultdict

from ...parse.jass import (JassFile, arg_shape, call_args, callee_of, param_types,
                          rawcode_of, strip_parens, walk_preorder)
from ..roles import (ABILITY_FACTORY_SIGNATURE, CONSUMABLE_REGISTRAR_SIGNATURE,
                      DUMMY_SKILL_REGISTRAR_SIGNATURE, EQUIPMENT_REGISTRAR_SIGNATURE,
                      OIL_REGISTRAR_SIGNATURE, RUNE_REGISTRAR_SIGNATURE,
                      unique_or_none)
from .filter import (is_default_value, is_dummy_unit, is_fake_unit, is_template_name,
                     unit_attr_translatable)
from .model import CategoryGroup, ObjectNode, TowerEntry, TowerFamily, UnitEntry, UnitsDoc

SECTION_BY_TYPE = {"builder": "builders", "creep": "creeps", "challenger": "challengers",
                   "equipment": "equipment", "oil": "oils", "consumable": "consumables",
                   "runes": "runes"}
CATEGORY_ORDER = ("builders", "creeps", "equipment", "oils", "consumables",
                  "runes", "buffs", "general_buffs", "uncategorized", "unused")
SKIP_CATEGORIES = {"challengers"}

TOWER_REGISTRAR_SIGNATURE = ("integer", "integer", "integer", "real", "real", "real",
                             "integer", "integer", "integer", "integer", "integer",
                             "integer", "integer", "boolean", "integer", "integer", "real")
TOWER_REGISTRAR_PARAMS = {"tower": 0, "holder": 9, "item": 10}
HOLDER_BUFF_REGISTRAR_SIGNATURE = ("integer", "integer", "integer")
HOLDER_BUFF_REGISTRAR_PARAMS = {"ability": 1, "buff": 2}
DUMMY_SKILL_ID_INDEX = 0
ITEM_REGISTRAR_SIGNATURES = {
    "equipment": EQUIPMENT_REGISTRAR_SIGNATURE,
    "oil": OIL_REGISTRAR_SIGNATURE,
    "consumable": CONSUMABLE_REGISTRAR_SIGNATURE,
    "runes": RUNE_REGISTRAR_SIGNATURE,
}
ITEM_REGISTRAR_PARAMS = {
    "equipment": {"item": 0, "holder": 2},
    "oil": {"item": 0, "holder": 1},
    "consumable": {"item": 0, "holder": 1},
    "runes": {"item": 0, "holder": 1},
}


def extract_unit_texts(m) -> dict:
    units = {}
    for uid, unit in sorted(m.unit_text.unit_collection.items()):
        if unit.string_text is None:
            continue
        if is_dummy_unit(unit) or is_fake_unit(unit):
            continue
        attrs, locs = {}, {}
        st = unit.string_text
        for key, val in st.attr_dict.items():
            v = val[1]
            if is_default_value(key, v):
                continue
            if is_template_name(key, v):
                continue
            if not unit_attr_translatable(key, v):
                continue
            attrs[key] = v
            locs[key] = (unit.string_file.name, st.line_of.get(key, 0))
        if attrs:
            units[uid] = {"strings": attrs, "loc": locs}
    return units


def map_reference_ids(slk_data, jf: JassFile) -> set:
    ref = set(jf.rawcode_funcs)
    slk_data.expand_refs(ref)
    return ref


def _attach_node(units: dict, uid: str) -> dict:
    node = {"id": uid}
    entry = units.get(uid)
    if entry and entry.get("strings"):
        node["strings"] = entry["strings"]
        node["loc"] = entry.get("loc", {})
    return node


def _is_rawcode(arg) -> bool:
    node = strip_parens(arg)
    return node is not None and node.type == "rawcode"


def _is_holder(arg) -> bool:
    node = strip_parens(arg)
    return node is not None and node.type in ("id", "number")


def _check_signature(jf: JassFile, fname: str, signature: tuple, label: str):
    node = jf.functions.get(fname)
    if node is None:
        raise ValueError(f"{label}: 函数 {fname} 不存在")
    types = tuple(t for t, _ in param_types(node))
    if types != signature:
        raise ValueError(f"{label} {fname} 的参数类型 {types} 与常量签名 {signature} 不符")


def _check_call_args(jf: JassFile, fname: str, expected: dict):
    for site in jf.call_by_callee.get(fname, ()):
        args = call_args(site.node)
        for index, ok in expected.items():
            if index >= len(args) or not ok(args[index]):
                actual = arg_shape(args[index]) if index < len(args) else "缺失"
                raise ValueError(
                    f"{fname} 第 {site.line} 行调用的第 {index} 个实参形态为 {actual}, "
                    f"不符合常量参数位")


def tower_registrar_params(jf: JassFile, fname: str) -> dict:
    _check_signature(jf, fname, TOWER_REGISTRAR_SIGNATURE, "tower_registrar")
    _check_call_args(jf, fname, {
        TOWER_REGISTRAR_PARAMS["tower"]: _is_rawcode,
        TOWER_REGISTRAR_PARAMS["holder"]: _is_holder,
        TOWER_REGISTRAR_PARAMS["item"]: _is_rawcode,
    })
    return dict(TOWER_REGISTRAR_PARAMS)


def _check_item_registrar(jf: JassFile, tname: str, fname: str) -> dict:
    params = ITEM_REGISTRAR_PARAMS[tname]
    _check_signature(jf, fname, ITEM_REGISTRAR_SIGNATURES[tname], f"{tname}_registrar")
    _check_call_args(jf, fname, {params["item"]: _is_rawcode,
                                 params["holder"]: _is_holder})
    return params


ABILITY_FACTORY_CODE_INDEX = 2


def _ident_of(node) -> str | None:
    node = strip_parens(node)
    return node.text.decode() if node is not None and node.type == "id" else None


def _rhs_call(value):
    node = strip_parens(value)
    return node if node is not None and node.type == "function_call" else None


def _stmt_call(statement):
    for c in statement.children:
        if c.type == "function_call":
            return c
    return None


def _row(node) -> int:
    return node.start_point.row + 1


class HolderChain:
    def __init__(self, jf: JassFile, tower_registrar: str, holder_creator: str,
                 item_holder_creator: str, holder_ability_attach: str,
                 ability_factory: str, item_registrars: dict):
        self.jf = jf
        self.factory = ability_factory
        self.attach = holder_ability_attach
        tower_registrar_params(jf, tower_registrar)
        self.creators = {holder_creator, item_holder_creator}
        for creator in self.creators:
            _check_signature(jf, creator, (), "holder_creator")
        _check_signature(jf, holder_ability_attach, ("integer", "integer"),
                         "holder_ability_attach")
        _check_signature(jf, ability_factory, ABILITY_FACTORY_SIGNATURE, "ability_factory")
        _check_call_args(jf, ability_factory, {ABILITY_FACTORY_CODE_INDEX: _is_rawcode})
        self.registrars = {tower_registrar: ("tower", TOWER_REGISTRAR_PARAMS,
                                              {holder_creator})}
        for tname, fname in item_registrars.items():
            _check_item_registrar(jf, tname, fname)
            self.registrars[fname] = ("item", ITEM_REGISTRAR_PARAMS[tname],
                                      self.creators)
        self.attach_helpers = {c.enclosing for c in
                               jf.call_by_callee.get(holder_ability_attach, ())}
        self.tower_pairs = set()
        self.item_pairs = defaultdict(set)
        self._abilities = {}
        self._scan()

    def _scan(self):
        jf = self.jf
        for fname, node in jf.functions.items():
            is_helper = fname in self.attach_helpers
            holders = {}
            registered = []
            for st in node.children:
                if st.type == "set_statement":
                    var = st.child_by_field_name("variable")
                    idx = st.child_by_field_name("index")
                    val = st.child_by_field_name("value")
                    if var is None or val is None:
                        continue
                    call = _rhs_call(val)
                    if idx is not None:
                        if call is not None and callee_of(call) in self.registrars:
                            raise ValueError(
                                f"{fname} 第 {_row(call)} 行: 注册调用出现在带下标的赋值里")
                        continue
                    if var.type != "id":
                        continue
                    name = jf.decode(var.text)
                    callee = callee_of(call) if call is not None else None
                    if callee in self.creators:
                        holders[name] = [callee, []]
                        continue
                    if callee in self.registrars:
                        registered.append(self._register(fname, call, holders))
                        continue
                    holders.pop(name, None)
                elif st.type == "local_statement":
                    name = st.child_by_field_name("name")
                    val = st.child_by_field_name("value")
                    call = _rhs_call(val) if name is not None and val is not None else None
                    if call is not None and callee_of(call) in self.creators:
                        holders[jf.decode(name.text)] = [callee_of(call), []]
                elif st.type == "call_statement":
                    call = _stmt_call(st)
                    if call is None:
                        continue
                    callee = callee_of(call)
                    if callee in self.registrars:
                        registered.append(self._register(fname, call, holders))
                    elif callee == self.attach:
                        if not is_helper:
                            raise ValueError(
                                f"{fname} 第 {_row(call)} 行: attach 调用直接出现在非 helper 函数里")
                    elif callee in self.attach_helpers:
                        args = call_args(call)
                        var = _ident_of(args[0]) if len(args) == 1 else None
                        if var is None or var not in holders:
                            raise ValueError(
                                f"{fname} 第 {_row(call)} 行: attach helper {callee} "
                                f"的实参不是当前 holder 变量")
                        holders[var][1].append(callee)
                elif st.type in ("if_statement", "loop_statement"):
                    if is_helper:
                        raise ValueError(f"attach helper {fname} 含有 {st.type}, 不是直线代码")
                    for n in walk_preorder(st):
                        callee = callee_of(n) if n.type == "function_call" else None
                        if callee in self.registrars or callee == self.attach:
                            raise ValueError(
                                f"{fname} 第 {_row(n)} 行: 注册/attach 调用嵌套在 {st.type} 内")
            for kind, code, holder in (r for r in registered if r is not None):
                for helper in holder[1]:
                    for abil in self._helper_abilities(helper):
                        if kind == "tower":
                            self.tower_pairs.add((code, abil))
                        else:
                            self.item_pairs[code].add(abil)

    def _register(self, fname, call, holders) -> tuple | None:
        callee = callee_of(call)
        kind, params, creators = self.registrars[callee]
        args = call_args(call)
        var = _ident_of(args[params["holder"]])
        if var is None:
            return None
        if var not in holders or holders[var][0] not in creators:
            raise ValueError(
                f"{fname} 第 {_row(call)} 行: {callee} 的 holder 实参 {var} "
                f"不是由 {sorted(creators)} 创建的当前 holder")
        code = rawcode_of(args[params["tower" if kind == "tower" else "item"]])
        return kind, code, holders[var]

    def _helper_abilities(self, fname) -> list:
        if fname in self._abilities:
            return self._abilities[fname]
        jf = self.jf
        pt = param_types(jf.functions[fname])
        if len(pt) != 1 or pt[0][0] != "integer":
            raise ValueError(f"attach helper {fname} 的签名应为单个 integer 参数, 实际 {pt}")
        defined = {}
        out = []
        for st in jf.functions[fname].children:
            if st.type == "set_statement":
                var = st.child_by_field_name("variable")
                idx = st.child_by_field_name("index")
                val = st.child_by_field_name("value")
                if var is None or idx is not None or var.type != "id" or val is None:
                    continue
                fc = _rhs_call(val)
                if fc is not None and callee_of(fc) == self.factory:
                    defined[jf.decode(var.text)] = rawcode_of(
                        call_args(fc)[ABILITY_FACTORY_CODE_INDEX])
            elif st.type == "call_statement":
                call = _stmt_call(st)
                if call is None:
                    continue
                callee = callee_of(call)
                if callee == self.attach:
                    args = call_args(call)
                    a0 = _ident_of(args[0]) if len(args) == 2 else None
                    a1 = _ident_of(args[1]) if len(args) == 2 else None
                    if a0 != pt[0][1] or a1 not in defined:
                        raise ValueError(
                            f"attach helper {fname} 第 {_row(call)} 行: attach 实参应为 "
                            f"({pt[0][1]}, 由 {self.factory} 赋值的局部变量), 实际 "
                            f"{[jf.decode(a.text) for a in args]}")
                    out.append(defined[a1])
                elif callee in self.registrars:
                    raise ValueError(f"attach helper {fname} 内出现注册调用 {callee}")
        self._abilities[fname] = out
        return out


def _linked_pairs(jf: JassFile, reg_func: str, reg_index: int,
                  anchor_funcs, anchor_index: int = 0) -> set:
    anchor_by_caller = defaultdict(list)
    for fname in anchor_funcs:
        for c in jf.call_by_callee.get(fname, []):
            args = call_args(c.node)
            if len(args) <= anchor_index:
                continue
            rid = rawcode_of(args[anchor_index])
            if rid:
                anchor_by_caller[c.enclosing].append((c.node.start_byte, rid))
    offsets = {}
    for caller, lst in anchor_by_caller.items():
        lst.sort()
        offsets[caller] = [pos for pos, _ in lst]

    def resolve(caller, pos):
        offs = offsets.get(caller)
        if not offs:
            return None
        j = bisect.bisect_left(offs, pos)
        return anchor_by_caller[caller][j - 1][1] if j else None

    pairs = set()
    for c in jf.call_by_callee.get(reg_func, []):
        args = call_args(c.node)
        if len(args) <= reg_index:
            continue
        rid = rawcode_of(args[reg_index])
        if not rid:
            continue
        owner = resolve(c.enclosing, c.node.start_byte)
        if owner is not None:
            pairs.add((owner, rid))
        for fc in jf.call_by_callee.get(c.enclosing, []):
            owner = resolve(fc.enclosing, fc.node.start_byte)
            if owner is not None:
                pairs.add((owner, rid))
    return pairs


def extract_items(jf: JassFile, tower_registrar: str) -> dict:
    params = tower_registrar_params(jf, tower_registrar)
    tower_index, item_index = params["tower"], params["item"]
    res = {}
    for c in jf.call_by_callee.get(tower_registrar, []):
        args = call_args(c.node)
        if len(args) <= max(tower_index, item_index):
            continue
        tower = rawcode_of(args[tower_index])
        item = rawcode_of(args[item_index])
        if tower is None or item is None:
            continue
        res[tower] = item
    return res


def extract_registrations(jf: JassFile, tower_registrar: str,
                          chain: "HolderChain", holder_buff_registrar: str) -> dict:
    tower_registrar_params(jf, tower_registrar)
    items = extract_items(jf, tower_registrar)
    _check_signature(jf, holder_buff_registrar, HOLDER_BUFF_REGISTRAR_SIGNATURE,
                     "holder_buff_registrar")
    buffs = {}
    for t, b in _linked_pairs(jf, holder_buff_registrar,
                              HOLDER_BUFF_REGISTRAR_PARAMS["buff"], [tower_registrar]):
        buffs.setdefault(t, set()).add(b)
    autocasts = {}
    for t, a in chain.tower_pairs:
        autocasts.setdefault(t, set()).add(a)
    towers = {}
    for t, item in items.items():
        towers[t] = {
            "item": item,
            "buffs": sorted(buffs.get(t, ())),
            "autocasts": sorted(autocasts.get(t, ())),
        }
    return towers


def find_dummy_abilities(jf: JassFile, registrar: str) -> set:
    _check_signature(jf, registrar, DUMMY_SKILL_REGISTRAR_SIGNATURE,
                     "dummy_skill_registrar")
    _check_call_args(jf, registrar, {DUMMY_SKILL_ID_INDEX: _is_rawcode})
    ids = set()
    for c in jf.call_by_callee.get(registrar, []):
        args = call_args(c.node)
        rid = rawcode_of(args[DUMMY_SKILL_ID_INDEX])
        if rid:
            ids.add(rid)
    return ids


def find_jass_abilities(jf: JassFile, tower_registrar: str,
                        dummy_skill_registrar: str) -> dict:
    pairs = _linked_pairs(jf, dummy_skill_registrar, DUMMY_SKILL_ID_INDEX, [tower_registrar])
    result = defaultdict(set)
    for tower, abil in pairs:
        result[tower].add(abil)
    return dict(result)


def find_item_effects(jf: JassFile, item_registrars: dict,
                      holder_buff_registrar: str) -> tuple:
    funcs = [f for f in item_registrars.values() if f]
    if not funcs:
        return {}, {}
    _check_signature(jf, holder_buff_registrar, HOLDER_BUFF_REGISTRAR_SIGNATURE,
                     "holder_buff_registrar")
    buffs = defaultdict(set)
    abilities = defaultdict(set)
    for item, buff in _linked_pairs(jf, holder_buff_registrar,
                                    HOLDER_BUFF_REGISTRAR_PARAMS["buff"], funcs):
        buffs[item].add(buff)
    for item, abil in _linked_pairs(jf, holder_buff_registrar,
                                    HOLDER_BUFF_REGISTRAR_PARAMS["ability"], funcs):
        abilities[item].add(abil)
    return dict(buffs), dict(abilities)


def find_item_autocasts(chain: "HolderChain") -> dict:
    tower_abils = {abil for _, abil in chain.tower_pairs}
    result = {}
    for item, abils in chain.item_pairs.items():
        kept = {a for a in abils if a not in tower_abils}
        if kept:
            result[item] = kept
    return result


_NAME_COLOR_RE = re.compile(r"\|[cC]([0-9A-Fa-f]{8})")


def _assigned_global(call_node) -> str | None:
    p = call_node.parent
    while p is not None and p.type != "set_statement":
        p = p.parent
    if p is None:
        return None
    for k in p.children:
        if k.type == "id":
            return k.text.decode()
        if k.type == "=":
            break
    return None


def _jass_int(text: str) -> int | None:
    t = text.strip()
    try:
        return int(t[1:], 16) if t.startswith("$") else int(t, 0)
    except ValueError:
        return None


def _assigned_index(call_node) -> int | None:
    p = call_node.parent
    while p is not None and p.type != "set_statement":
        p = p.parent
    if p is None:
        return None
    idx = p.child_by_field_name("index")
    return _jass_int(idx.text.decode()) if idx is not None else None


def find_item_categories(jf: JassFile, exclude, role_funcs: dict) -> tuple:
    result = {}
    funcs = {}
    for role, tname in (("equipment_registrar", "equipment"),
                        ("oil_registrar", "oil"),
                        ("consumable_registrar", "consumable"),
                        ("rune_registrar", "runes")):
        f = role_funcs.get(role)
        if f is None or f in exclude:
            continue
        ids = set()
        for c in jf.call_by_callee.get(f, []):
            args = call_args(c.node)
            if args:
                rid = rawcode_of(args[0])
                if rid:
                    ids.add(rid)
        for uid in ids:
            result[uid] = tname
        funcs[tname] = f
    return result, funcs


_BASE36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _id_plus(rid: str, n: int) -> str:
    s = list(rid)
    i = len(s) - 1
    carry = n
    while carry > 0 and i >= 0:
        idx = _BASE36.index(s[i].upper())
        v = idx + carry
        carry = v // 36
        new = _BASE36[v % 36]
        s[i] = new.lower() if s[i].islower() else new
        i -= 1
    return "".join(s)


def _registrar_ids(jf: JassFile, registrar: str) -> set:
    ids = set()
    for c in jf.call_by_callee.get(registrar, []):
        args = call_args(c.node)
        if args:
            rid = rawcode_of(args[0])
            if rid:
                ids.add(rid)
    return ids


def find_author_units(jf: JassFile, registrar: str) -> set:
    return _registrar_ids(jf, registrar)


def find_builders(jf: JassFile, registrar: str) -> set:
    return _registrar_ids(jf, registrar)


def find_wave_units(jf: JassFile, registrar: str) -> tuple:
    groups = defaultdict(lambda: {"ids": set(), "indices": set(), "unparsed": 0})
    for c in jf.call_by_callee.get(registrar, []):
        if not (len(c.args) >= 2 and c.args[0] == "rawcode"
                and c.args[1] in ("number", "float")):
            continue
        args = call_args(c.node)
        if not args:
            continue
        rid = rawcode_of(args[0])
        if not rid:
            continue
        target = _assigned_global(c.node)
        if target:
            groups[target]["ids"].add(rid)
            index = _assigned_index(c.node)
            if index is None:
                groups[target]["unparsed"] += 1
            else:
                groups[target]["indices"].add(index)
    if len(groups) == 1:
        return set(next(iter(groups.values()))["ids"]), set()
    dense = [a for a, g in groups.items()
             if g["unparsed"] == 0 and len(g["indices"]) >= 2
             and min(g["indices"]) == 0
             and max(g["indices"]) - min(g["indices"]) + 1 == len(g["indices"])]
    challenger_arr = unique_or_none(dense)
    if challenger_arr is None:
        return set(), set()
    challengers = groups[challenger_arr]["ids"]
    creeps = set().union(*(g["ids"] for a, g in groups.items()
                           if a != challenger_arr))
    return creeps, challengers


def classify_types(jf: JassFile, tower_registrar: str, name_lookup,
                   role_names: dict) -> tuple:
    builders = find_builders(jf, role_names["builder_registrar"])
    creeps, challengers = find_wave_units(jf, role_names["wave_unit_registrar"])
    item_types, item_funcs = find_item_categories(jf, {tower_registrar}, role_names)
    authors = find_author_units(jf, role_names["author_unit_registrar"])
    if creeps:
        if name_lookup:
            def _clean(uid):
                nm = name_lookup(uid)
                if nm is None:
                    return None
                return _NAME_COLOR_RE.sub("", nm.strip().strip('"'))

            for rid in sorted(creeps):
                base_name = _clean(rid)
                if base_name is None:
                    continue
                for off in range(1, 5):
                    cand = _id_plus(rid, off)
                    if _clean(cand) == base_name:
                        creeps.add(cand)
        else:
            for rid in sorted(creeps):
                for off in range(1, 5):
                    creeps.add(_id_plus(rid, off))
    for uid in authors:
        challengers.add(uid)
    types = {}
    for uid in builders:
        types[uid] = "builder"
    for uid in creeps:
        types.setdefault(uid, "creep")
    for uid in challengers:
        types[uid] = "challenger"
    for uid, t in item_types.items():
        types[uid] = t
    return types, item_funcs


def split_general_buffs(towers: dict) -> tuple:
    usage = defaultdict(set)
    node_of = {}
    members = defaultdict(list)
    for tid, t in towers.items():
        members[t["family"]].append(tid)
        for x in t.get("buffs", []):
            usage[x["id"]].add(t["family"])
            node_of[x["id"]] = x
    general = {bid: node_of[bid] for bid, fams in usage.items() if len(fams) >= 2}
    for t in towers.values():
        t["buffs"] = [x for x in t.get("buffs", []) if x["id"] not in general]
    tower_families = {fam: {"towers": sorted(tids)} for fam, tids in members.items()}
    return tower_families, general


def attach_tower_texts(towers: dict, units: dict) -> dict:
    related = set()
    for tid, t in towers.items():
        item_id = t.get("item")
        towers[tid] = {
            "family": t["family"],
            "unit": _attach_node(units, tid),
            "item": _attach_node(units, item_id) if item_id else None,
            "abilities": [_attach_node(units, x)
                          for x in t.get("abilities", ())],
            "autocasts": [_attach_node(units, x)
                          for x in t.get("autocasts", ())],
            "buffs": [_attach_node(units, x) for x in t.get("buffs", ())],
        }
        related.add(tid)
        if item_id:
            related.add(item_id)
        related.update(t.get("abilities", ()))
        related.update(t.get("autocasts", ()))
        related.update(t.get("buffs", ()))
    return {uid: entry for uid, entry in units.items() if uid not in related}


def _tower_families(m, registered: set) -> dict:
    upg = {}
    up_targets = {}
    for uid, unit in m.unit_text.unit_collection.items():
        if unit.func_text and "Upgrade" in unit.func_text.attr_dict:
            v = unit.func_text.attr_dict["Upgrade"][1].strip().strip('"')
            if v and v != "_":
                if uid in registered:
                    if "," in v:
                        raise ValueError(f"注册塔 {uid} 的 Upgrade 是列表: {v}")
                    upg[uid] = v
                for dst in (x.strip() for x in v.split(",") if x.strip()):
                    if dst in up_targets and up_targets[dst] != uid:
                        raise ValueError(
                            f"Upgrade 链: {dst} 同时是 {up_targets[dst]} 和 {uid} 的升级目标")
                    up_targets[dst] = uid
    for t in up_targets:
        cur, seen = t, {t}
        while cur in up_targets:
            cur = up_targets[cur]
            if cur in seen:
                raise ValueError(f"Upgrade 链存在环: {t} -> {cur}")
            seen.add(cur)
    rev = {}
    for a, b in upg.items():
        rev.setdefault(b, a)
    fam = {}
    for t in set(upg) | set(rev):
        cur, seen = t, set()
        while cur in rev and cur not in seen:
            seen.add(cur)
            cur = rev[cur]
        fam[t] = cur
    return fam


def extract_towers(m, slk_data, jf, tower_registrar: str, chain: "HolderChain",
                   holder_buff_registrar: str, dummy_skill_registrar: str) -> dict:
    registered = set(extract_items(jf, tower_registrar))
    families = _tower_families(m, registered)
    slk_towers = slk_data.find_towers()
    jass_abils = find_jass_abilities(jf, tower_registrar, dummy_skill_registrar)

    towers = {}
    result = extract_registrations(jf, tower_registrar, chain, holder_buff_registrar)
    for tid, info in result.items():
        merged = dict(info)
        abils = set(slk_towers.get(tid, ())) | set(jass_abils.get(tid, ()))
        merged["buffs"] = sorted(set(info.get("buffs", ()))
                                 | slk_data.buffs_of(abils))
        merged["abilities"] = sorted(abils)
        merged["family"] = families.get(tid, tid)
        towers[tid] = merged
    for tid, abils in slk_towers.items():
        if tid not in towers:
            towers[tid] = {"item": None, "buffs": sorted(slk_data.buffs_of(abils)),
                           "autocasts": [],
                           "abilities": sorted(abils),
                           "family": families.get(tid, tid)}
    return towers


def is_quoted(v: str) -> bool:
    v = v.strip()
    return len(v) >= 2 and v[0] == '"' and v[-1] == '"'


def unquote(v: str) -> str:
    v = v.strip()
    return v[1:-1] if is_quoted(v) else v


def _file_en(entry: dict) -> tuple:
    locs = entry.get("loc", {})
    files = {locs.get(k, ("", 0))[0] for k in entry.get("strings", {})}
    if len(files) > 1:
        raise ValueError(f"对象 {entry.get('id')} 的属性分散在多个文件: {sorted(files)}")
    return (next(iter(files), ""),
            {k: unquote(v) for k, v in entry.get("strings", {}).items()})


def _node(entry: dict) -> ObjectNode:
    file, en = _file_en(entry)
    return ObjectNode(id=entry["id"], file=file, fields=en)


def _unit(uid: str, entry: dict) -> UnitEntry:
    file, en = _file_en({**entry, "id": uid})
    return UnitEntry(file=file, fields=en,
                     abilities=[_node(n) for n in entry.get("abilities", ())],
                     buffs=[_node(n) for n in entry.get("buffs", ())],
                     autocasts=[_node(n) for n in entry.get("autocasts", ())])


def build_units_doc(m, slk_data, jf, role_names: dict) -> UnitsDoc:
    tower_registrar = role_names["tower_registrar"]
    holder_buff_registrar = role_names["holder_buff_registrar"]

    def _name_lookup(uid):
        u = m.unit_text.unit_collection.get(uid)
        if u and u.string_text and "Name" in u.string_text.attr_dict:
            return u.string_text.attr_dict["Name"][1]
        return None

    types, item_funcs = classify_types(jf, tower_registrar, _name_lookup, role_names)
    chain = HolderChain(
        jf, tower_registrar, role_names["holder_creator"],
        role_names["item_holder_creator"], role_names["holder_ability_attach"],
        role_names["ability_factory"], item_funcs)
    towers = extract_towers(
        m, slk_data, jf, tower_registrar, chain, holder_buff_registrar,
        role_names["dummy_skill_registrar"])
    units = extract_unit_texts(m)
    units_rest = attach_tower_texts(towers, units)
    tower_families, general_buffs = split_general_buffs(towers)

    categorized = {c: {} for c in CATEGORY_ORDER}
    remaining = {}
    for uid, entry in units_rest.items():
        t = types.get(uid)
        if t is not None:
            categorized.setdefault(SECTION_BY_TYPE.get(t, t), {})[uid] = entry
        elif ("Bufftip" in entry.get("strings", {}) or "Buffubertip" in entry.get("strings", {})):
            categorized["buffs"][uid] = entry
        else:
            remaining[uid] = entry
    units_rest = remaining

    def _take_unit(uid):
        entry = units_rest.pop(uid, None)
        if entry is not None:
            return entry
        for items in categorized.values():
            entry = items.pop(uid, None)
            if entry is not None:
                return entry
        return None

    item_buffs, item_abilities = find_item_effects(jf, item_funcs, holder_buff_registrar)
    for mapping, key in ((item_buffs, "buffs"), (item_abilities, "abilities")):
        for item_id, ids in mapping.items():
            for sec in categorized.values():
                if item_id not in sec:
                    continue
                nodes = []
                for a in sorted(ids):
                    entry = _take_unit(a)
                    if entry is not None:
                        entry["id"] = a
                        nodes.append(entry)
                if nodes:
                    sec[item_id][key] = nodes + list(sec[item_id].get(key, ()))
                break
    for item_id, abils in find_item_autocasts(chain).items():
        for sec in categorized.values():
            if item_id in sec:
                nodes = []
                for a in sorted(abils):
                    entry = _take_unit(a)
                    if entry is not None:
                        entry["id"] = a
                        nodes.append(entry)
                if nodes:
                    sec[item_id] = {"autocasts": nodes, **sec[item_id]}
                break

    dummy_ids = find_dummy_abilities(jf, role_names["dummy_skill_registrar"])
    for cat, items in categorized.items():
        for uid in [u for u in items if u in dummy_ids]:
            items.pop(uid)
    units_rest = {uid: entry for uid, entry in units_rest.items()
                  if uid not in dummy_ids}

    def _drop(nodes):
        return [n for n in nodes if n.get("id") not in dummy_ids]

    for t in towers.values():
        for key in ("abilities", "autocasts", "buffs"):
            if key in t:
                t[key] = _drop(t[key])

    referenced = map_reference_ids(slk_data, jf)
    unused = {uid: units_rest.pop(uid) for uid in list(units_rest) if uid not in referenced}
    for fam, f in tower_families.items():
        f["towers"] = {tid: towers.pop(tid) for tid in f["towers"] if tid in towers}

    def group(cat, items) -> CategoryGroup:
        return CategoryGroup(
            category=cat,
            units={uid: _unit(uid, entry) for uid, entry in items.items()})

    where = {"general_buffs": general_buffs, "unused": unused,
             "uncategorized": units_rest}
    groups = [group(cat, where.get(cat, categorized.get(cat, {})))
              for cat in CATEGORY_ORDER if where.get(cat, categorized.get(cat, {}))]
    groups += [group(cat, items) for cat, items in categorized.items()
               if cat not in CATEGORY_ORDER and cat not in SKIP_CATEGORIES and items]

    def tower_entry(t) -> TowerEntry:
        item = t.get("item")
        return TowerEntry(unit=_node(t["unit"]),
                          item=_node(item) if item else None,
                          abilities=[_node(a) for a in t.get("abilities", ())],
                          autocasts=[_node(a) for a in t.get("autocasts", ())],
                          buffs=[_node(b) for b in t.get("buffs", ())])

    families = {fam: TowerFamily(towers={tid: tower_entry(t) for tid, t in f["towers"].items()})
                for fam, f in tower_families.items()}

    return UnitsDoc(categories=groups, tower_families=families)
