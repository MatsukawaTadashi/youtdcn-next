from ..model import Entry, Fill, TODO_PREFIX, Translation

Corpus = dict[str, list[Translation]]
SCOPE_PREFIXES = ("slk/tower/", "slk/equipment/")
CONFLICT_NOTE = "译文分歧, 待人工选择:\n"


def index_corpus(rows: list[Translation]) -> Corpus:
    corpus: Corpus = {}
    for t in rows:
        corpus.setdefault(t.msgid, []).append(t)
    return corpus


def scope_of(eid: str) -> str:
    segs = eid.split("/")
    return "/".join(segs[:3]) if segs[0] == "slk" else segs[0]


def exact_fill(entry: Entry, cands: list[Translation]) -> Fill | None:
    exact = [t for t in cands if t.msgctxt == entry.id]
    if len({t.msgstr for t in exact}) == 1 and exact[0].msgstr:
        return Fill(state="exact", msgstr=exact[0].msgstr, note=exact[0].note)
    return None


def conflict_fill(eid: str, groups: dict[str, list[Translation]],
                  scores: dict[str, int]) -> Fill:
    ordered = _ranked(groups, scores)
    note = CONFLICT_NOTE + "\n".join(
        f"[{n}] {m}  (例: {rows[0].msgctxt})" for n, (m, rows) in enumerate(ordered, 1))
    return Fill(state="conflict", msgstr=f"{TODO_PREFIX}conflict]{ordered[0][0]}", note=note)


def _prefix_len(a: str, b: str) -> int:
    x, y = a.split("/"), b.split("/")
    k = 0
    while k < min(len(x), len(y)) and x[k] == y[k]:
        k += 1
    return k


def _ranked(groups: dict[str, list[Translation]],
            scores: dict[str, int]) -> list[tuple[str, list[Translation]]]:
    return sorted(groups.items(), key=lambda kv: (-scores[kv[0]], -len(kv[1]), kv[0]))


def fill(entry: Entry, corpus: Corpus) -> Fill:
    # 0 候选: 英文相同的语料行, 按译文分组, 空译文的行丢掉
    cands = corpus.get(entry.text, [])
    groups: dict[str, list[Translation]] = {}
    for t in cands:
        if t.msgstr:
            groups.setdefault(t.msgstr, []).append(t)
    if not groups:
        return Fill(state="missing")

    # 1 text: 全局只有一种译法
    if len(groups) == 1:
        row = next(iter(groups.values()))[0]
        return Fill(state="text", msgstr=row.msgstr, note=row.note)

    # 2 scope (大类): 同一大类 (jass / slk/<类>/<id> / ui) 内只有一种译法
    scope = scope_of(entry.id)
    scores = {m: int(any(scope_of(t.msgctxt) == scope for t in rows)) for m, rows in groups.items()}
    ordered = _ranked(groups, scores)
    if scores[ordered[0][0]] > scores[ordered[1][0]]:
        return Fill(state="scope", msgstr=ordered[0][1][0].msgstr, note=ordered[0][1][0].note)

    # 3 scope (前缀): 只对塔和装备, 最长公共前缀分唯一最高
    if entry.id.startswith(SCOPE_PREFIXES):
        scores = {m: max(_prefix_len(t.msgctxt, entry.id) for t in rows)
                  for m, rows in groups.items()}
        ordered = _ranked(groups, scores)
        if scores[ordered[0][0]] > scores[ordered[1][0]]:
            return Fill(state="scope", msgstr=ordered[0][1][0].msgstr, note=ordered[0][1][0].note)

    # 4 exact: id 完全相同的语料行. 为同版本设计, 属于猜测, 只在前面都没命中时使用
    got = exact_fill(entry, cands)
    if got is not None:
        return got

    # 5 conflict
    return conflict_fill(entry.id, groups, scores)
