import re

from ....strings.unit.model import ObjectNode, TowerEntry, UnitEntry, UnitsDoc
from ....strings.unit.units import ITEM_CATEGORIES
from ..model import Entry
from ..util.color import RAW_COLOR_RE

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slug(name: str) -> str:
    s = _SLUG_RE.sub("_", RAW_COLOR_RE.sub("", name).strip().lower()).strip("_")
    if not s:
        raise ValueError(f"无法由名字生成 id: {name!r}")
    return s


def _node_name(node: ObjectNode | UnitEntry | None) -> str:
    v = node.fields.get("Name") if node is not None else None
    return RAW_COLOR_RE.sub("", v).strip() if v else ""


def _tower_name(t: TowerEntry) -> str:
    return _node_name(t.item) or _node_name(t.unit)


def _unique(seen: dict[str, str], key: str, raw: str, what: str) -> None:
    if key in seen:
        raise ValueError(f"{what} 重复: {key!r} -> {seen[key]} / {raw}")
    seen[key] = raw


def name_prefixes(doc: UnitsDoc) -> dict[str, str]:
    renames: dict[str, str] = {}
    seen_f: dict[str, str] = {}
    seen_t: dict[str, str] = {}
    seen_i: dict[str, str] = {}
    for fam_id, fam in sorted(doc.tower_families.items()):
        base = fam.towers.get(fam_id)
        if base is None or not _tower_name(base):
            raise ValueError(f"family {fam_id} 的起始塔缺失或没有 Name, 无法命名")
        fam_name = _slug(_tower_name(base))
        _unique(seen_f, fam_name, fam_id, "family_name")
        for tid, t in sorted(fam.towers.items()):
            if not _tower_name(t):
                raise ValueError(f"塔 {tid} 没有 Name")
            tslug = _slug(_tower_name(t))
            _unique(seen_t, tslug, tid, "tower_name")
            renames[f"slk/tower/{tid}"] = f"slk/tower/{fam_name}/{tslug}"
    for g in doc.categories:
        if g.category in ITEM_CATEGORIES:
            for uid, entry in sorted(g.units.items()):
                if not _node_name(entry):
                    raise ValueError(f"物品 {uid} 没有 Name")
                _unique(seen_i, _slug(_node_name(entry)), uid, "item_name")
                renames[f"slk/{g.category}/{uid}"] = f"slk/{g.category}/{_slug(_node_name(entry))}"
    return renames


def apply_renames(entries: list[Entry], renames: dict[str, str]) -> tuple[list[Entry], dict[str, str]]:
    out: list[Entry] = []
    raw_ids: dict[str, str] = {}
    for e in entries:
        raw = e.id
        eid = raw
        segs = raw.split("/", 3)
        if len(segs) == 4 and raw[:-len(segs[3]) - 1] in renames:
            eid = renames[raw[:-len(segs[3]) - 1]] + "/" + segs[3]
            raw_ids[eid] = raw
        out.append(Entry(id=eid, text=e.text))
    return out, raw_ids
