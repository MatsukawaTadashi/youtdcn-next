import re

_ENCODE_COLOR = re.compile(r"\|c([0-9A-Fa-f]{8})")
_ENCODE_RESET = re.compile(r"\|r")
_DECODE_COLOR = re.compile(r"<c:([0-9A-Fa-f]{8})>")
_DECODE_RESET = re.compile(r"</c>")
COLOR_RE = re.compile(r"<c:[0-9A-Fa-f]{8}>|</c>")
RAW_COLOR_RE = re.compile(r"\|c[0-9A-Fa-f]{8}|\|r")


def encode(text: str) -> str:
    return _ENCODE_COLOR.sub(r"<c:\1>", _ENCODE_RESET.sub("</c>", text))


def decode(text: str) -> str:
    return _DECODE_RESET.sub("|r", _DECODE_COLOR.sub(r"|c\1", text))


def strip(text: str) -> str:
    return COLOR_RE.sub("", text)
