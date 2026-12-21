from pathlib import Path

from loguru import logger
from pydantic import TypeAdapter

from ...parse.parse_map import War3Map
from ...strings.extract import extract_strings
from ...strings.roles import resolve_roles
from ...strings.unit.objects import build_units_doc
from ...strings.unit.slk_data import SlkData
from ..core.convert.id_rewrite import apply_renames, name_prefixes
from ..core.convert.prepare import expand_entry, normalize_entries
from ..core.convert.split_lines import parts
from ..core.model import Entry, Extracted, Location, LocatedEntry

_LOCATION = TypeAdapter(Location)


def locate_entries(m: War3Map) -> Extracted:
    role_names = resolve_roles(m.jf, m.unit_text)
    doc = build_units_doc(m, SlkData(m.slk), m.jf, role_names)
    extracted = extract_strings(m, role_names=role_names, doc=doc)
    entries = normalize_entries(extracted["entries"])
    n_skip = len(extracted["entries"]) - len(entries)
    locations = extracted["locations"]
    renamed, raw_ids = apply_renames(entries, name_prefixes(doc))
    out: list[LocatedEntry] = []
    seen: set[str] = set()
    for e in renamed:
        if e.id in seen:
            raise ValueError(f"名字 id 重复: {e.id}")
        seen.add(e.id)
        raw = raw_ids.get(e.id, e.id)
        if locations.get(raw) is None:
            raise ValueError(f"{e.id}: 缺少位置信息")
        out.append(LocatedEntry(id=e.id, raw_id=raw, text=e.text,
                                loc=_LOCATION.validate_python(locations[raw])))
    return Extracted(entries=out, role_names=role_names, n_filtered=n_skip)


def extract_entries(map_dir: str | Path) -> list[Entry]:
    got = locate_entries(War3Map(map_dir))
    out: list[Entry] = []
    n_lines = 0
    for e in got.entries:
        if parts(e.id, e.text):
            n_lines += 1
        out.extend(expand_entry(Entry(id=e.id, text=e.text)))
    n_tpl = sum(1 for e in out if "{" in e.text)
    n_esc = sum(1 for e in out if "<u:" in e.text)
    logger.info(f"extract: 条目 {len(out)} (junk 过滤 {got.n_filtered} 条, 多行拆出 {n_lines} 条, "
                f"模板化 {n_tpl} 条, 原字节转义 {n_esc} 条)")
    return out
