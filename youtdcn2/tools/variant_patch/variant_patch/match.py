from pydantic import BaseModel

from youtdcn2.translate.core.model import Entry, Translation
from youtdcn2.translate.core.writeback.resolve import TODO_PREFIX
from variant_patch.model import Match

MAX_SHOWN = 80


def is_filled(msgstr: str) -> bool:
    return bool(msgstr) and not msgstr.startswith(TODO_PREFIX)


def scope_of(eid: str) -> str:
    segs = eid.split("/")
    return "/".join(segs[:3]) if segs[0] == "slk" else segs[0]


def short(text: str) -> str:
    return text if len(text) <= MAX_SHOWN else text[:MAX_SHOWN - 1] + "…"


class BaseIndex(BaseModel):
    by_id: dict[str, Translation]
    by_text: dict[str, list[Translation]]


def index_base(rows: list[Translation]) -> BaseIndex:
    by_id: dict[str, Translation] = {}
    by_text: dict[str, list[Translation]] = {}
    for t in rows:
        if not t.msgctxt or t.ids != [t.msgctxt]:
            raise ValueError(f"基础 po 不是逐条目 po: msgctxt {t.msgctxt!r}, ids {t.ids}")
        by_id[t.msgctxt] = t
        by_text.setdefault(t.msgid, []).append(t)
    return BaseIndex(by_id=by_id, by_text=by_text)


def text_groups(index: BaseIndex, msgid: str) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for t in index.by_text.get(msgid, []):
        if is_filled(t.msgstr):
            groups.setdefault(t.msgstr, []).append(t.msgctxt)
    return groups


def in_scope(groups: dict[str, list[str]], eid: str) -> dict[str, list[str]]:
    scope = scope_of(eid)
    return {m: ids for m, ids in groups.items() if any(scope_of(i) == scope for i in ids)}


def conflict(groups: dict[str, list[str]], scoped: dict[str, list[str]]) -> Match:
    ordered = sorted(groups, key=lambda m: (m not in scoped, -len(groups[m]), m))
    note = "译文分歧, 待人工选择:\n" + "\n".join(
        f"[{n}] {m}  (例: {groups[m][0]})" for n, m in enumerate(ordered, 1))
    return Match(state="conflict", msgstr=f"{TODO_PREFIX}conflict]{ordered[0]}", note=note)


def match_text(index: BaseIndex, eid: str, msgid: str) -> Match:
    groups = text_groups(index, msgid)
    if not groups:
        return Match(state="missing")
    scoped = in_scope(groups, eid) if len(groups) > 1 else groups
    if len(scoped) != 1:
        return conflict(groups, scoped)
    (msgstr, ids), = scoped.items()
    if len(groups) == 1:
        state, lines = "text", [f"按文本匹配: {ids[0]}"]
    else:
        others = " | ".join(short(m) for m in groups if m not in scoped)
        state, lines = "scope", [f"按文本匹配 (范围 {scope_of(eid)}): {ids[0]}",
                                 f"范围外译法: {others}"]
    return Match(state=state, msgstr=msgstr, note="\n".join(lines))


def match_entry(x: Entry, index: BaseIndex) -> Match:
    old = index.by_id.get(x.id)
    if old is not None and old.msgid == x.text and is_filled(old.msgstr):
        return Match(state="base")
    m = match_text(index, x.id, x.text)
    if old is None:
        ref = ""
    elif old.msgid != x.text:
        ref = f"原文变更: {short(old.msgid)} (旧译 {short(old.msgstr)})"
    else:
        ref = "原始 po 该条目未译"
    return Match(state=m.state, msgstr=m.msgstr,
                 note="\n".join(line for line in (ref, m.note) if line))
