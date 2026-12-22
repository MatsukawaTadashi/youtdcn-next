import polib

from ..model import Finding, Rule
from ..utils import entry_id, iter_active

WORDS = ("上海", "发力", "奥数")


def check_blacklist(po: polib.POFile) -> list[Finding]:
    findings: list[Finding] = []
    for entry in iter_active(po):
        if not entry.msgstr.strip():
            continue
        hits = [word for word in WORDS if word in entry.msgstr]
        if hits:
            findings.append(Finding(
                msgctxt=entry_id(entry),
                message=f"命中易混淆词: {', '.join(hits)}"))
    return findings


RULES = [
    Rule(code="text.blacklist", severity="warning", check=check_blacklist),
]
