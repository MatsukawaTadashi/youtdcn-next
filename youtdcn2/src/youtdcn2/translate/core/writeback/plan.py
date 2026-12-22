from collections import Counter, defaultdict
from pathlib import Path

from ....parse.ini_utils import IniSection
from ....parse.parse_map import War3Map
from ....parse.w3i import W3I
from ....parse.w3q import W3Q
from ....strings.unit.objects import is_quoted
from ..model import JassLoc, LocatedEntry, SkinLoc, UnitsLoc, W3iLoc, W3qLoc
from ..po.lookup import Corpus
from .model import Edit, FilePlan, Resolved, WriteReport
from .resolve import resolve_entry
from .splice import splice
from .text import TextFile, check_jass, check_value, jass_edits, value_edit

STATES = ("ok", "same", "todo", "missing")
MAX_ERRORS = 50


def error_text(title: str, errors: list[str]) -> str:
    shown = errors[:MAX_ERRORS]
    more = len(errors) - len(shown)
    return "\n".join([f"{title} {len(errors)} 条:"] + shown
                     + ([f"... 其余 {more} 条省略"] if more > 0 else []))


def _check_roundtrip(obj: W3I | W3Q) -> None:
    if obj.rebuild() != obj.data:
        raise ValueError(f"{obj.path}: 未修改时重建结果与原文件不一致")


class MapPlanner:
    def __init__(self, m: War3Map):
        self.m = m
        self.texts: dict[Path, TextFile] = {}
        self.edits: dict[Path, list[Edit]] = defaultdict(list)
        self.w3i: dict[str, str] = {}
        self.w3q: dict[tuple[int, int], str] = {}
        self.spots: dict[tuple, tuple[str, str]] = {}
        self.counts: Counter = Counter()
        self.written: Counter = Counter()

    def text(self, path: Path) -> TextFile:
        if path not in self.texts:
            self.texts[path] = TextFile(path=path, data=path.read_bytes())
        return self.texts[path]

    def add(self, e: LocatedEntry, corpus: Corpus) -> None:
        self._plan(e, resolve_entry(e, corpus))

    def _plan(self, e: LocatedEntry, got: Resolved) -> None:
        self.counts[got.state] += 1
        if got.state == "same":
            return
        if got.state != "ok":
            raise ValueError(f"{e.id}: 无法回写, 状态 {got.state}")
        loc = e.loc
        spot = loc.target()
        prev = self.spots.get(spot)
        if prev is not None:
            if prev[1] != got.text:
                raise ValueError(f"{e.id}: 与 {prev[0]} 指向同一位置但译文不同: "
                                 f"{got.text!r} != {prev[1]!r}")
            return
        self.spots[spot] = (e.id, got.text)
        if isinstance(loc, JassLoc):
            self._jass(e.id, loc, got.text)
        elif isinstance(loc, UnitsLoc):
            self._units(e.id, loc, got.text)
        elif isinstance(loc, SkinLoc):
            self._skin(e.id, loc, got.text)
        elif isinstance(loc, W3iLoc):
            self._w3i(e.id, loc, got.text)
        elif isinstance(loc, W3qLoc):
            self._w3q(e.id, loc, got.text)
        else:
            raise ValueError(f"{e.id}: 未知的位置类型 {type(loc).__name__}")
        self.written[loc.source] += 1

    def _jass(self, eid: str, loc: JassLoc, text: str) -> None:
        jf = self.m.jf
        check_jass(eid, text)
        self.texts.setdefault(jf.path, TextFile(path=jf.path, data=jf.src))
        self.edits[jf.path].extend(jass_edits(eid, loc, jf.src, text))

    def _units(self, eid: str, loc: UnitsLoc, text: str) -> None:
        unit = self.m.unit_text.unit_collection.get(loc.unit)
        if unit is None or unit.string_text is None or unit.string_file.name != loc.file:
            raise ValueError(f"{eid}: 对象 {loc.unit} 不在 {loc.file} 中")
        section = unit.string_text
        if loc.key not in section.attr_dict:
            raise ValueError(f"{eid}: {loc.file} 的 [{loc.unit}] 没有属性 {loc.key}")
        tf = self.text(self.m.unit_text.path / loc.file)
        check_value(eid, text)
        self._units_value(tf, eid, section, loc.key, text)
        mirror = {"Description": "Ubertip", "Ubertip": "Description"}.get(loc.key)
        if mirror is not None and mirror in section.attr_dict \
                and section.attr_dict[mirror][1] == section.attr_dict[loc.key][1]:
            self._units_value(tf, f"{eid}/{mirror}", section, mirror, text)

    def _units_value(self, tf: TextFile, eid: str, section: IniSection, key: str,
                     text: str) -> None:
        raw = section.attr_dict[key][1]
        new = f'"{text}"' if is_quoted(raw) else text
        self.edits[tf.path].append(
            value_edit(tf, eid, section.line_of[key], key, raw, new))

    def _skin(self, eid: str, loc: SkinLoc, text: str) -> None:
        if self.m.skin is None:
            raise ValueError(f"{eid}: 地图没有 war3mapSkin.txt")
        section = self.m.skin.section_dict.get(loc.section)
        if section is None or loc.key not in section.attr_dict:
            raise ValueError(f"{eid}: war3mapSkin.txt 的 [{loc.section}] 没有属性 {loc.key}")
        raw = section.attr_dict[loc.key][1]
        tf = self.text(self.m.skin.path)
        check_value(eid, text)
        self.edits[tf.path].append(
            value_edit(tf, eid, section.line_of[loc.key], loc.key, raw, text))

    def _w3i(self, eid: str, loc: W3iLoc, text: str) -> None:
        if self.m.w3i is None:
            raise ValueError(f"{eid}: 地图没有 war3map.w3i")
        check_value(eid, text)
        self.w3i[loc.key] = text

    def _w3q(self, eid: str, loc: W3qLoc, text: str) -> None:
        if self.m.w3q is None:
            raise ValueError(f"{eid}: 地图没有 war3map.w3q")
        check_value(eid, text)
        self.w3q[(loc.object, loc.mod)] = text

    def files(self) -> list[FilePlan]:
        out: list[FilePlan] = []
        for path in sorted(self.edits):
            edits = self.edits[path]
            tf = self.text(path)
            out.append(FilePlan(path=path, before=tf.data,
                                after=splice(tf.data, edits, str(path)),
                                count=len(edits)))
        if self.w3i:
            w = self.m.w3i
            _check_roundtrip(w)
            for key, text in self.w3i.items():
                w.set_text(key, text)
            out.append(FilePlan(path=w.path, before=w.data, after=w.rebuild(),
                                count=len(self.w3i)))
        if self.w3q:
            q = self.m.w3q
            _check_roundtrip(q)
            for (oi, mi), text in self.w3q.items():
                mod = q.objects[oi].mods[mi]
                if mod.vtype != 3:
                    raise ValueError(f"{q.path}: {mod.mod_id} 不是字符串类型")
                mod.value = text
            out.append(FilePlan(path=q.path, before=q.data, after=q.rebuild(),
                                count=len(self.w3q)))
        return out

    def report(self, files: list[FilePlan]) -> WriteReport:
        return WriteReport(
            entries=sum(self.counts[s] for s in STATES),
            written=self.counts["ok"], same=self.counts["same"],
            todo=self.counts["todo"], missing=self.counts["missing"],
            by_source=dict(sorted(self.written.items())),
            files={str(f.path.relative_to(self.m.path)): f.count for f in files})
