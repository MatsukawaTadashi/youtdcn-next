import shutil
from datetime import datetime
from pathlib import Path

import polib

from .engine import run_checks, run_fixes
from .model import FixResult, Issue


def check_file(path: str | Path) -> list[Issue]:
    po = polib.pofile(str(Path(path)), wrapwidth=0)
    return run_checks(po)


def fix_file(path: str | Path, backup: bool = True) -> FixResult:
    target = Path(path)
    po = polib.pofile(str(target), wrapwidth=0)
    fixed = run_fixes(po)
    if fixed:
        if backup:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            shutil.copy2(target, target.with_name(f"{target.name}.{stamp}.bak"))
        po.save(str(target))
    return FixResult(fixed=fixed, remaining=run_checks(po))