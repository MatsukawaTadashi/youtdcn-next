import polib

from ..model import Finding, Rule
from ..utils import TODO_ANY, iter_active


def check_present(po: polib.POFile) -> list[Finding]:
    findings: list[Finding] = []
    for entry in iter_active(po):
        m = TODO_ANY.search(entry.msgstr)
        if m is not None:
            findings.append(Finding(msgctxt=entry.msgctxt,
                                    message=f"存在 TODO 标记: {m.group(0)}"))
    return findings


RULES = [
    Rule(code="todo.present", severity="error", check=check_present),
]