import re

from ....strings.unit.units import ITEM_CATEGORIES
from ..model import Translation
from ..util.color import strip

ITEM_NAME_RE = re.compile(rf"slk/(?:{'|'.join(ITEM_CATEGORIES)})/[^/]+/name")
AUTOCAST_SUFFIX = {0: "V", 1: "C", 2: "X"}
AUTOCAST_TIP_RE = re.compile(r"/autocast/(\d+)/tip$")

ITEM_TIP_ID_RE = re.compile(r"slk/equipment/[^/]+/tip")
ITEM_TIP_RE = re.compile(
    r"^(?P<name><c:[0-9A-Fa-f]{8}>[^<]+) "
    r"\((?P<rarity>Common|Uncommon|Rare|Unique)\)</c>$")
RARITY_ZH = {"Common": "普通", "Uncommon": "罕见", "Rare": "稀有", "Unique": "独特"}
PURCHASE_ID_RE = re.compile(r"slk/upgrade/[^/]+/(?:name|tip)/\d+")
PURCHASE_NAME_RE = re.compile(r"^<c:[0-9A-Fa-f]{8}>[^<]+</c>$")
PURCHASE_BUY_RE = re.compile(r"^Buy (?P<name><c:[0-9A-Fa-f]{8}>[^<]+</c>)$")
PURCHASE_COUNT_RE = re.compile(r"^Purchase (?P<name>.+) x(?P<count>\{\d+\})$")
PURCHASE_COLORED_RE = re.compile(
    r"^Purchase (?P<color><c:[0-9A-Fa-f]{8}>)(?P<name>[^<]+)</c>$")


def name_index(rows: list[Translation]) -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}
    for t in rows:
        if t.msgstr and t.ids and all(ITEM_NAME_RE.fullmatch(i) for i in t.ids):
            index.setdefault(strip(t.msgid), []).append(t.msgstr)
    return index


def _pick(got: list[str], name: str, stripped: bool = False) -> str | None:
    vals = sorted({strip(z) if stripped else z for z in got})
    if len(vals) > 1:
        raise ValueError(f"物品名 {name!r} 有多个不同译法, 不能自动拼接: {vals}")
    return vals[0] if vals else None


def autofill(eid: str, text: str, by_text: dict[str, str],
             index: dict[str, list[str]]) -> str | None:
    m = ITEM_TIP_RE.match(text) if ITEM_TIP_ID_RE.fullmatch(eid) else None
    if m is not None:
        name = m.group("name") + "</c>"
        zh = by_text.get(name)
        if zh is not None:
            if not zh.endswith("</c>"):
                raise ValueError(
                    f"{eid}: 物品名译文不以 </c> 结尾, 无法拼 tip: "
                    f"{name!r} -> {zh!r}")
            return zh[:-4] + f" ({RARITY_ZH[m.group('rarity')]})</c>"
    if PURCHASE_ID_RE.fullmatch(eid):
        if PURCHASE_NAME_RE.match(text):
            return _pick(index.get(strip(text), ()), text)
        m = PURCHASE_BUY_RE.match(text)
        if m:
            zh = _pick(index.get(strip(m.group("name")), ()), text)
            return None if zh is None else f"购买 {zh}"
        m = PURCHASE_COUNT_RE.match(text)
        if m:
            zh = _pick(index.get(strip(m.group("name")), ()), text, stripped=True)
            return None if zh is None else f"购买 {zh} x{m.group('count')}"
        m = PURCHASE_COLORED_RE.match(text)
        if m:
            zh = _pick(index.get(strip(m.group("name")), ()), text, stripped=True)
            return None if zh is None else f"购买 {m.group('color')}{zh}</c>"
    m = AUTOCAST_TIP_RE.search(eid)
    if m is not None and int(m.group(1)) in AUTOCAST_SUFFIX:
        suffix = f" - <c:ffffcc00>{AUTOCAST_SUFFIX[int(m.group(1))]}"
        if text.endswith(suffix):
            zh = by_text.get(text[:-len(suffix)])
            if zh is not None:
                return zh + suffix
    return None
