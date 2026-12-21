import os


class SlkTable:
    def __init__(self, path):
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = [x.strip() for x in f if x.strip()]
        self.res = {}
        x = y = 0
        for line in lines[2:]:
            for val in line.split(";"):
                if val.startswith("X"):
                    x = int(val[1:])
                elif val.startswith("Y"):
                    y = int(val[1:])
                elif val.startswith("K"):
                    v = val[1:]
                    if v.startswith('"') and v.endswith('"'):
                        v = v[1:-1]
                    self.res.setdefault(y, {})[x] = v

    def get(self, row: int, col: int) -> str | None:
        return self.res.get(row, {}).get(col)


class SlkCollection:
    def __init__(self, units_dir):
        self.path = units_dir
        self._paths = {}
        self._tables = {}
        for fname in sorted(os.listdir(units_dir)):
            full = units_dir / fname
            if full.is_file() and fname.lower().endswith(".slk"):
                self._paths[fname[:-4].lower()] = full

    def __contains__(self, name: str) -> bool:
        return name.lower() in self._paths

    def __getitem__(self, name: str) -> SlkTable:
        key = name.lower()
        if key not in self._tables:
            self._tables[key] = SlkTable(self._paths[key])
        return self._tables[key]

    def get(self, name: str) -> SlkTable | None:
        return self[name] if name in self else None

    def names(self) -> list[str]:
        return list(self._paths)
