from typing import Callable, Literal

import polib
from pydantic import BaseModel, ConfigDict

Severity = Literal["error", "warning", "info"]


class Finding(BaseModel):
    msgctxt: str
    message: str
    fixable: bool = False


class Issue(BaseModel):
    code: str
    severity: Severity
    msgctxt: str
    message: str
    fixable: bool


class Rule(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    code: str
    severity: Severity
    check: Callable[[polib.POFile], list[Finding]]
    fix: Callable[[polib.POFile], list[Finding]] | None = None


class FixResult(BaseModel):
    fixed: list[Issue]
    remaining: list[Issue]