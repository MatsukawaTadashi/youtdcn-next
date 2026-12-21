from pydantic import BaseModel, Field


class ObjectNode(BaseModel):
    id: str
    file: str
    fields: dict[str, str] = Field(default_factory=dict)


class UnitEntry(BaseModel):
    file: str
    fields: dict[str, str] = Field(default_factory=dict)
    abilities: list[ObjectNode] = Field(default_factory=list)
    buffs: list[ObjectNode] = Field(default_factory=list)
    autocasts: list[ObjectNode] = Field(default_factory=list)


class CategoryGroup(BaseModel):
    category: str
    units: dict[str, UnitEntry]


class TowerEntry(BaseModel):
    unit: ObjectNode
    item: ObjectNode | None = None
    abilities: list[ObjectNode] = Field(default_factory=list)
    autocasts: list[ObjectNode] = Field(default_factory=list)
    buffs: list[ObjectNode] = Field(default_factory=list)


class TowerFamily(BaseModel):
    towers: dict[str, TowerEntry]


class UnitsDoc(BaseModel):
    categories: list[CategoryGroup]
    tower_families: dict[str, TowerFamily]
