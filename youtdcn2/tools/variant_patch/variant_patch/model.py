from pathlib import Path

from pydantic import BaseModel

from youtdcn2.translate.core.model import Entry, Fill
from youtdcn2.translate.core.writeback.model import WriteReport


class Resolved(BaseModel):
    entry: Entry
    match: Fill


class Issue(BaseModel):
    id: str
    msgid: str
    msgstr: str = ""
    note: str = ""


class VariantStats(BaseModel):
    name: str
    entries: int
    states: dict[str, int]


class PatchReport(BaseModel):
    variants: list[VariantStats]
    rows: int
    conflicts: list[Issue]
    missing: list[Issue]


class VariantWrite(BaseModel):
    name: str
    out_dir: Path
    w3x: Path | None = None
    report: WriteReport
