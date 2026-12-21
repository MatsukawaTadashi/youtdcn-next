import re


W3Q_FIELDS = {"gnam": "name", "gtp1": "tip", "gub1": "ubertip"}


def _natkey(s: str) -> list:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


def w3q_entries(w3q, emit):
    entries = []
    for oi, obj in enumerate(w3q.objects):
        for mi, mod in enumerate(obj.mods):
            field = W3Q_FIELDS.get(mod.mod_id)
            if field is None:
                continue
            if mod.vtype != 3:
                raise ValueError(
                    f"w3q {obj.id}/{mod.mod_id} 应为字符串, 实际值类型 {mod.vtype}")
            if not mod.value.strip():
                continue
            key = f"{obj.id}/{field}/{mod.level}"
            if mod.pointer:
                key += f"/{mod.pointer}"
            entries.append((key, mod.value, oi, mi))
    entries.sort(key=lambda kv: _natkey(kv[0]))
    for key, text, oi, mi in entries:
        emit(f"slk/upgrade/{key}", text,
             {"source": "w3q", "key": key, "object": oi, "mod": mi})