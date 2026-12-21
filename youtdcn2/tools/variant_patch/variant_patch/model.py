from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from youtdcn2.translate.core.model import Entry
from youtdcn2.translate.core.writeback.model import WriteReport

PatchState = Literal["base", "text", "scope", "conflict", "missing"]


class Match(BaseModel):
    state: PatchState
    msgstr: str = ""
    note: str = ""


class Resolved(BaseModel):
    entry: Entry
    match: Match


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
