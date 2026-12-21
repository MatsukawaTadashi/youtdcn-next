from .model import Edit


def splice(data: bytes, edits: list[Edit], what: str) -> bytes:
    out = bytearray()
    last = 0
    for e in sorted(edits, key=lambda x: x.start):
        if e.start < last:
            raise ValueError(f"{what}: {e.id} 的区间 {e.start}:{e.end} 与前一编辑重叠")
        if data[e.start:e.end] != e.old:
            raise ValueError(f"{what}: {e.id} 的原文与预期不符: "
                             f"{data[e.start:e.end]!r} != {e.old!r}")
        out += data[last:e.start]
        out += e.new
        last = e.end
    out += data[last:]
    return bytes(out)
