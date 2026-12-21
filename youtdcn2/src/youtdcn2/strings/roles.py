from collections import defaultdict

from ..parse.jass import (JassFile, call_args, callee_of, param_names, param_types,
                          strip_parens, walk_preorder)

ITEM_STRINGS_FILE = "ItemStrings.txt"

ABILITY_FACTORY_SIGNATURE = ("string", "integer", "integer", "string",
                             "integer", "integer", "real", "real", "real",
                             "real", "boolean")
WAVE_UNIT_REGISTRAR_SIGNATURE = ("integer", "real")
AUTHOR_UNIT_REGISTRAR_SIGNATURE = ("integer", "string", "string", "integer")
DUMMY_SKILL_REGISTRAR_SIGNATURE = ("integer", "string", "real")
BUILDER_REGISTRAR_SIGNATURE = ("integer", "string", "integer", "integer",
                               "integer")
EQUIPMENT_REGISTRAR_SIGNATURE = ("integer", "integer", "integer", "integer",
                                 "integer", "string", "integer", "integer",
                                 "integer", "real")
EQUIPMENT_ANCHOR_NAME = "|cffFFFF00Share Knowledge|r"
OIL_REGISTRAR_SIGNATURE = ("integer", "integer", "real", "integer", "string",
                           "integer", "integer", "integer", "real", "integer")
CONSUMABLE_REGISTRAR_SIGNATURE = ("integer", "integer", "integer", "integer",
                                  "string", "integer", "integer", "integer",
                                  "real")
RUNE_REGISTRAR_SIGNATURE = ("integer", "integer", "integer", "real", "integer",
                            "string", "integer", "integer", "integer", "real")


def unique_or_none(items):
    items = list(items)
    return items[0] if len(items) == 1 else None


def find_item_ids_by_name(unit_text, name: str) -> list:
    wanted = name.strip().strip('"')
    ids = []
    for uid, unit in unit_text.unit_collection.items():
        if unit.string_file is None or unit.string_file.name != ITEM_STRINGS_FILE:
            continue
        pair = unit.string_text.attr_dict.get("Name")
        if pair is not None and pair[1].strip().strip('"') == wanted:
            ids.append(uid)
    return ids


def _ident(jf: JassFile, node) -> str | None:
    node = strip_parens(node)
    if node is None or node.type != "id":
        return None
    return jf.decode(node.text).strip()


def _rawcode(node) -> str | None:
    node = strip_parens(node)
    if node is None or node.type != "rawcode":
        return None
    text = node.text.decode()
    return text[1:-1] if len(text) >= 2 and text[0] == "'" and text[-1] == "'" \
        else text


def _return_type(node) -> str | None:
    seen = False
    for c in node.children:
        if c.type == "returns":
            seen = True
        elif seen:
            return c.text.decode().strip()
    return None


def _matches_signature(jf: JassFile, name: str, signature: tuple,
                       returns: str = "integer") -> bool:
    node = jf.functions.get(name)
    if node is None or tuple(t for t, _ in param_types(node)) != signature:
        return False
    return _return_type(node) == returns


def _calls_native(node, callees: set):
    for n in walk_preorder(node):
        if n.type == "function_call" and callee_of(n) in callees:
            yield n


def _first_call_callee(node) -> str | None:
    for n in walk_preorder(node):
        if n.type == "function_call":
            return callee_of(n)
    return None


def _assigned_var(node) -> str | None:
    p = node.parent
    while p is not None and p.type not in ("set_statement", "function_call",
                                           "call_statement"):
        p = p.parent
    if p is None or p.type != "set_statement":
        return None
    var = p.child_by_field_name("variable")
    if var is None or var.type != "id":
        return None
    return var.text.decode().strip()


def _enclosing_call(node):
    p = node.parent
    while p is not None:
        if p.type == "function_call":
            return p
        p = p.parent
    return None


def _is_tower_registrar(jf: JassFile, name: str) -> bool:
    node = jf.functions.get(name)
    params = param_names(node) if node is not None else []
    if not params:
        return False
    for n in walk_preorder(node):
        if n.type != "function_call" or callee_of(n) != "GetUnitPointValueByType":
            continue
        args = call_args(n)
        if args and _ident(jf, args[0]) == params[0]:
            return True
    return False


def _is_ability_buff_pair_setter(jf: JassFile, name: str) -> bool:
    node = jf.functions.get(name)
    if node is None:
        return False
    params = param_types(node)
    if len(params) != 3 or any(t != "integer" for t, _ in params):
        return False
    allowed = {"function", "id", "takes", "parameter_list", "returns",
               "nothing", "endfunction", "set_statement"}
    if any(c.type not in allowed for c in node.children):
        return False
    sets = [c for c in node.children if c.type == "set_statement"]
    if len(sets) != 2:
        return False
    p0 = params[0][1]
    values = set()
    targets = set()
    for st in sets:
        var = st.child_by_field_name("variable")
        if var is None or _ident(jf, st.child_by_field_name("index")) != p0:
            return False
        value = _ident(jf, st.child_by_field_name("value"))
        if value not in (params[1][1], params[2][1]):
            return False
        values.add(value)
        targets.add(jf.decode(var.text).strip())
    return values == {params[1][1], params[2][1]} and len(targets) == 2


def _stores_param(jf: JassFile, node, param: str) -> bool:
    for n in walk_preorder(node):
        if n.type == "set_statement" and n.child_by_field_name("index") is not None:
            if _ident(jf, n.child_by_field_name("value")) == param:
                return True
    return False


def _is_holder_creator(jf: JassFile, name: str) -> bool:
    node = jf.functions.get(name)
    return node is not None and not param_types(node) \
        and _return_type(node) == "integer"


class RoleDetector:
    def __init__(self, jf: JassFile, unit_text=None):
        self.jf = jf
        self.roles = {}
        self.evidence = {}
        self.by_enclosing = defaultdict(list)
        self.call_raws = []
        for c in jf.calls:
            self.by_enclosing[c.enclosing].append(c)
            self.call_raws.append([_rawcode(a) for a in c.arg_nodes])
        self.anchor_item_id = None
        self.anchor_evidence = {"reason": "no_unit_text",
                                "item_name": EQUIPMENT_ANCHOR_NAME}
        if unit_text is not None:
            ids = find_item_ids_by_name(unit_text, EQUIPMENT_ANCHOR_NAME)
            self.anchor_evidence = {"item_ids": ids, "item_name": EQUIPMENT_ANCHOR_NAME}
            if len(ids) == 1:
                self.anchor_item_id = ids[0]
            else:
                self.anchor_evidence["reason"] = "no_item" if not ids else "ambiguous_item"

    def detect(self) -> tuple:
        for role, detector in self.DETECTORS:
            name, ev = detector(self)
            self.evidence[role] = ev
            if name is not None:
                self.roles[role] = name
        return self.roles, self.evidence

    def _calls_with(self, index: int, rawcode: str, also: str | None = None) -> list:
        return [c for c, raws in zip(self.jf.calls, self.call_raws)
                if len(raws) > index and raws[index] == rawcode
                and (also is None or also in raws)]

    def _resolve(self, sites: list, check_body) -> tuple:
        by_callee = {}
        for c in sites:
            by_callee.setdefault(c.callee, []).append(c.line)
        evidence = {
            "candidates": {name: lines for name, lines in sorted(by_callee.items())},
        }
        if len(by_callee) != 1:
            evidence["reason"] = "no_candidates" if not by_callee else "ambiguous"
            return None, evidence
        name = next(iter(by_callee))
        if not check_body(self.jf, name):
            evidence["reason"] = "structure_mismatch"
            return None, evidence
        evidence["function"] = name
        return name, evidence

    def _resolve_anchor(self, sites: list, check_body) -> tuple:
        if self.anchor_item_id is None:
            return None, dict(self.anchor_evidence)
        name, resolved = self._resolve(sites, check_body)
        evidence = dict(self.anchor_evidence)
        evidence.update(resolved)
        return name, evidence

    def _functions_with_rawcode(self, rawcode: str) -> list:
        funcs = self.jf.rawcode_funcs.get(rawcode)
        return [name for name in self.jf.functions if funcs and name in funcs]

    def _creator_from_functions(self, funcs: list, evidence: dict) -> tuple:
        candidates = {}
        for fname in funcs:
            callee = _first_call_callee(self.jf.functions[fname])
            if callee is not None:
                candidates.setdefault(callee, []).append(fname)
        evidence["functions"] = funcs
        evidence["candidates"] = candidates
        if len(candidates) != 1:
            evidence["reason"] = "no_candidates" if not candidates else "ambiguous"
            return None, evidence
        name = next(iter(candidates))
        if not _is_holder_creator(self.jf, name):
            evidence["reason"] = "structure_mismatch"
            return None, evidence
        evidence["function"] = name
        return name, evidence

    def _factory_receivers(self, factory: str) -> dict:
        jf = self.jf
        receivers = {}
        for c in jf.calls:
            if c.callee != factory:
                continue
            var = _assigned_var(c.node)
            if var is None:
                parent = _enclosing_call(c.node)
                if parent is not None:
                    receivers.setdefault(callee_of(parent), []).append(c.line)
                continue
            later = sorted(
                (x for x in self.by_enclosing.get(c.enclosing, ())
                 if x.node.start_byte > c.node.end_byte
                 and x.callee != factory),
                key=lambda x: x.node.start_byte)
            for x in later:
                if any(_ident(jf, a) == var for a in x.arg_nodes):
                    receivers.setdefault(x.callee, []).append(c.line)
        return receivers

    def detect_tower_registrar(self) -> tuple:
        return self._resolve(self._calls_with(0, "v000", also="Q000"),
                             _is_tower_registrar)

    def detect_ability_factory(self) -> tuple:
        hits = []
        for name, node in self.jf.functions.items():
            if tuple(t for t, _ in param_types(node)) != ABILITY_FACTORY_SIGNATURE:
                continue
            if _return_type(node) != "integer":
                continue
            if not _stores_param(self.jf, node, param_names(node)[0]):
                continue
            hits.append(name)
        evidence = {"signature": list(ABILITY_FACTORY_SIGNATURE),
                    "candidates": hits}
        if len(hits) != 1:
            evidence["reason"] = "no_candidates" if not hits else "ambiguous"
            return None, evidence
        evidence["function"] = hits[0]
        return hits[0], evidence

    def detect_holder_ability_attach(self) -> tuple:
        factory, _ = self.detect_ability_factory()
        if factory is None:
            return None, {"reason": "no_ability_factory"}
        receivers = self._factory_receivers(factory)
        evidence = {"ability_factory": factory,
                    "receivers": {k: len(v) for k, v in sorted(receivers.items())}}
        matches = [name for name in receivers
                   if _matches_signature(self.jf, name, ("integer", "integer"),
                                         returns="nothing")]
        if len(matches) != 1:
            evidence["reason"] = "no_candidates" if not matches else "ambiguous"
            evidence["matched"] = matches
            return None, evidence
        evidence["function"] = matches[0]
        return matches[0], evidence

    def detect_holder_buff_registrar(self) -> tuple:
        return self._resolve(self._calls_with(2, "BSTU", also="ASTU"),
                             _is_ability_buff_pair_setter)

    def detect_holder_creator(self) -> tuple:
        return self._creator_from_functions(self._functions_with_rawcode("P001"),
                                            {"anchor": "P001"})

    def detect_item_holder_creator(self) -> tuple:
        if self.anchor_item_id is None:
            return None, dict(self.anchor_evidence)
        evidence = dict(self.anchor_evidence)
        evidence["anchor"] = self.anchor_item_id
        return self._creator_from_functions(
            self._functions_with_rawcode(self.anchor_item_id), evidence)

    def detect_wave_unit_registrar(self) -> tuple:
        return self._resolve(
            self._calls_with(0, "c050"),
            lambda jf, name: _matches_signature(jf, name, WAVE_UNIT_REGISTRAR_SIGNATURE))

    def detect_author_unit_registrar(self) -> tuple:
        return self._resolve(
            self._calls_with(0, "vCRF"),
            lambda jf, name: _matches_signature(jf, name, AUTHOR_UNIT_REGISTRAR_SIGNATURE))

    def detect_dummy_skill_registrar(self) -> tuple:
        return self._resolve(self._calls_with(0, "CSIL"), self._is_dummy_skill_registrar)

    def detect_builder_registrar(self) -> tuple:
        return self._resolve(self._calls_with(0, "P000"), self._is_builder_registrar)

    def detect_equipment_registrar(self) -> tuple:
        if self.anchor_item_id is None:
            return None, dict(self.anchor_evidence)
        return self._resolve_anchor(
            self._calls_with(0, self.anchor_item_id),
            lambda jf, name: _matches_signature(jf, name, EQUIPMENT_REGISTRAR_SIGNATURE))

    def detect_oil_registrar(self) -> tuple:
        return self._resolve(
            self._calls_with(0, "I05B"),
            lambda jf, name: _matches_signature(jf, name, OIL_REGISTRAR_SIGNATURE))

    def detect_consumable_registrar(self) -> tuple:
        return self._resolve(
            self._calls_with(0, "IC00"),
            lambda jf, name: _matches_signature(jf, name, CONSUMABLE_REGISTRAR_SIGNATURE))

    def detect_rune_registrar(self) -> tuple:
        return self._resolve(
            self._calls_with(0, "IR00"),
            lambda jf, name: _matches_signature(jf, name, RUNE_REGISTRAR_SIGNATURE))

    def _is_dummy_skill_registrar(self, jf: JassFile, name: str) -> bool:
        if not _matches_signature(jf, name, DUMMY_SKILL_REGISTRAR_SIGNATURE):
            return False
        order_param = param_names(jf.functions[name])[1]
        for call in _calls_native(jf.functions[name], {"OrderId"}):
            args = call_args(call)
            if args and _ident(jf, args[0]) == order_param:
                return True
        return False

    def _is_builder_registrar(self, jf: JassFile, name: str) -> bool:
        if not _matches_signature(jf, name, BUILDER_REGISTRAR_SIGNATURE):
            return False
        unit_param = param_names(jf.functions[name])[0]
        for call in _calls_native(jf.functions[name], {"AddUnitToStock"}):
            args = call_args(call)
            if len(args) >= 2 and _ident(jf, args[1]) == unit_param:
                return True
        return False

    DETECTORS = (
        ("tower_registrar", detect_tower_registrar),
        ("ability_factory", detect_ability_factory),
        ("holder_ability_attach", detect_holder_ability_attach),
        ("holder_buff_registrar", detect_holder_buff_registrar),
        ("holder_creator", detect_holder_creator),
        ("item_holder_creator", detect_item_holder_creator),
        ("wave_unit_registrar", detect_wave_unit_registrar),
        ("author_unit_registrar", detect_author_unit_registrar),
        ("dummy_skill_registrar", detect_dummy_skill_registrar),
        ("builder_registrar", detect_builder_registrar),
        ("equipment_registrar", detect_equipment_registrar),
        ("oil_registrar", detect_oil_registrar),
        ("consumable_registrar", detect_consumable_registrar),
        ("rune_registrar", detect_rune_registrar),
    )


OPTIONAL_ROLES = ("rune_registrar",)
REQUIRED_ROLES = tuple(role for role, _ in RoleDetector.DETECTORS
                       if role not in OPTIONAL_ROLES)


def derive_roles(jf: JassFile, unit_text=None) -> tuple:
    return RoleDetector(jf, unit_text).detect()


def resolve_roles(jf: JassFile, unit_text) -> dict:
    names, evidence = derive_roles(jf, unit_text)
    missing = [r for r in REQUIRED_ROLES if r not in names]
    if missing:
        raise ValueError(
            "role 推导失败 (必需 role 未唯一命中): "
            + "; ".join(f"{r}: {evidence.get(r)}" for r in missing))
    return names
