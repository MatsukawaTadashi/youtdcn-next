from ..model import Entry, Translation


def index_corpus(rows: list[Translation]) -> dict[str, list[Translation]]:
    corpus: dict[str, list[Translation]] = {}
    for t in rows:
        corpus.setdefault(t.msgid, []).append(t)
    return corpus


def resolve_entry(cands: list[Translation], eid: str) -> Translation | None:
    exact = [t for t in cands if t.msgctxt == eid]
    if not exact:
        return None
    if len({t.msgstr for t in exact}) == 1:
        return exact[0]
    return None


def resolve_fill(entry: Entry,
                 corpus: dict[str, list[Translation]]) -> tuple[str, str, bool]:
    cands = corpus.get(entry.text)
    if cands is None:
        return "", "", False
    src = resolve_entry(cands, entry.id)
    if src is None:
        return "", "", False
    return src.msgstr, src.note, False
