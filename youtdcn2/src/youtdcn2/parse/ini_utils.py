from pathlib import Path

from loguru import logger


def decode_text(data: bytes) -> tuple:
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig", "surrogateescape"), "utf-8-sig"
    return data.decode("utf-8", "surrogateescape"), "utf-8"


def read_text(path) -> tuple:
    return decode_text(Path(path).read_bytes())


def numbered_lines(text) -> list:
    return [(i, ln.strip()) for i, ln in enumerate(text.splitlines(), 1) if ln.strip()]


class IniSection:
    def __init__(self, uid, lines):
        self.id = uid
        self.attr_dict = {}
        self.attr_list = []
        self.line_of = {}
        for lineno, line in lines:
            if line.startswith("//") or line.startswith("##"):
                continue
            if "=" in line:
                key, val = line.split("=", 1)
                if key in self.attr_dict:
                    logger.warning(f"属性重复 {uid}: {line}")
                else:
                    pair = [key, val]
                    self.attr_dict[key] = pair
                    self.attr_list.append(pair)
                    self.line_of[key] = lineno
            elif self.attr_list:
                self.attr_list[-1][1] += "\n" + line
            else:
                logger.warning(f"非法属性行 {uid}: {line}")

    def absorb(self, other: "IniSection"):
        for key, pair in other.attr_list:
            if key not in self.attr_dict:
                self.attr_dict[key] = pair
                self.line_of[key] = other.line_of[key]

    def to_string(self) -> str:
        res = [f"[{self.id}]\n"]
        res.extend(f"{k}={v}\n" for k, v in self.attr_list)
        return "".join(res)


class IniFile:
    def __init__(self, path):
        self.path = Path(path)
        self.section_dict = {}
        self.section_list = []
        text, self.encoding = read_text(self.path)
        self.name = self.path.name
        logger.info(f"处理 {self.path} [{self.encoding}]")
        lines = numbered_lines(text)
        starts = [i for i, (_, ln) in enumerate(lines)
                  if ln.startswith("[") and ln.endswith("]")]
        starts.append(len(lines))
        if starts[0] != 0:
            logger.warning(f"{self.path} 首个 [Section] 前有游离行")
        for i in range(len(starts) - 1):
            name = lines[starts[i]][1][1:-1]
            section = IniSection(name, lines[starts[i] + 1:starts[i + 1]])
            if name in self.section_dict:
                logger.warning(f"[{name}] 在 {self.path} 中重复出现")
                self.section_dict[name].absorb(section)
            else:
                self.section_dict[name] = section
            self.section_list.append(section)

    def entries(self) -> list:
        out = []
        for section in self.section_list:
            for pair in section.attr_list:
                if pair[1].strip():
                    out.append({"section": section.id, "key": pair[0],
                                "text": pair[1]})
        return out

    def get_text(self, section: str, key: str) -> str:
        return self.section_dict[section].attr_dict[key][1]

    def set_text(self, section: str, key: str, value: str):
        self.section_dict[section].attr_dict[key][1] = value

    def rebuild(self) -> bytes:
        out = "".join(u.to_string() for u in self.section_list)
        return out.replace("\n", "\r\n").encode("utf-8", "surrogateescape")
