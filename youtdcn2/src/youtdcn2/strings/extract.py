from loguru import logger

from ..parse.parse_map import War3Map
from .jass import jass_extract
from .roles import resolve_roles
from .tower_jass import TowerBinding
from .ui import skin_entries, w3i_entries
from .unit.model import UnitsDoc
from .unit.objects import build_units_doc
from .unit.slk_data import SlkData
from .unit.units import unit_entries
from .unit.w3q import w3q_entries


def extract_strings(m: War3Map, role_names: dict | None = None,
                    doc: UnitsDoc | None = None) -> dict:
    entries = []
    locations = {}
    jass_groups = {}
    n_hooked = 0

    def emit(eid: str, text: str, loc=None):
        if not text.strip():
            return
        if eid in locations:
            raise ValueError(f"重复的字符串 id: {eid}")
        locations[eid] = loc
        entries.append({"id": eid, "text": text})

    if m.w3i is not None:
        w3i_entries(m.w3i, emit)
    if m.skin is not None:
        skin_entries(m.skin, emit)
    n_ui = len(entries)

    jf = m.jf
    if role_names is None:
        role_names = resolve_roles(jf, m.unit_text)
    logger.info(f"role: {role_names}")
    if doc is None:
        doc = build_units_doc(m, SlkData(m.slk), jf, role_names)
    jass, jass_groups = jass_extract(jf)
    hooked = TowerBinding(jf, role_names).hook_ids(jass)
    n_hooked = len(hooked)
    for e in jass:
        emit(hooked.get(e["id"], e["id"]), e["text"], e["loc"])
    n_jass = len(entries) - n_ui
    if m.w3q is not None:
        w3q_entries(m.w3q, emit)
    unit_entries(doc, emit)
    logger.info(f"抽取字符串 {len(entries)} 条: ui {n_ui}, jass {n_jass} (挂塔 {n_hooked}), "
                f"slk {len(entries) - n_ui - n_jass}")
    return {"entries": entries, "locations": locations, "jass_groups": jass_groups}
