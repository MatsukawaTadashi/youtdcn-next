import polib

from ..model import Finding, Rule
from ..utils import COLORED_NAME, color_multiset, entry_id, iter_active, split_todo


def _wrap(en: str, zh: str) -> str | None:
    m = COLORED_NAME.match(en)
    if m is None or not m.group(2).strip():
        return None
    if color_multiset(zh):
        return None
    todo, body = split_todo(zh)
    if not body.strip():
        return None
    return f"{todo}<c:{m.group(1)}>{body}</c>"


def check_multiset(po: polib.POFile) -> list[Finding]:
    findings: list[Finding] = []
    for entry in iter_active(po):
        if not entry.msgstr.strip():
            continue
        en = color_multiset(entry.msgid)
        zh = color_multiset(entry.msgstr)
        if en != zh:
            findings.append(Finding(
                msgctxt=entry_id(entry),
                fixable=_wrap(entry.msgid, entry.msgstr) is not None,
                message=f"色号数量不一致: msgid={dict(en)} msgstr={dict(zh)}"))
    return findings


def fix_wrap(po: polib.POFile) -> list[Finding]:
    fixed: list[Finding] = []
    for entry in iter_active(po):
        if not entry.msgstr.strip():
            continue
        value = _wrap(entry.msgid, entry.msgstr)
        if value is None or value == entry.msgstr:
            continue
        entry.msgstr = value
        fixed.append(Finding(msgctxt=entry_id(entry), fixable=True,
                             message=f"已按英文色号包裹: {value}"))
    return fixed


RULES = [
    Rule(code="color.multiset_mismatch", severity="warning",
         check=check_multiset, fix=fix_wrap),
]
