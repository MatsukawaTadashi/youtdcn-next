from typing import Annotated, Literal

from pydantic import BaseModel, Field


class Entry(BaseModel):
    id: str
    text: str


class Aligned(BaseModel):
    id: str
    en: str
    zh: str


class Translation(BaseModel):
    msgid: str
    msgstr: str
    msgctxt: str = ""
    note: str = ""


TODO_PREFIX = "[TODO:"


class Fill(BaseModel):
    state: Literal["exact", "text", "scope", "conflict", "missing"]
    msgstr: str = ""
    note: str = ""


class JassLoc(BaseModel):
    source: Literal["jass"]
    func: str
    index: int
    start: int
    end: int
    segments: int
    ranges: list[tuple[int, int]]

    def target(self) -> tuple:
        return (self.source, self.func, self.index)


class W3iLoc(BaseModel):
    source: Literal["w3i"]
    key: str

    def target(self) -> tuple:
        return (self.source, self.key)


class SkinLoc(BaseModel):
    source: Literal["skin"]
    section: str
    key: str

    def target(self) -> tuple:
        return (self.source, self.section, self.key)


class W3qLoc(BaseModel):
    source: Literal["w3q"]
    key: str
    object: int
    mod: int

    def target(self) -> tuple:
        return (self.source, self.object, self.mod)


class UnitsLoc(BaseModel):
    source: Literal["units"]
    file: str
    unit: str
    key: str

    def target(self) -> tuple:
        return (self.source, self.file, self.unit, self.key)


Location = Annotated[JassLoc | W3iLoc | SkinLoc | W3qLoc | UnitsLoc,
                     Field(discriminator="source")]


class LocatedEntry(BaseModel):
    id: str
    raw_id: str
    text: str
    loc: Location


class Extracted(BaseModel):
    entries: list[LocatedEntry]
    role_names: dict[str, str]
    n_filtered: int
