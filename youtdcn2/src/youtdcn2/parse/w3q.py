import struct
from pathlib import Path


class W3Mod:
    def __init__(self, mod_id, vtype, level, pointer, value, value_offset):
        self.mod_id = mod_id
        self.vtype = vtype
        self.level = level
        self.pointer = pointer
        self.value = value
        self.value_offset = value_offset


class W3Object:
    def __init__(self, orig_id, new_id):
        self.orig_id = orig_id
        self.new_id = new_id
        self.mods = []

    @property
    def id(self) -> str:
        return self.new_id if self.new_id.strip("\x00") else self.orig_id


class W3Q:
    def __init__(self, path):
        self.path = Path(path)
        self.data = self.path.read_bytes()
        self._segments = []
        self._off = 0
        self.version = self._int()
        self._segments.append(("raw", 0, self._off))
        self.objects = []
        for _ in range(2):
            self._parse_table()
        self._tail = (self._off, len(self.data))
        if self._off != len(self.data):
            raise ValueError(
                f"{self.path} 尾部 {len(self.data) - self._off} 字节未消费")

    def _int(self):
        value = struct.unpack_from("<i", self.data, self._off)[0]
        self._off += 4
        return value

    def _c4(self) -> str:
        value = self.data[self._off:self._off + 4].decode("latin1")
        self._off += 4
        return value

    def _parse_table(self):
        count_start = self._off
        count = self._int()
        self._segments.append(("raw", count_start, self._off))
        for _ in range(count):
            obj = W3Object(self._c4(), self._c4())
            self._segments.append(("raw", self._off - 8, self._off))
            obj_idx = len(self.objects)
            self.objects.append(obj)
            mod_count_start = self._off
            mod_count = self._int()
            self._segments.append(("raw", mod_count_start, self._off))
            for _ in range(mod_count):
                mod_id = self._c4()
                vtype = self._int()
                level = self._int()
                pointer = self._int()
                self._segments.append(("raw", self._off - 16, self._off))
                value_offset = self._off
                if vtype == 3:
                    end = self.data.index(b"\x00", self._off)
                    value = self.data[self._off:end].decode("utf-8", "surrogateescape")
                    self._segments.append(("str", obj_idx, len(obj.mods)))
                    self._off = end + 1
                elif vtype in (0, 4):
                    value = self._int()
                    self._segments.append(("raw", value_offset, self._off))
                elif vtype in (1, 2):
                    value = struct.unpack_from("<f", self.data, self._off)[0]
                    self._off += 4
                    self._segments.append(("raw", value_offset, self._off))
                elif vtype == 5:
                    value = self._c4()
                    self._segments.append(("raw", value_offset, self._off))
                else:
                    raise ValueError(
                        f"{self.path}: 未知值类型 {vtype} (mod {mod_id} @ {value_offset})")
                self._check_end(obj, mod_id)
                obj.mods.append(W3Mod(mod_id, vtype, level, pointer, value, value_offset))

    def _check_end(self, obj: W3Object, mod_id: str):
        end = self.data[self._off:self._off + 4]
        self._off += 4
        self._segments.append(("raw", self._off - 4, self._off))
        if end not in (b"\x00\x00\x00\x00",
                       obj.orig_id.encode("latin1"), obj.new_id.encode("latin1")):
            raise ValueError(f"{self.path} 修改 {obj.id}/{mod_id} 的结束标记异常: "
                             f"{end.hex()}")

    def rebuild(self) -> bytes:
        out = bytearray()
        for seg in self._segments:
            if seg[0] == "raw":
                out += self.data[seg[1]:seg[2]]
            else:
                _, oi, mi = seg
                out += self.objects[oi].mods[mi].value.encode(
                    "utf-8", "surrogateescape") + b"\x00"
        out += self.data[self._tail[0]:self._tail[1]]
        return bytes(out)
