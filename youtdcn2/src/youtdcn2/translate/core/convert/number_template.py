import re
from collections import Counter
from string import Formatter

from pydantic import BaseModel

from ..util.color import COLOR_RE
from ..util.raw import MARKER_RE

NUM_RE = re.compile(r"\d+(?:\.\d+)?%?|\.\d+%?")
FORMATTER = Formatter()


class NumberMismatch(Exception):
    pass


class InferResult(BaseModel):
    msgid: str
    msgstr: str | None = None
    reason: str | None = None


def _blank(m: re.Match[str]) -> str:
    return " " * len(m.group(0))


def placeholder_indices(template: str) -> set[int]:
    return {int(name) for _, name, _, _ in FORMATTER.parse(template) if name is not None}


def number_matches(text: str) -> list[re.Match[str]]:
    masked = COLOR_RE.sub(_blank, MARKER_RE.sub(_blank, text))
    return list(NUM_RE.finditer(masked))


def tokens_of(text: str, matches: list[re.Match[str]]) -> list[str]:
    return [text[m.start(): m.end()] for m in matches]


def make_template(text: str, matches: list[re.Match[str]], order: list[int] | None = None) -> str:
    out, last = [], 0
    for i, m in enumerate(matches):
        out.append(text[last: m.start()])
        out.append(f"{{{order[i] if order else i}}}")
        last = m.end()
    out.append(text[last:])
    return "".join(out)


def template_of(text: str) -> tuple[str, list[str]] | None:
    matches = number_matches(text)
    if not matches:
        return None
    return make_template(text, matches), tokens_of(text, matches)


def infer_order(en_tokens: list[str], zh_tokens: list[str]) -> list[int] | None:
    if Counter(en_tokens) != Counter(zh_tokens):
        raise NumberMismatch("number_multiset_mismatch")
    allow = [[i for i, e in enumerate(en_tokens) if e == z] for z in zh_tokens]
    found = []

    def search(j, used, acc):
        if j == len(allow):
            found.append(list(acc))
            return len(found) > 1
        for i in allow[j]:
            if not used >> i & 1:
                acc.append(i)
                stop = search(j + 1, used | (1 << i), acc)
                acc.pop()
                if stop:
                    return True
        return False

    search(0, 0, [])
    if len(found) > 1:
        raise NumberMismatch("order_ismatch")
    return None if found[0] == list(range(len(en_tokens))) else found[0]


def to_template(text: str) -> str:
    found = template_of(text)
    return text if found is None else found[0]


def infer_result(en: str, zh: str) -> InferResult:
    found = template_of(en)
    if found is None:
        return InferResult(msgid=en)
    en_tpl, en_tokens = found
    zm = number_matches(zh)
    try:
        order = infer_order(en_tokens, tokens_of(zh, zm))
    except NumberMismatch as e:
        reason = "number_mismatch" if e.args[0].startswith("number") else "order_mismatch"
        return InferResult(msgid=en_tpl, reason=reason)
    zh_tpl = make_template(zh, zm, order)
    try:
        if not placeholder_indices(zh_tpl) <= placeholder_indices(en_tpl):
            return InferResult(msgid=en_tpl, reason="placeholder_mismatch")
    except ValueError:
        return InferResult(msgid=en_tpl, reason="placeholder_mismatch")
    return InferResult(msgid=en_tpl, msgstr=zh_tpl)


def render(zh_template: str, tokens: list[str]) -> str:
    return zh_template.format(*tokens)


def check_template(en_tpl: str, zh_tpl: str) -> None:
    try:
        ok = placeholder_indices(zh_tpl) <= placeholder_indices(en_tpl)
    except ValueError as e:
        raise ValueError(f"译文模板占位符格式错误 {zh_tpl!r}: {e}") from e
    if not ok:
        raise ValueError(f"译文模板占位符超出英文模板: {en_tpl!r} -> {zh_tpl!r}")
