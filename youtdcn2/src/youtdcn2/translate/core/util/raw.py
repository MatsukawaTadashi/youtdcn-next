import re

SURROGATE_RE = re.compile("[\udc80-\udcff]+")
MARKER_RE = re.compile(r"<u:([0-9A-Fa-f]+)>")


def escape(text: str) -> str:
    if not SURROGATE_RE.search(text):
        return text
    if MARKER_RE.search(text):
        raise ValueError(f"文本已含 <u:HEX> 标记, 无法安全转义: {text!r}")
    return SURROGATE_RE.sub(
        lambda m: "<u:" + m.group().encode("utf-8", "surrogateescape").hex().upper() + ">",
        text)


def unescape(text: str) -> str:
    return MARKER_RE.sub(
        lambda m: bytes.fromhex(m.group(1)).decode("utf-8", "surrogateescape"), text)
