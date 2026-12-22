from pydantic import BaseModel

from youtdcn2.translate.core.model import Entry, Fill, TODO_PREFIX, Translation
from youtdcn2.translate.core.po.lookup import Corpus, fill, index_corpus

MAX_SHOWN = 80


def is_filled(msgstr: str) -> bool:
    return bool(msgstr) and not msgstr.startswith(TODO_PREFIX)


def short(text: str) -> str:
    return text if len(text) <= MAX_SHOWN else text[:MAX_SHOWN - 1] + "…"


class BaseIndex(BaseModel):
    by_id: dict[str, Translation]
    by_text: Corpus


def index_base(rows: list[Translation]) -> BaseIndex:
    by_id: dict[str, Translation] = {}
    for t in rows:
        if not t.msgctxt:
            raise ValueError(f"基础 po 不是逐条目 po: msgid {t.msgid!r}")
        by_id[t.msgctxt] = t
    return BaseIndex(by_id=by_id, by_text=index_corpus(rows))


def match_entry(x: Entry, index: BaseIndex) -> Fill:
    old = index.by_id.get(x.id)
    if old is not None and old.msgid == x.text and is_filled(old.msgstr):
        return Fill(state="exact", msgstr=old.msgstr, note=old.note)
    got = fill(x, index.by_text)
    if old is None:
        return got
    if old.msgid != x.text:
        ref = f"原文变更: {short(old.msgid)} (旧译 {short(old.msgstr)})"
    else:
        ref = "原始 po 该条目未译"
    return Fill(state=got.state, msgstr=got.msgstr,
                note="\n".join(line for line in (ref, got.note) if line))
