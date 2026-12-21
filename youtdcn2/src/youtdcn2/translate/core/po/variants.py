from ..convert.number_template import infer_result, to_template
from ..model import Aligned, Translation
from ..util.prefix import common_prefix


def group_aligned(
        rows: list[Aligned]) -> tuple[dict[str, dict[str, list[str]]], int, int]:
    by_msgid: dict[str, dict[str, list[str]]] = {}
    n_tpl = 0
    n_todo = 0
    for r in rows:
        res = infer_result(r.en, r.zh)
        if res.msgstr is not None:
            msgid, msgstr = res.msgid, res.msgstr
            n_tpl += 1
        elif res.reason is not None:
            msgid, msgstr = res.msgid, f"[TODO:{res.reason}]{to_template(r.zh)}"
            n_todo += 1
        else:
            msgid, msgstr = res.msgid, r.zh
        by_msgid.setdefault(msgid, {}).setdefault(msgstr, []).append(r.id)
    return by_msgid, n_tpl, n_todo


def emit_translations(
        groups: dict[str, dict[str, list[str]]]) -> tuple[list[Translation], int, int]:
    out: list[Translation] = []
    n_sup = 0
    n_conflict = 0
    for msgid, variants in groups.items():
        items: dict[str, list[str]] = {m: sorted(i) for m, i in variants.items()}
        if len(items) > 1:
            for m in [k for k in items if k.startswith("[TODO:")]:
                c = common_prefix(items[m])
                target = next((u for u in items
                               if not u.startswith("[TODO:")
                               and common_prefix(items[u]) == c), None)
                if target is not None:
                    items[target].extend(items.pop(m))
                    n_sup += 1
        if len(items) == 1:
            (msgstr, ids), = items.items()
            out.append(Translation(msgid=msgid, msgstr=msgstr, ids=ids))
            continue
        by_ctxt: dict[str, list[str]] = {}
        for m, ids in items.items():
            by_ctxt.setdefault(common_prefix(ids), []).append(m)
        for ctxt, msgs in by_ctxt.items():
            if ctxt and len(msgs) == 1:
                out.append(Translation(msgid=msgid, msgstr=msgs[0],
                                       msgctxt=ctxt, ids=items[msgs[0]]))
                continue
            n_conflict += 1
            msgs.sort(key=lambda m: (-len(items[m]), m))
            ids = sorted(i for m in msgs for i in items[m])
            note = "译文分歧, 待人工选择:\n" + "\n".join(
                f"[{n}] {m}  (例: {items[m][:1]})"
                for n, m in enumerate(msgs, 1))
            out.append(Translation(msgid=msgid, msgstr=f"[TODO:conflict]{msgs[0]}",
                                   msgctxt=ctxt, ids=ids, note=note))
    out.sort(key=lambda t: (t.msgid, t.msgctxt))
    return out, n_sup, n_conflict
