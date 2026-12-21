from pathlib import Path
from typing import Literal

from pydantic import BaseModel


class Edit(BaseModel):
    id: str
    start: int
    end: int
    old: bytes
    new: bytes


class FilePlan(BaseModel):
    path: Path
    before: bytes
    after: bytes
    count: int


class Resolved(BaseModel):
    state: Literal["missing", "todo", "same", "ok"]
    text: str | None = None


class WriteReport(BaseModel):
    entries: int
    written: int
    same: int
    todo: int
    missing: int
    by_source: dict[str, int]
    files: dict[str, int]
