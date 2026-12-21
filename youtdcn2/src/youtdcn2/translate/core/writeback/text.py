import re
from functools import cached_property
from pathlib import Path

from pydantic import BaseModel

from ....parse.ini_utils import decode_text
from ..model import JassLoc
from .model import Edit

_BAD_CHAR_RE = re.compile(r"[\x00-\x08\x0a-\x1f\x7f\x85\u2028\u2029]")
_ESCAPES = ("\\\\", '\\"', "\\n", "\\r")
_ASSIGN_RE = re.compile(rb"set\s+([A-Za-z_]\w*)\s*=\s*$")
_STRONG = "\n\r。！？!?"
_BOUNDARY = ".：:；;，,、 "
SEGMENT_BYTES = 600
SEGMENT_WINDOW = 100
MAX_LITERAL_BYTES = 900


def _bytes(text: str) -> bytes:
    return text.encode("utf-8", "surrogateescape")


class TextLine(BaseModel):
    body: str
    eol: str
    start: int
    end: int


class TextFile(BaseModel):
    path: Path
    data: bytes

    @cached_property
    def lines(self) -> list[TextLine]:
        text, _ = decode_text(self.data)
        pos = len(self.data) - len(_bytes(text))
        out: list[TextLine] = []
        for line, plain in zip(text.splitlines(keepends=True), text.splitlines(),
                               strict=True):
            out.append(TextLine(body=plain, eol=line[len(plain):], start=pos,
                                end=pos + len(_bytes(plain))))
            pos += len(_bytes(line))
        return out


def check_value(eid: str, text: str) -> None:
    if _BAD_CHAR_RE.search(text) is not None:
        raise ValueError(f"{eid}: 译文只能是单行文本, 不能含换行或控制字符: {text!r}")


def check_jass(eid: str, text: str) -> None:
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\":
            if text[i:i + 2] not in _ESCAPES:
                raise ValueError(f"{eid}: jass 译文含非法转义 {text[i:i + 2]!r}: {text!r}")
            i += 2
        elif c == '"' or c == "\x00":
            raise ValueError(f"{eid}: jass 译文含不能直接写入的字符 {c!r}: {text!r}")
        else:
            i += 1


def _cut(text: str, target: int) -> int:
    for marks in (_STRONG, _BOUNDARY):
        for d in range(SEGMENT_WINDOW + 1):
            for p in (target - d, target + d):
                if 0 < p < len(text) and text[p - 1] in marks:
                    return p
    while text[target - 1] == "\\":
        target += 1
    return target


def _byte_target(text: str, limit: int) -> int:
    total = 0
    for i, ch in enumerate(text):
        n = len(_bytes(ch))
        if total + n > limit:
            return i
        total += n
    return len(text)


def split_chunks(text: str) -> list[str]:
    out: list[str] = []
    while len(_bytes(text)) > SEGMENT_BYTES:
        target = _byte_target(text, SEGMENT_BYTES)
        if target <= 0:
            raise ValueError(f"无法按字节切分字符串: {text[:20]!r}")
        cut = _cut(text, target)
        if len(_bytes(text[:cut])) > MAX_LITERAL_BYTES:
            cut = target
        while cut < len(text) and text[cut - 1] == "\\":
            cut += 1
        if cut >= len(text):
            break
        out.append(text[:cut])
        text = text[cut:]
    out.append(text)
    return out


def _assignment_var(eid: str, src: bytes, start: int, end: int) -> bytes:
    match = _ASSIGN_RE.search(src[max(0, start - 200):start])
    if match is None:
        raise ValueError(f"{eid}: 超长字符串不在 set 变量= 赋值中, 无法自动拆分")
    if src[end:end + 1] not in (b"\r", b"\n", b""):
        raise ValueError(f"{eid}: 超长字符串不是赋值语句的完整右值, 无法自动拆分")
    return match.group(1)


def jass_edits(eid: str, loc: JassLoc, src: bytes, text: str) -> list[Edit]:
    start, end = loc.ranges[0][0], loc.ranges[-1][1]
    if len(_bytes(text)) <= MAX_LITERAL_BYTES:
        new = b'"' + _bytes(text) + b'"'
    else:
        chunks = split_chunks(text)
        var = _assignment_var(eid, src, start, end)
        new = bytearray(b'"' + _bytes(chunks[0]) + b'"')
        for chunk in chunks[1:]:
            new += b"\rset " + var + b"=" + var + b'+'
            new += b'"' + _bytes(chunk) + b'"'
    return [Edit(id=eid, start=start, end=end, old=src[start:end], new=bytes(new))]


def value_edit(tf: TextFile, eid: str, line: int, key: str, raw_old: str,
               new: str) -> Edit:
    parts = raw_old.split("\n")
    if line < 1 or line - 1 + len(parts) > len(tf.lines):
        raise ValueError(f"{eid}: {tf.path.name} 第 {line} 行起不足 {len(parts)} 行")
    lines = tf.lines[line - 1: line - 1 + len(parts)]
    first, last = lines[0], lines[-1]
    kpos = len(first.body) - len(first.body.lstrip())
    if not first.body[kpos:].startswith(key + "="):
        raise ValueError(f"{eid}: {tf.path.name} 第 {line} 行不是 {key}=: {first.body!r}")
    start = first.start + len(_bytes(first.body[:kpos + len(key) + 1]))
    end = last.start + len(_bytes(last.body.rstrip()))
    old = tf.data[start:end]
    expect = parts[0]
    for i, part in enumerate(parts[1:]):
        expect += lines[i].eol + part
    if old.decode("utf-8", "surrogateescape") != expect:
        raise ValueError(f"{eid}: {tf.path.name} 第 {line} 行的值与解析结果不符: "
                         f"{old!r} != {expect!r}")
    return Edit(id=eid, start=start, end=end, old=old, new=_bytes(new))
