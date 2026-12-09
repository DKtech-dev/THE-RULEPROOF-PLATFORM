"""Structural views of a compiled rule's condition: shadow (exclusions ignored) and the
exclusion branches (maximal negated sub-conditions, split at top-level disjunctions)."""
from .sigma import cond_to_formula


class UnsupportedStructure(ValueError):
    pass


def _has_not(ast):
    return ast[0] == "not" or (ast[0] in ("and", "or") and any(_has_not(x) for x in ast[1]))


def _shadow(ast):
    k = ast[0]
    if k == "not":
        if _has_not(ast[1]):
            raise UnsupportedStructure("nested mixed-polarity exclusion")
        return ("true",)
    if k in ("and", "or"):
        return (k, [_shadow(x) for x in ast[1]])
    return ast


def shadow_formula(rule):
    return cond_to_formula(_shadow(rule.cond_ast), rule.ids)


def render(ast):
    k = ast[0]
    if k == "id":
        return ast[1]
    if k == "not":
        return "not " + render(ast[1])
    if k in ("and", "or"):
        inner = f" {k} ".join(render(x) for x in ast[1])
        return f"({inner})"
    return k


def exclusion_branches(rule):
    """Return (label, guard AST, guard formula, filter identifiers) for each exclusion."""
    out = []

    def walk(ast, context):
        k = ast[0]
        if k == "not":
            arg = ast[1]
            if _has_not(arg):
                raise UnsupportedStructure("nested mixed-polarity exclusion")
            parts = arg[1] if arg[0] == "or" else [arg]
            for part in parts:
                guard = ("and", [part, *context]) if context else part
                out.append((render(part), guard, cond_to_formula(guard, rule.ids), sorted(_ids(part))))
        elif k == "and":
            shadows = [_shadow(x) for x in ast[1]]
            for index, x in enumerate(ast[1]):
                if _has_not(x):
                    walk(x, context + [s for i, s in enumerate(shadows) if i != index and s[0] != "true"])
        elif k == "or":
            for x in ast[1]:
                walk(x, context)

    walk(rule.cond_ast, [])
    return out


def _ids(ast):
    if ast[0] == "id":
        return {ast[1]}
    if ast[0] == "not":
        return _ids(ast[1])
    if ast[0] in ("and", "or"):
        s = set()
        for x in ast[1]:
            s |= _ids(x)
        return s
    return set()


def exclusion_only_ids(rule):
    """Identifiers that occur only inside negated contexts (safe targets for hardening)."""
    pos, neg = set(), set()

    def walk(ast, n):
        k = ast[0]
        if k == "id":
            (neg if n else pos).add(ast[1])
        elif k == "not":
            walk(ast[1], not n)
        elif k in ("and", "or"):
            for x in ast[1]:
                walk(x, n)

    walk(rule.cond_ast, False)
    return neg - pos
