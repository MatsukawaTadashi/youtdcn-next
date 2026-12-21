from pathlib import Path

from loguru import logger

from ...parse.parse_map import War3Map
from ...strings.jass import jass_extract
from ...strings.unit.objects import unquote
from ..core.model import JassLoc, Location, SkinLoc, UnitsLoc, W3iLoc, W3qLoc
from ..core.po.io import load_po
from ..core.po.lookup import index_corpus
from ..core.writeback.model import WriteReport
from ..core.writeback.plan import MapPlanner, error_text
from ..core.writeback.resolve import resolve_entry, source_raw
from .extract_entries import locate_entries


def write_map(map_dir: str | Path, po_path: str | Path) -> WriteReport:
    m = War3Map(map_dir)
    got = locate_entries(m)
    corpus = index_corpus(load_po(po_path))
    planner = MapPlanner(m)
    for e in got.entries:
        planner.add(e, corpus)
    files = planner.files()
    for f in files:
        if f.path.read_bytes() != f.before:
            raise ValueError(f"{f.path}: 文件在规划之后被改动")
        f.path.write_bytes(f.after)
    report = planner.report(files)
    logger.info(f"write: 条目 {report.entries}, 回写 {report.written} "
                f"(按来源 {report.by_source}), 与原文相同 {report.same}, "
                f"TODO {report.todo}, 未译 {report.missing}")
    logger.info(f"write: 写入文件 {report.files}")
    return report


def _read(m: War3Map, loc: Location, jass: dict[tuple[str, int], str]) -> str | None:
    if isinstance(loc, JassLoc):
        return jass.get((loc.func, loc.index))
    if isinstance(loc, UnitsLoc):
        unit = m.unit_text.unit_collection.get(loc.unit)
        if unit is None or unit.string_text is None:
            return None
        pair = unit.string_text.attr_dict.get(loc.key)
        return None if pair is None else unquote(pair[1])
    if isinstance(loc, SkinLoc):
        section = m.skin.section_dict.get(loc.section) if m.skin is not None else None
        pair = section.attr_dict.get(loc.key) if section is not None else None
        return None if pair is None else pair[1]
    if isinstance(loc, W3iLoc):
        return m.w3i.get_text(loc.key) if m.w3i is not None else None
    if isinstance(loc, W3qLoc):
        return None if m.w3q is None else m.w3q.objects[loc.object].mods[loc.mod].value
    raise ValueError(f"未知的位置类型 {type(loc).__name__}")


def check_map(map_dir: str | Path, translated_dir: str | Path,
              po_path: str | Path) -> int:
    got = locate_entries(War3Map(map_dir))
    corpus = index_corpus(load_po(po_path))
    m = War3Map(translated_dir)
    jass = {(x["loc"]["func"], x["loc"]["index"]): x["text"] for x in jass_extract(m.jf)[0]}
    errors: list[str] = []
    for e in got.entries:
        res = resolve_entry(e, corpus)
        want = res.text if res.state == "ok" else source_raw(e)
        have = _read(m, e.loc, jass)
        if have != want:
            errors.append(f"{e.id}: 期望 {want!r}, 实际 {have!r}")
    if errors:
        raise ValueError(error_text("回读校验失败", errors))
    logger.info(f"check: {len(got.entries)} 条与 po 一致")
    return len(got.entries)
