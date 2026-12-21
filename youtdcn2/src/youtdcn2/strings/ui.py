import re

from ..parse.w3i import HEAD_KEYS

PATH_VALUE_RE = re.compile(r"^([_\-\w]+\\)+[_\-\w]+\.\w{3}$")


def _natkey(s: str) -> list:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


def w3i_entries(w3i, emit):
    for key in HEAD_KEYS:
        text = w3i.get_text(key)
        if text:
            emit(f"ui/w3i/{key}", text, {"source": "w3i", "key": key})


def skin_entries(skin, emit):
    sections = {}
    for section in skin.section_list:
        rows = sections.setdefault(section.id, {})
        for key, val in section.attr_list:
            if val.strip() and not PATH_VALUE_RE.match(val) and key not in rows:
                rows[key] = val
    ordered = {sid: sorted(rows.items(), key=lambda kv: _natkey(kv[0]))
               for sid, rows in sections.items() if rows}
    for sid in sorted(ordered, key=_natkey):
        for key, val in ordered[sid]:
            emit(f"ui/skin/{sid}/{key}", val, {"source": "skin", "section": sid, "key": key})
