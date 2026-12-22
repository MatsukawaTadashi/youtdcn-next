import re
from collections import Counter

import polib

from ..core.model import TODO_PREFIX

BUY_PREFIX = "购买 "
TOWER_PREFIX = "slk/tower/"
NAME_PARTS = 5
UNIT_FIELDS = ("unit/name", "unit/tip")

TODO_START = re.compile(rf"^{re.escape(TODO_PREFIX)}[^\]]*\]")
TODO_ANY = re.compile(rf"{re.escape(TODO_PREFIX)}[^\]]*\]")
IGNORE = re.compile(r"#\s*ignore\b", re.IGNORECASE)
COLOR = re.compile(r"<c:([0-9A-Fa-f]{8})>|\|c([0-9A-Fa-f]{8})", re.IGNORECASE)
RESET = re.compile(r"</c>|\|r", re.IGNORECASE)
COLORED_NAME = re.compile(r"^<c:([0-9A-Fa-f]{8})>([^<]*)</c>$", re.DOTALL)
TAG = re.compile(r"<c:|\|c|</c>", re.IGNORECASE)


def entry_id(entry: polib.POEntry) -> str:
    if entry.msgctxt:
        return entry.msgctxt
    if entry.occurrences:
        return entry.occurrences[0][0]
    return ""


def is_ignored(entry: polib.POEntry) -> bool:
    return (IGNORE.search(entry.comment or "") is not None
            or IGNORE.search(entry.tcomment or "") is not None)


def iter_active(po: polib.POFile) -> list[polib.POEntry]:
    return [entry for entry in po if not is_ignored(entry)]


def name_key(msgctxt: str) -> tuple[str, str] | None:
    parts = msgctxt.split("/")
    if (len(parts) == NAME_PARTS and parts[0] == "slk"
            and parts[1] == "tower" and parts[4] == "name"):
        return parts[2], parts[3]
    return None


def index(po: polib.POFile) -> dict[str, polib.POEntry]:
    by_ctxt: dict[str, polib.POEntry] = {}
    for entry in po:
        if not entry.msgctxt:
            continue
        if entry.msgctxt in by_ctxt:
            raise ValueError(f"重复的 msgctxt: {entry.msgctxt!r}")
        by_ctxt[entry.msgctxt] = entry
    return by_ctxt


def split_todo(text: str) -> tuple[str, str]:
    m = TODO_START.match(text)
    if m is None:
        return "", text
    return m.group(0), text[m.end():]


def color_multiset(text: str) -> Counter[str]:
    counts: Counter[str] = Counter(
        (m.group(1) or m.group(2)).lower() for m in COLOR.finditer(text))
    counts.update("reset" for _ in RESET.finditer(text))
    return counts


def tower_base(family: str, tower: str) -> str:
    return f"{TOWER_PREFIX}{family}/{tower}"