from pathlib import Path

from loguru import logger

from .ini_utils import IniFile
from .jass import JassFile
from .slk.slk import SlkCollection
from .slk.txt import UnitTextCollection
from .w3i import W3I
from .w3q import W3Q

UNITS_DIR = "Units/"


class War3Map:
    def __init__(self, root_path):
        self.path = Path(root_path)
        logger.info(f"读取地图: {self.path}")
        self.jf: JassFile = JassFile.parse(_find_jass(self.path))

        self.w3i = None
        self.w3q = None
        self.skin = None
        for attr, rel, cls in (("w3i", "war3map.w3i", W3I),
                               ("w3q", "war3map.w3q", W3Q),
                               ("skin", "war3mapSkin.txt", IniFile)):
            meta_path = self.path / rel
            if meta_path.exists():
                setattr(self, attr, cls(meta_path))

        units_dir = self.path / UNITS_DIR
        self.slk = SlkCollection(units_dir)
        self.unit_text = UnitTextCollection(units_dir)


def _find_jass(path: Path) -> Path | None:
    if not path.is_dir():
        return None
    for entry in path.iterdir():
        if entry.name.lower() == "scripts" and entry.is_dir():
            for f in entry.iterdir():
                if f.name.lower() == "war3map.j" and f.is_file():
                    return f
    return None
