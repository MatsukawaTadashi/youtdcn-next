import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from loguru import logger

from youtdcn2.parse.parse_map import War3Map
from youtdcn2.translate.core.convert.prepare import expand_entry
from youtdcn2.translate.core.model import Entry, Translation
from youtdcn2.translate.core.po.io import load_po, save_po
from youtdcn2.translate.core.writeback.plan import MAX_ERRORS, error_text
from youtdcn2.translate.pipeline.extract_entries import locate_entries
from youtdcn2.translate.pipeline.write_map import check_map, write_map
from variant_patch.match import BaseIndex, index_base, is_filled, match_entry, short
from variant_patch.model import Issue, PatchReport, Resolved, VariantStats, VariantWrite

AUTO = ("text", "scope")
MANUAL = ("conflict", "missing")
MAKE_MAP = Path(__file__).resolve().parents[2] / "mpqmaster" / "make_map.py"


def variant_dirs(maps_root: Path) -> list[Path]:
    dirs = sorted(p for p in maps_root.iterdir() if p.is_dir())
    if not dirs:
        raise ValueError(f"文件夹下没有子文件夹: {maps_root}")
    return dirs


def resolve_map(map_dir: Path, index: BaseIndex) -> list[Resolved]:
    resolved: list[Resolved] = []
    for e in locate_entries(War3Map(map_dir)).entries:
        for x in expand_entry(Entry(id=e.id, text=e.text)):
            resolved.append(Resolved(entry=x, match=match_entry(x, index)))
    return resolved


def patch_id(map_name: str, eid: str) -> str:
    return f"{map_name}/{eid}"


def split_patch_id(pid: str) -> tuple[str, str]:
    name, sep, eid = pid.partition("/")
    if not name or not sep or not eid:
        raise ValueError(f"补丁条目的 id 缺少地图名前缀: {pid!r}")
    return name, eid


def build_patch(maps_root: Path, base_po_path: Path, out_patch_po_path: Path) -> PatchReport:
    index = index_base(load_po(base_po_path))
    rows: dict[str, Translation] = {}
    issues: dict[str, dict[str, Issue]] = {"conflict": {}, "missing": {}}
    stats: list[VariantStats] = []
    for map_dir in variant_dirs(maps_root):
        name = map_dir.name
        resolved = resolve_map(map_dir, index)
        states = Counter(r.match.state for r in resolved)
        for r in resolved:
            if r.match.state in MANUAL:
                pid = patch_id(name, r.entry.id)
                rows[pid] = Translation(msgid=r.entry.text, msgstr=r.match.msgstr, msgctxt=pid,
                                        note=r.match.note)
                issues[r.match.state][pid] = Issue(id=pid, msgid=r.entry.text,
                                                    msgstr=r.match.msgstr, note=r.match.note)
        stats.append(VariantStats(name=name, entries=len(resolved), states=dict(states)))
        logger.info(f"patch: {name}: 条目 {len(resolved)}, 原始 po 直接覆盖 {states['exact']}, "
                    f"自动匹配 {sum(states[s] for s in AUTO)}, "
                    f"冲突 {states['conflict']}, 未译 {states['missing']}")
    out = sorted(rows.values(), key=lambda t: t.msgctxt)
    save_po(out_patch_po_path, out)
    report = PatchReport(variants=stats, rows=len(out),
                         conflicts=list(issues["conflict"].values()),
                         missing=list(issues["missing"].values()))
    logger.info(f"patch: {len(stats)} 张地图, 补丁 {len(out)} 条 "
                f"(冲突 {len(report.conflicts)}, 未译 {len(report.missing)}), "
                f"已写出 {out_patch_po_path}")
    if report.conflicts:
        logger.warning(error_text("patch: 译文冲突, 待人工选择", [
            f"{c.id}: {c.msgid!r} -> " + " | ".join(
                short(m) for m in dict.fromkeys(
                    t.msgstr for t in index.by_text.get(c.msgid, []) if is_filled(t.msgstr)))
            for c in report.conflicts]))
    if report.missing:
        logger.warning(error_text("patch: 未译条目",
                                  [f"{i.id}: {i.msgid!r}" for i in report.missing]))
    return report


def patch_rows(patch: list[Translation], map_name: str) -> dict[str, Translation]:
    rows: dict[str, Translation] = {}
    for t in patch:
        name, eid = split_patch_id(t.msgctxt)
        if name == map_name:
            if eid in rows:
                raise ValueError(f"补丁里 {map_name} 的条目重复: {eid}")
            rows[eid] = t.model_copy(update={"msgctxt": eid})
    return rows


def merge_translations(base: list[Translation], extra: list[Translation]) -> list[Translation]:
    ids = [t.msgctxt for t in extra]
    if not all(ids) or len(set(ids)) != len(ids):
        raise ValueError(f"合并条目的 id 为空或重复: {sorted(i or '' for i in ids)[:10]}")
    override = set(ids)
    return sorted([t for t in base if t.msgctxt not in override] + extra,
                  key=lambda t: (t.msgctxt, t.msgid))


def origin_w3x(map_dir: Path) -> Path:
    return map_dir.parent / (map_dir.name + ".w3x")


def pack_w3x(map_dir: Path, out_dir: Path) -> Path:
    origin = origin_w3x(map_dir)
    output = out_dir.parent / (out_dir.name + ".w3x")
    if not MAKE_MAP.is_file():
        raise FileNotFoundError(f"找不到打包脚本: {MAKE_MAP}")
    if not origin.is_file():
        raise FileNotFoundError(f"找不到原始地图: {origin}")
    result = subprocess.run([sys.executable, str(MAKE_MAP), str(origin), str(out_dir), str(output)],
                            check=False)
    if result.returncode != 0:
        raise RuntimeError(f"打包失败: {output}")
    return output


def write_variants(maps_root: Path, out_root: Path, base_po_path: Path, patch_po_path: Path,
                   suffix: str = "", w3x: bool = False) -> list[VariantWrite]:
    dirs = variant_dirs(maps_root)
    out_dirs = [out_root / (d.name + suffix) for d in dirs]
    for out_dir in out_dirs:
        if out_dir.exists():
            raise FileExistsError(f"输出目录已存在: {out_dir}")
    if w3x and not MAKE_MAP.is_file():
        raise FileNotFoundError(f"找不到打包脚本: {MAKE_MAP}")
    if w3x:
        missing = [str(origin_w3x(d)) for d in dirs if not origin_w3x(d).is_file()]
        if missing:
            raise FileNotFoundError(f"找不到原始地图: {missing}")
    base_rows = load_po(base_po_path)
    index = index_base(base_rows)
    patch = load_po(patch_po_path)
    results: list[VariantWrite] = []
    with tempfile.TemporaryDirectory() as tmp:
        for map_dir, out_dir in zip(dirs, out_dirs, strict=True):
            name = map_dir.name
            manual = patch_rows(patch, name)
            extra: list[Translation] = []
            errors: list[str] = []
            used: set[str] = set()
            for r in resolve_map(map_dir, index):
                x, m = r.entry, r.match
                if m.state in AUTO:
                    extra.append(Translation(msgid=x.text, msgstr=m.msgstr, msgctxt=x.id,
                                             note=m.note))
                elif m.state in MANUAL:
                    t = manual.get(x.id)
                    if t is None:
                        errors.append(f"{x.id}: 补丁缺少这一条")
                        continue
                    used.add(x.id)
                    if t.msgid != x.text:
                        errors.append(f"{x.id}: 补丁原文与地图不符: {t.msgid!r} != {x.text!r}")
                    elif not is_filled(t.msgstr):
                        errors.append(f"{x.id}: 补丁尚未修订: {short(t.msgstr) or '未译'}")
            if errors:
                raise ValueError(error_text(f"{name}: 无法回写", errors))
            unused = sorted(set(manual) - used)
            if unused:
                logger.warning(f"{name}: 补丁里有 {len(unused)} 条在地图中已不需要: "
                               f"{unused[:MAX_ERRORS]}")
            merged_po_path = Path(tmp) / f"{name}.merged.po"
            save_po(merged_po_path, merge_translations(base_rows, extra + [manual[i] for i in sorted(used)]))
            shutil.copytree(map_dir, out_dir)
            report = write_map(out_dir, merged_po_path)
            check_map(map_dir, out_dir, merged_po_path)
            packed = pack_w3x(map_dir, out_dir) if w3x else None
            logger.info(f"variant: {name}: 自动匹配 {len(extra)} 条, 补丁 {len(used)} 条, "
                        f"输出 {out_dir}" + (f", 打包 {packed}" if packed else ""))
            results.append(VariantWrite(name=name, out_dir=out_dir, w3x=packed, report=report))
    return results
