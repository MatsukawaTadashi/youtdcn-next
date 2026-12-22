import re

import polib

from ..model import Finding, Rule
from ..utils import iter_active, split_todo

_LEAD = re.compile(r"^\s*")
_TRAIL = re.compile(r"\s*$")
_COLON_SPACE = re.compile(r":[ \t]+$")
_ELLIPSIS_EN = re.compile(r"(?:\.\.\.|…)$")
_ELLIPSIS_ZH = re.compile(r"(?:\.\.\.|……|…)$")
_END_PUNCT = ".。!！?？:："
_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


def _fix_body(en: str, body: str) -> tuple[str, bool]:
    if "\r" not in en:
        body = body.replace("\r\n", "\n")
    en_lead = _LEAD.match(en).group()
    en_trail = _TRAIL.search(en).group()
    body = body.strip()
    en_body = en.strip()
    if _ELLIPSIS_EN.search(en_body) and _ELLIPSIS_ZH.search(body):
        return en_lead + body + en_trail, True
    last = en_body[-1] if en_body else ""
    fixable = True
    if last in ".。":
        stripped = body.rstrip(_END_PUNCT)
        fixable = _CJK.fullmatch(stripped[-1:]) is not None
        body = stripped + "。"
    elif last in "!！":
        body = body.rstrip(_END_PUNCT) + "！"
    elif last in "?？":
        body = body.rstrip(_END_PUNCT) + "？"
    elif last in ":：":
        body = body.rstrip(_END_PUNCT) + "："
    else:
        body = body.rstrip(_END_PUNCT)
    return en_lead + body + en_trail, fixable


def normalize(en: str, zh: str) -> tuple[str, bool]:
    prefix, body = split_todo(zh)
    if _COLON_SPACE.search(en) and body == body.rstrip() and body.rstrip().endswith("："):
        return prefix + body, True
    fixed, fixable = _fix_body(en, body)
    return prefix + fixed, fixable


def check_normalize(po: polib.POFile) -> list[Finding]:
    findings: list[Finding] = []
    for entry in iter_active(po):
        if not entry.msgstr.strip():
            continue
        if entry.msgstr == entry.msgid:
            continue
        value, fixable = normalize(entry.msgid, entry.msgstr)
        if value != entry.msgstr:
            findings.append(Finding(msgctxt=entry.msgctxt, fixable=fixable,
                                    message="空格/标点不符合英文格式"))
    return findings


def fix_normalize(po: polib.POFile) -> list[Finding]:
    fixed: list[Finding] = []
    for entry in iter_active(po):
        if not entry.msgstr.strip():
            continue
        if entry.msgstr == entry.msgid:
            continue
        value, fixable = normalize(entry.msgid, entry.msgstr)
        if not fixable or value == entry.msgstr:
            continue
        entry.msgstr = value
        fixed.append(Finding(msgctxt=entry.msgctxt, fixable=True,
                             message="已规范空格/标点"))
    return fixed


RULES = [
    Rule(code="text.normalize", severity="warning",
         check=check_normalize, fix=fix_normalize),
]