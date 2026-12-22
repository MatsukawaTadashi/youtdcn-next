import polib

from ..model import Finding, Rule
from ..utils import (
    BUY_PREFIX,
    COLORED_NAME,
    TAG,
    UNIT_FIELDS,
    index,
    is_ignored,
    iter_active,
    name_key,
    split_todo,
    tower_base,
)


def _source(entry: polib.POEntry) -> tuple[str, str, str] | None:
    raw = entry.msgstr.strip()
    if not raw or TAG.search(raw):
        return None
    todo, zh = split_todo(raw)
    return entry.msgid.strip(), todo, zh


def check_source_invalid(po: polib.POFile) -> list[Finding]:
    by_ctxt = index(po)
    findings: list[Finding] = []
    for entry in iter_active(po):
        key = name_key(entry.msgctxt or "")
        if key is None:
            continue
        raw = entry.msgstr.strip()
        if not raw:
            continue
        if TAG.search(raw):
            findings.append(Finding(msgctxt=entry.msgctxt,
                                    message=f"塔名译文含颜色标签: {raw}"))
            continue
        en = entry.msgid.strip()
        base = tower_base(*key)
        for field in UNIT_FIELDS:
            unit = by_ctxt.get(f"{base}/{field}")
            if unit is None or is_ignored(unit) or not unit.msgstr.strip():
                continue
            m = COLORED_NAME.match(unit.msgid.strip())
            if m is None or m.group(2) != en:
                findings.append(Finding(
                    msgctxt=unit.msgctxt,
                    message=f"msgid 不符合 <c:色号>{en}</c>: {unit.msgid!r}"))
    return findings


def check_missing(po: polib.POFile) -> list[Finding]:
    by_ctxt = index(po)
    findings: list[Finding] = []
    for entry in iter_active(po):
        key = name_key(entry.msgctxt or "")
        if key is None:
            continue
        source = _source(entry)
        if source is None:
            continue
        en, _, _ = source
        base = tower_base(*key)
        item = by_ctxt.get(f"{base}/item/tip")
        if item is None:
            findings.append(Finding(msgctxt=f"{base}/item/tip", fixable=False,
                                    message=f"缺少购买字段: Buy {en}"))
        elif not is_ignored(item) and not item.msgstr.strip():
            findings.append(Finding(msgctxt=item.msgctxt, fixable=True,
                                    message=f"购买字段未填: {item.msgid}"))
        for field in UNIT_FIELDS:
            unit = by_ctxt.get(f"{base}/{field}")
            if unit is None:
                findings.append(Finding(msgctxt=f"{base}/{field}", fixable=False,
                                        message=f"缺少字段: {field}"))
            elif not is_ignored(unit) and not unit.msgstr.strip():
                findings.append(Finding(msgctxt=unit.msgctxt, fixable=True,
                                        message=f"字段未填: {unit.msgid}"))
    return findings


def fix_missing(po: polib.POFile) -> list[Finding]:
    by_ctxt = index(po)
    fixed: list[Finding] = []
    for entry in iter_active(po):
        key = name_key(entry.msgctxt or "")
        if key is None:
            continue
        source = _source(entry)
        if source is None:
            continue
        en, todo, zh = source
        base = tower_base(*key)
        item = by_ctxt.get(f"{base}/item/tip")
        if item is not None and not is_ignored(item) and not item.msgstr.strip():
            expected = f"Buy {en}"
            if item.msgid.strip() != expected:
                raise ValueError(
                    f"{item.msgctxt}: msgid 与塔名不匹配: {item.msgid!r} != {expected!r}")
            item.msgstr = f"{todo}{BUY_PREFIX}{zh}"
            fixed.append(Finding(msgctxt=item.msgctxt, fixable=True,
                                 message=f"已填购买字段: {item.msgstr}"))
        for field in UNIT_FIELDS:
            unit = by_ctxt.get(f"{base}/{field}")
            if unit is None or is_ignored(unit) or unit.msgstr.strip():
                continue
            m = COLORED_NAME.match(unit.msgid.strip())
            if m is None or m.group(2) != en:
                raise ValueError(
                    f"{unit.msgctxt}: msgid 不是 <c:色号>{en}</c>: {unit.msgid!r}")
            unit.msgstr = f"{todo}<c:{m.group(1)}>{zh}</c>"
            fixed.append(Finding(msgctxt=unit.msgctxt, fixable=True,
                                 message=f"已填字段: {unit.msgstr}"))
    return fixed


def check_mismatch(po: polib.POFile) -> list[Finding]:
    by_ctxt = index(po)
    findings: list[Finding] = []
    for entry in iter_active(po):
        key = name_key(entry.msgctxt or "")
        if key is None:
            continue
        source = _source(entry)
        if source is None:
            continue
        en, _, zh = source
        base = tower_base(*key)
        item = by_ctxt.get(f"{base}/item/tip")
        if item is not None and not is_ignored(item) and item.msgstr.strip():
            _, body = split_todo(item.msgstr.strip())
            want = f"{BUY_PREFIX}{zh}"
            if body != want:
                findings.append(Finding(
                    msgctxt=item.msgctxt,
                    message=f"购买字段与塔名不一致: {body!r} != {want!r}"))
        for field in UNIT_FIELDS:
            unit = by_ctxt.get(f"{base}/{field}")
            if unit is None or is_ignored(unit) or not unit.msgstr.strip():
                continue
            m = COLORED_NAME.match(unit.msgid.strip())
            if m is None or m.group(2) != en:
                continue
            _, body = split_todo(unit.msgstr.strip())
            want = f"<c:{m.group(1)}>{zh}</c>"
            if body != want:
                findings.append(Finding(
                    msgctxt=unit.msgctxt,
                    message=f"{field} 与塔名不一致: {body!r} != {want!r}"))
    return findings


RULES = [
    Rule(code="tower.source_invalid", severity="error",
         check=check_source_invalid),
    Rule(code="tower.missing", severity="warning",
         check=check_missing, fix=fix_missing),
    Rule(code="tower.mismatch", severity="warning",
         check=check_mismatch),
]