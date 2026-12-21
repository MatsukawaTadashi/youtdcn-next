from pathlib import Path

import polib

from ..model import Translation


def save_po(path: str | Path, rows: list[Translation]) -> None:
    po = polib.POFile(encoding="utf-8", wrapwidth=0)
    po.metadata = {
        "Project-Id-Version": "youtdcn2",
        "Content-Type": "text/plain; charset=UTF-8",
    }
    for r in rows:
        po.append(polib.POEntry(msgid=r.msgid, msgstr=r.msgstr,
                                msgctxt=r.msgctxt or None, comment=r.note or None,
                                occurrences=[(i, None) for i in r.ids]))
    po.save(str(path))


def load_po(path: str | Path) -> list[Translation]:
    po = polib.pofile(str(path), encoding="utf-8")
    return [Translation(msgid=e.msgid, msgstr=e.msgstr, msgctxt=e.msgctxt or "",
                        note=e.comment or "", ids=[f for f, _ in e.occurrences])
            for e in po if e.msgid != ""]
