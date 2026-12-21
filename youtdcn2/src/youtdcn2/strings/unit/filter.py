import re

_NAME_SKIP_SUBSTR = ("sound", "attach")
_NAME_SKIP_SUFFIX = ("art", "props")
_NAME_SKIP_EXACT = {"Animnames", "Order", "Buttonpos", "Requires",
                    "Requiresamount", "Upgrade", "File", "Model",
                    "Researchhotkey",
                    "Unhotkey",
                    "Researchtip", "Researchubertip", "ResearchUberTip",
                    "Revivetip", "Awakentip",
                    "Casterupgradename", "Casterupgradetip"}


def unit_attr_translatable(key: str, v: str) -> bool:
    if key.startswith("Editor") or key.startswith("Hotkey"):
        return False
    lower = key.lower()
    if any(s in lower for s in _NAME_SKIP_SUBSTR):
        return False
    if lower.endswith(_NAME_SKIP_SUFFIX):
        return False
    if key in _NAME_SKIP_EXACT:
        return False
    if not any(c.isalpha() for c in v):
        return False
    return True


DEFAULT_ATTR_VALUES = {
    ("Tip", "Purchase So|cffffcc00b|ri Mask"),
    ("Tip", "Hire Razormane Brute"),
    ("Revivetip", "Revive |cffffcc00D|reath Knight"),
    ("Awakentip", "Revive |cffffcc00D|reath Knight"),
}

_ABIL_NAME_TEMPLATE_RE = re.compile(
    r"^(Effect abil for \w+"
    r"|[A-Za-z0-9]{4} (Autocast|abils|Header|Tower Aura|Periodic"
    r"|On Attack|On Damage|On Kill|On Spell Target|On Level Up"
    r"|On Unit Comes In Range|On Tower Creation))$")


def is_template_name(key: str, v: str) -> bool:
    if key != "Name":
        return False
    return bool(_ABIL_NAME_TEMPLATE_RE.match(v.strip().strip('"')))


def is_default_value(key: str, v: str) -> bool:
    return (key, v.strip().strip('"')) in DEFAULT_ATTR_VALUES


DUMMY_NAME_SIG = {"special effect", "projectile", "dummy",
                  "tower effect", "effect"}

FAKE_UNIT_SIGNATURES = {
    ("Sobi Mask", "Purchase So|cffffcc00b|ri Mask"),
}


def is_fake_unit(unit) -> bool:
    if unit.string_text is None:
        return False
    nm = unit.string_text.attr_dict.get("Name", ["", ""])[1]
    tip = unit.string_text.attr_dict.get("Tip", ["", ""])[1]
    pair = (nm.strip().strip('"'), tip.strip().strip('"'))
    return pair in FAKE_UNIT_SIGNATURES


def is_dummy_unit(unit) -> bool:
    if unit.string_text is None:
        return False
    nm = unit.string_text.attr_dict.get("Name", ["", ""])[1]
    tip = unit.string_text.attr_dict.get("Tip", ["", ""])[1]
    return (nm.strip().strip('"').lower() in DUMMY_NAME_SIG
            and not tip.strip().strip('"'))
