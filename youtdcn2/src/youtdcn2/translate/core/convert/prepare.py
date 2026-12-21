from ..model import Entry
from ..util.color import encode
from ..util.junk import filter_entries
from ..util.raw import escape
from .number_template import to_template
from .split_lines import line_id, parts


def normalize_entries(raw_entries: list[dict[str, str]]) -> list[Entry]:
    kept = filter_entries([Entry.model_validate(e) for e in raw_entries])
    return [Entry(id=e.id, text=escape(encode(e.text))) for e in kept]


def expand_entry(e: Entry) -> list[Entry]:
    segs = parts(e.id, e.text)
    if segs:
        return [Entry(id=line_id(e.id, i), text=to_template(s))
                for i, s in segs]
    return [Entry(id=e.id, text=to_template(e.text))]
