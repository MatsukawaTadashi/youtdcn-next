def common_prefix(ids: list[str]) -> str:
    parts = [i.split("/") for i in ids]
    k = 0
    while k < min(len(p) for p in parts) and all(p[k] == parts[0][k] for p in parts):
        k += 1
    return "/".join(parts[0][:k])


def prefix_len(ctxt: str, eid: str) -> int:
    c = ctxt.split("/")
    e = eid.split("/")
    return len(c) if e[:len(c)] == c else 0
