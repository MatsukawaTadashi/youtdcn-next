import polib

from .model import Finding, Issue, Rule
from .rules.blacklist import RULES as BLACKLIST_RULES
from .rules.color import RULES as COLOR_RULES
from .rules.initial import RULES as INITIAL_RULES
from .rules.text import RULES as TEXT_RULES
from .rules.todo import RULES as TODO_RULES
from .rules.tower import RULES as TOWER_RULES

RULES: list[Rule] = [*BLACKLIST_RULES, *COLOR_RULES, *INITIAL_RULES,
                     *TEXT_RULES, *TODO_RULES, *TOWER_RULES]
_ORDER = {"error": 0, "warning": 1, "info": 2}
_MAX_PASSES = 8


def _issue(rule: Rule, finding: Finding) -> Issue:
    return Issue(code=rule.code, severity=rule.severity,
                 msgctxt=finding.msgctxt, message=finding.message,
                 fixable=finding.fixable)


def run_checks(po: polib.POFile) -> list[Issue]:
    issues = [_issue(rule, finding)
              for rule in RULES for finding in rule.check(po)]
    issues.sort(key=lambda i: (_ORDER[i.severity], i.code, i.msgctxt))
    return issues


def run_fixes(po: polib.POFile) -> list[Issue]:
    fixed: list[Issue] = []
    for _ in range(_MAX_PASSES):
        changed = [_issue(rule, finding)
                   for rule in RULES if rule.fix is not None
                   for finding in rule.fix(po)]
        if not changed:
            return fixed
        fixed.extend(changed)
    raise RuntimeError("修复未收敛, 超过最大轮数")