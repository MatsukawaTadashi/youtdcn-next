from pathlib import Path

from loguru import logger

from ..core.model import Translation
from ..core.po.autofill import autofill, name_index
from ..core.po.io import load_po, save_po
from ..core.po.lookup import index_corpus, resolve_fill
from .extract_entries import extract_entries


def build_final_po(new_map_dir: str | Path, corpus_po_path: str | Path,
                   out_po_path: str | Path) -> list[Translation]:
    entries = extract_entries(new_map_dir)
    corpus_list = load_po(corpus_po_path)
    corpus = index_corpus(corpus_list)
    out: list[Translation] = []
    n_conflict = 0
    for e in entries:
        msgstr, note, is_conflict = resolve_fill(e, corpus)
        n_conflict += is_conflict
        out.append(Translation(msgid=e.text, msgstr=msgstr, msgctxt=e.id,
                               note=note, ids=[e.id]))

    filled = [t for t in corpus_list if t.msgstr] + [t for t in out if t.msgstr]
    by_text: dict[str, str] = {}
    for t in filled:
        by_text.setdefault(t.msgid, t.msgstr)
    index = name_index(filled)
    n_auto = 0
    for t in out:
        if t.msgstr:
            continue
        zh = autofill(t.msgctxt, t.msgid, by_text, index)
        if zh is not None:
            t.msgstr = zh
            n_auto += 1

    out.sort(key=lambda t: t.msgctxt)
    n_filled = sum(1 for t in out if t.msgstr != "")
    n_todo = sum(1 for t in out if t.msgstr.startswith("[TODO:"))
    save_po(out_po_path, out)
    logger.info(f"migrate: 条目 {len(entries)}, 一对一 entry {len(out)}, "
                f"已译 {n_filled - n_todo} (含 TODO {n_todo}, 自动填充 {n_auto}), "
                f"待译 {len(out) - n_filled}, 冲突回填 {n_conflict}")
    return out
