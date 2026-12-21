from .model import TowerEntry, UnitEntry, UnitsDoc

_FIELDS = {
    "unit": (("Name", "name"), ("Tip", "tip"), ("Description", "description")),
    "item": (("Tip", "tip"), ("Description", "description")),
    "ability": (("Name", "name"), ("Tip", "tip"), ("Untip", "untip"),
                ("Ubertip", "ubertip"), ("Unubertip", "unubertip")),
    "autocast": (("Tip", "tip"), ("Ubertip", "ubertip")),
    "buff": (("Bufftip", "bufftip"), ("Buffubertip", "buffubertip")),
}
ITEM_CATEGORIES = ("equipment", "oils", "consumables", "runes")
_EMBEDDED = (("abilities", "ability", "ability"), ("autocasts", "autocast", "autocast"),
             ("buffs", "buff", "buff"))


def _en(node, field: str) -> str | None:
    return node.fields.get(field)


def _loc(node_id: str, node, field: str) -> dict:
    return {"source": "units", "file": node.file, "unit": node_id, "key": field}


def _fields(prefix: str, node_id: str, node, kind: str, emit, skip=()):
    handled = set(skip)
    for field, key in _FIELDS[kind]:
        if field in handled:
            continue
        handled.add(field)
        en = _en(node, field)
        if not en:
            continue
        emit(f"{prefix}/{key}", en, _loc(node_id, node, field))
    for field, text in node.fields.items():
        if field not in handled:
            emit(f"{prefix}/{field.lower()}", text, _loc(node_id, node, field))


def _tower_ubertip(prefix: str, t: TowerEntry, emit):
    unit_en = _en(t.unit, "Ubertip")
    if unit_en:
        emit(f"{prefix}/ubertip", unit_en, _loc(t.unit.id, t.unit, "Ubertip"))
    item_en = _en(t.item, "Ubertip") if t.item else None
    if item_en:
        emit(f"{prefix}/item/ubertip", item_en, _loc(t.item.id, t.item, "Ubertip"))


def _tower(prefix: str, t: TowerEntry, emit):
    unit_node, item_node = t.unit, t.item
    if item_node is None:
        _fields(f"{prefix}/unit", unit_node.id, unit_node, "unit", emit,
                skip=("Ubertip",))
        _tower_ubertip(prefix, t, emit)
        _embedded(prefix, t, emit)
        return
    name_en = _en(item_node, "Name")
    if name_en:
        emit(f"{prefix}/name", name_en, _loc(item_node.id, item_node, "Name"))
    _fields(f"{prefix}/unit", unit_node.id, unit_node, "unit", emit,
            skip=("Ubertip",))
    _fields(f"{prefix}/item", item_node.id, item_node, "item", emit,
            skip=("Ubertip", "Name"))
    _tower_ubertip(prefix, t, emit)
    _embedded(prefix, t, emit)


def _embedded(prefix: str, t, emit):
    for attr, kind, seg in _EMBEDDED:
        for i, n in enumerate(getattr(t, attr)):
            _fields(f"{prefix}/{seg}/{i}", n.id, n, kind, emit)


def _item(prefix: str, uid: str, entry: UnitEntry, emit):
    name_en = _en(entry, "Name")
    if name_en:
        emit(f"{prefix}/name", name_en, _loc(uid, entry, "Name"))
    tip_en = _en(entry, "Tip")
    if tip_en and tip_en != name_en:
        emit(f"{prefix}/tip", tip_en, _loc(uid, entry, "Tip"))
    desc_en, ub_en = _en(entry, "Description"), _en(entry, "Ubertip")
    if desc_en:
        emit(f"{prefix}/description", desc_en, _loc(uid, entry, "Description"))
    if ub_en and ub_en != desc_en:
        emit(f"{prefix}/ubertip", ub_en, _loc(uid, entry, "Ubertip"))
    for attr, kind, seg in _EMBEDDED[1:]:
        for i, n in enumerate(getattr(entry, attr)):
            _fields(f"{prefix}/{seg}/{i}", n.id, n, kind, emit)
    handled = {"Name", "Tip", "Description", "Ubertip"}
    for field, text in entry.fields.items():
        if field not in handled:
            emit(f"{prefix}/{field.lower()}", text, _loc(uid, entry, field))


def _generic(prefix: str, uid: str, entry: UnitEntry, emit):
    for field, text in entry.fields.items():
        emit(f"{prefix}/{field.lower()}", text, _loc(uid, entry, field))
    for attr, kind, seg in _EMBEDDED:
        for i, n in enumerate(getattr(entry, attr)):
            _fields(f"{prefix}/{seg}/{i}", n.id, n, kind, emit)


def unit_entries(doc: UnitsDoc, emit):
    for fam_id in sorted(doc.tower_families):
        fam = doc.tower_families[fam_id]
        for tid in sorted(fam.towers):
            _tower(f"slk/tower/{tid}", fam.towers[tid], emit)
    for g in doc.categories:
        for uid in sorted(g.units):
            entry = g.units[uid]
            prefix = f"slk/{g.category}/{uid}"
            if g.category in ITEM_CATEGORIES:
                _item(prefix, uid, entry, emit)
            else:
                _generic(prefix, uid, entry, emit)
