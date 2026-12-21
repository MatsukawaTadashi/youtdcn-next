from ..convert.split_lines import is_split, line_id
from ..model import Aligned, Entry


def pair_rows(en: list[Entry], raw_ids: dict[str, str],
              cn_by_id: dict[str, str]) -> list[Aligned]:
    rows: list[Aligned] = []
    for e in en:
        zh = cn_by_id.get(raw_ids.get(e.id, e.id))
        if zh is None or zh == e.text:
            continue
        if is_split(e.id) and ("|n" in e.text or "|n" in zh):
            en_lines, zh_lines = e.text.split("|n"), zh.split("|n")
            if len(en_lines) != len(zh_lines):
                raise ValueError(
                    f"{e.id}: 中英行数不一致: en {len(en_lines)} / zh {len(zh_lines)}")
            for i, (a, b) in enumerate(zip(en_lines, zh_lines, strict=True)):
                if not a.strip() or not b.strip():
                    continue
                rows.append(Aligned(id=line_id(e.id, i), en=a, zh=b))
        else:
            rows.append(Aligned(id=e.id, en=e.text, zh=zh))
    return rows
