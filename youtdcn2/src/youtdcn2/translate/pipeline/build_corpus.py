from pathlib import Path

from loguru import logger

from ...parse.parse_map import War3Map
from ...strings.extract import extract_strings
from ...strings.roles import resolve_roles
from ...strings.unit.objects import build_units_doc
from ...strings.unit.slk_data import SlkData
from ..core.align.pair import pair_rows
from ..core.convert.id_rewrite import apply_renames, name_prefixes
from ..core.convert.prepare import normalize_entries
from ..core.model import Translation
from ..core.po.io import save_po
from ..core.po.variants import emit_translations, group_aligned


def build_corpus(en_map_dir: str | Path, cn_map_dir: str | Path,
                 po_path: str | Path) -> list[Translation]:
    m_en = War3Map(en_map_dir)
    role_names = resolve_roles(m_en.jf, m_en.unit_text)
    doc = build_units_doc(m_en, SlkData(m_en.slk), m_en.jf, role_names)
    en_res = extract_strings(m_en, role_names=role_names, doc=doc)
    en_entries = normalize_entries(en_res["entries"])
    renamed, raw_ids = apply_renames(en_entries, name_prefixes(doc))

    m_cn = War3Map(cn_map_dir)
    cn_res = extract_strings(m_cn, role_names=role_names)
    cn_by_id = {e.id: e.text for e in normalize_entries(cn_res["entries"])}

    rows = pair_rows(renamed, raw_ids, cn_by_id)
    groups, n_tpl, n_todo = group_aligned(rows)
    out, n_sup, n_conflict = emit_translations(groups)
    save_po(po_path, out)
    n_line = sum(1 for r in rows if "/line/" in r.id)
    logger.info(f"align: 行对 {len(rows)} (行条目 {n_line} 条), 语料 {len(out)} 条 "
                f"(模板 {n_tpl}, TODO 标记 {n_todo}, 被模板取代 {n_sup}, "
                f"冲突消歧 {n_conflict}, 前缀消歧 {len(out) - len(groups) - n_conflict} 条)")
    return out
