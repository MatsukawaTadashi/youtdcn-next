from collections.abc import Callable

from ....strings.unit.units import ITEM_CATEGORIES

_TOWER_FIELDS = (("ubertip",), ("item", "ubertip"))
_ITEM_FIELDS = (("description",), ("ubertip",))
_UPGRADE_FIELDS = ("ubertip",)
_BUILDER_FIELDS = ("ubertip",)
MULTILINE_EMBEDDED_FIELDS = (("ability", "ubertip"), ("autocast", "ubertip"),
                             ("buff", "buffubertip"))
_EMBEDDED_FIELDS = set(MULTILINE_EMBEDDED_FIELDS)


def is_split(eid: str) -> bool:
    segs = eid.split("/")
    if len(segs) < 2 or segs[0] != "slk":
        return False
    if segs[1] == "upgrade":
        return len(segs) >= 4 and segs[3] in _UPGRADE_FIELDS
    if segs[1] == "builders":
        return len(segs) >= 4 and segs[3] in _BUILDER_FIELDS
    if segs[1] == "tower":
        if len(segs) < 5:
            return False
        rest, fields = tuple(segs[4:]), _TOWER_FIELDS
    elif segs[1] in ITEM_CATEGORIES:
        if len(segs) < 4:
            return False
        rest, fields = tuple(segs[3:]), _ITEM_FIELDS
    else:
        return False
    if rest in fields:
        return True
    return len(rest) == 3 and rest[1].isdigit() and (rest[0], rest[2]) in _EMBEDDED_FIELDS


def line_id(eid: str, i: int) -> str:
    return f"{eid}/line/{i}"


def parts(eid: str, text: str) -> list[tuple[int, str]]:
    if not is_split(eid) or "|n" not in text:
        return []
    return [(i, s) for i, s in enumerate(text.split("|n")) if s.strip()]


def compose(eid: str, text: str, pick: Callable[[str, str], str | None]) -> str | None:
    out: list[str] = []
    for i, s in enumerate(text.split("|n")):
        if not s.strip():
            out.append(s)
            continue
        zh = pick(line_id(eid, i), s)
        if zh is None:
            return None
        out.append(zh)
    return "|n".join(out)
