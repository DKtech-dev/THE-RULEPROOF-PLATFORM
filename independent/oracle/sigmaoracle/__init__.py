"""sigmaoracle: an independent reference oracle for Sigma detection semantics (scalar-v1).

Public entry points:
    load_rule(path)            -> Rule
    match(rule, event)         -> True / False / None
    check_sat(rule, ...)       -> dict
    relation(rule_a, rule_b)   -> dict
"""

from .errors import Unsupported  # noqa: F401
from .rule import Rule, load_rule, load_rule_text  # noqa: F401
from .matcher import match, load_event  # noqa: F401
from .decide import check_sat, relation  # noqa: F401

__version__ = "0.1.0"
