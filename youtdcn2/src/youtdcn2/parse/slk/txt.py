import os
import re
from pathlib import Path

from loguru import logger

from ..ini_utils import IniSection, numbered_lines, read_text

STRINGS_SUFFIX = "Strings.txt"
FUNC_SUFFIX = "Func.txt"


class UnitTextFile:
    def __init__(self, path):
        self.path = Path(path)
        self.name = self.path.name
        self.unit_dict = {}
        self.unit_list = []
        text, self.encoding = read_text(self.path)
        logger.info(f"处理 {self.path} [{self.encoding}]")
        lines = numbered_lines(text)
        ids = [i for i, (_, ln) in enumerate(lines) if re.match(r"^\[\w{4}\]$", ln)]
        ids.append(len(lines))
        for i in range(len(ids) - 1):
            uid = lines[ids[i]][1][1:-1]
            unit = IniSection(uid, lines[ids[i] + 1:ids[i + 1]])
            if uid in self.unit_dict:
                logger.warning(f"{uid} 在 {self.path} 中重复出现")
                self.unit_dict[uid].absorb(unit)
            else:
                self.unit_dict[uid] = unit
            self.unit_list.append(unit)

    def write_back(self):
        out = "".join(u.to_string() for u in self.unit_list)
        self.path.write_bytes(out.replace("\n", "\r\n")
                              .encode("utf-8", "surrogateescape"))


class Unit:
    def __init__(self, uid, string_file: UnitTextFile | None,
                 func_file: UnitTextFile | None):
        self.id = uid
        self.string_text = string_file.unit_dict.get(uid) if string_file else None
        self.func_text = func_file.unit_dict.get(uid) if func_file else None
        self.string_file = string_file if self.string_text else None


class UnitTextCollection:
    def __init__(self, units_dir):
        self.path = units_dir
        self.unit_text_file_collection = {}
        for fname in sorted(os.listdir(units_dir)):
            full = units_dir / fname
            if not full.is_file():
                continue
            if fname.endswith(STRINGS_SUFFIX) or fname.endswith(FUNC_SUFFIX):
                prefix = fname[:-len(STRINGS_SUFFIX)] if fname.endswith(STRINGS_SUFFIX) \
                    else fname[:-len(FUNC_SUFFIX)]
                self.unit_text_file_collection.setdefault(prefix, []).append(
                    UnitTextFile(full))
        for prefix, files in self.unit_text_file_collection.items():
            if len(files) != 2:
                logger.warning(f"前缀 {prefix} 应有 Strings+Func 两个文件, "
                               f"实际 {len(files)} 个")

        id2string, id2func = {}, {}
        for prefix, files in self.unit_text_file_collection.items():
            string_file = next((f for f in files if f.path.name.endswith(STRINGS_SUFFIX)), None)
            func_file = next((f for f in files if f.path.name.endswith(FUNC_SUFFIX)), None)
            for uid in (string_file.unit_dict if string_file else ()):
                if uid in id2string:
                    logger.warning(f"{uid} 在多个文件出现")
                else:
                    id2string[uid] = string_file
            for uid in (func_file.unit_dict if func_file else ()):
                if uid in id2func:
                    logger.warning(f"{uid} 在多个文件出现")
                else:
                    id2func[uid] = func_file
        self.unit_collection = {}
        for uid in sorted(set(id2string) | set(id2func)):
            self.unit_collection[uid] = Unit(uid, id2string.get(uid), id2func.get(uid))
