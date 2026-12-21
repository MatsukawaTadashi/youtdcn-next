import re
import string

from ..model import Entry
from .color import COLOR_RE
from .raw import MARKER_RE

MARKUP = re.compile(r"\|[rRnN]|\|c[0-9A-Fa-f]{8}")
_PUNCT = set(string.punctuation)


def _visible(text: str) -> str:
    return MARKER_RE.sub("", COLOR_RE.sub("", MARKUP.sub("", text)))


def skip_reason(text: str) -> str | None:
    plain = _visible(text)
    if plain == "":
        return "空串"
    if len(text) == 1:
        if text.isascii() and text.isalpha():
            return "单字母"
        if plain in _PUNCT:
            return "单标点"
    return None


def filter_entries(entries: list[Entry]) -> list[Entry]:
    return [e for e in entries if skip_reason(e.text) is None]
