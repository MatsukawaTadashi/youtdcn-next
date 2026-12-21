import re

import polib

from ..model import Finding, Rule
from ..utils import entry_id, iter_active

_LEADING = re.compile(r"^(?:\s|\[TODO:[^\]]*\]|<c:[0-9A-Fa-f]{8}>|</c>)+")
_LETTER = re.compile(r"[A-Za-z]")


def _visible(text: str) -> str:
    return _LEADING.sub("", text)


def check_initial(po: polib.POFile) -> list[Finding]:
    findings: list[Finding] = []
    for entry in iter_active(po):
        if not entry.msgstr.strip():
            continue
        zh = _visible(entry.msgstr)
        if not zh or not _LETTER.fullmatch(zh[0]):
            continue
        m = _LETTER.search(_visible(entry.msgid))
        if m is None:
            continue
        if zh[0].lower() != m.group(0).lower():
            findings.append(Finding(
                msgctxt=entry_id(entry),
                message=f"中文以字母开头但首字母与英文不同: {zh[0]!r} != {m.group(0)!r}"))
    return findings


RULES = [
    Rule(code="text.initial_mismatch", severity="warning", check=check_initial),
]
