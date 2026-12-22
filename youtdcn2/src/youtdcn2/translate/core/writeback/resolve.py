from ..convert.number_template import check_template, render, template_of
from ..convert.split_lines import compose, line_id, parts
from ..model import Entry, LocatedEntry, TODO_PREFIX
from ..po.lookup import Corpus, exact_fill
from ..util.color import decode
from ..util.raw import unescape
from .model import Resolved

Tokens = tuple[str, list[str]]


def to_raw(eid: str, msgid: str, msgstr: str, found: Tokens | None) -> str:
    if found is not None:
        try:
            check_template(msgid, msgstr)
            msgstr = render(msgstr, found[1])
        except ValueError as ex:
            raise ValueError(f"{eid}: {ex}") from ex
    return unescape(decode(msgstr))


def source_raw(e: LocatedEntry) -> str:
    return unescape(decode(e.text))


def _lookup(eid: str, plain: str, corpus: Corpus) -> Resolved:
    found = template_of(plain)
    msgid = plain if found is None else found[0]
    got = exact_fill(Entry(id=eid, text=msgid), corpus.get(msgid, []))
    if got is None:
        return Resolved(state="missing")
    if got.msgstr.startswith(TODO_PREFIX):
        return Resolved(state="todo")
    return Resolved(state="ok", text=to_raw(eid, msgid, got.msgstr, found))


def resolve_entry(e: LocatedEntry, corpus: Corpus) -> Resolved:
    segs = parts(e.id, e.text)
    if segs:
        got = [_lookup(line_id(e.id, i), s, corpus) for i, s in segs]
        bad = [g.state for g in got if g.state != "ok"]
        if bad:
            return Resolved(state="todo" if "todo" in bad else "missing")
        texts = iter(g.text for g in got)
        raw = compose(e.id, e.text, lambda _eid, _line: next(texts))
        if raw is None:
            raise ValueError(f"{e.id}: 多行译文拼接失败")
    else:
        got = _lookup(e.id, e.text, corpus)
        if got.state != "ok":
            return got
        raw = got.text
    if raw == source_raw(e):
        return Resolved(state="same")
    return Resolved(state="ok", text=raw)
