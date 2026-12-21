import struct
from pathlib import Path

HEAD_KEYS = ["map_name", "map_author", "map_description"]


class W3I:
    def __init__(self, path):
        self.path = Path(path)
        self.data = self.path.read_bytes()
        self._segments = []
        self._offsets = {}
        self._off = 0
        self.version = self._int()
        self.saves = self._int()
        self.editor_version = self._int()
        self._segments.append(("raw", 0, self._off))
        for key in HEAD_KEYS:
            setattr(self, key, self._str(key))
        self._tail = (self._off, len(self.data))

    def _int(self):
        value = struct.unpack_from("<i", self.data, self._off)[0]
        self._off += 4
        return value

    def _str(self, key):
        start = self._off
        end = self.data.index(b"\x00", start)
        self._offsets[key] = (start, end)
        self._segments.append(("str", key))
        self._off = end + 1
        return self.data[start:end].decode("utf-8", "surrogateescape")

    def rebuild(self) -> bytes:
        out = bytearray()
        for seg in self._segments:
            if seg[0] == "raw":
                out += self.data[seg[1]:seg[2]]
            else:
                out += self.get_text(seg[1]).encode("utf-8", "surrogateescape") + b"\x00"
        out += self.data[self._tail[0]:self._tail[1]]
        return bytes(out)

    def get_text(self, key: str) -> str:
        if key in HEAD_KEYS:
            return getattr(self, key, "")
        raise KeyError(key)

    def set_text(self, key: str, value: str):
        if key in HEAD_KEYS:
            setattr(self, key, value)
        else:
            raise KeyError(key)
