"""Threat profiles: declarative attacker-capability levels compiled to formulas.

A profile states two different things for each level, and they support different claims.

* `levels` is a *catalogue*: curated, realistic field values, such as known-abusable system
  binaries. A satisfiable  Shadow ∧ ¬Rule ∧ Branch ∧ Catalogue  query yields a witnessed
  evasion built from catalogued values. A catalogue can be incomplete, so its refutations
  prove nothing about the attacker.
* `bounds` is a *capability bound*: an over-approximation of every event a level's attacker
  can cause. Only an unsatisfiable  Shadow ∧ ¬Rule ∧ Branch ∧ Bound  query refutes that
  level. A satisfiable bound query without a catalogue witness is reported as POSSIBLE.

Every catalogue witness must also satisfy the bound. A profile without bounds can witness
evasions but cannot certify resistance at any level.
"""
from __future__ import annotations
from hashlib import sha256
import os
import yaml

from . import matcher
from .logic import And, Or, Not
from .sigma import compile_value, Atom, KEYWORD_FIELD, load_yaml_docs
from .logic import atoms as formula_atoms

LEVELS = ["FREE", "UNPRIV", "PRIV", "FORGE"]
_DIR = os.path.join(os.path.dirname(__file__), "profiles")


class ProfileError(ValueError):
    pass


def _mapping(value, name):
    if not isinstance(value, dict) or any(not isinstance(k, str) or not k for k in value):
        raise ProfileError(f"{name} must be a mapping with nonempty string keys")
    return value


def _strings(value, name):
    if not isinstance(value, list) or not value or any(not isinstance(v, str) or not v for v in value):
        raise ProfileError(f"{name} must be a nonempty list of nonempty strings")


def load_profile(name_or_path: str) -> dict:
    p = (os.path.join(_DIR, name_or_path + ".yml") if name_or_path in {"windows", "linux"}
         else os.fspath(name_or_path))
    try:
        with open(p, "rb") as fh:
            original = fh.read(1_000_001)
        docs = load_yaml_docs(original.decode("utf-8"))
    except (OSError, yaml.YAMLError, ValueError, RecursionError) as exc:
        raise ProfileError(f"cannot read profile: {exc}") from exc
    if len(docs) != 1:
        raise ProfileError("expected one profile document")
    prof = _mapping(docs[0], "profile")
    extras = prof.keys() - {"name", "applies_to", "fields", "sets", "emits", "levels", "bounds", "assumptions"}
    if extras or not isinstance(prof.get("name"), str) or not prof["name"]:
        raise ProfileError("profile needs a name and recognized keys")
    if "assumptions" in prof:
        _strings(prof["assumptions"], "assumptions")
    applies = _mapping(prof.get("applies_to"), "applies_to")
    if not applies or applies.keys() - {"product", "category", "service"}:
        raise ProfileError("applies_to must specify a product, category or service")
    fields = _mapping(prof.get("fields", {}), "fields")
    sets = _mapping(prof.get("sets", {}), "sets")
    emits = _mapping(prof.get("emits", {}), "emits")
    for label, entries in (("applies_to", applies), ("fields", fields), ("sets", sets), ("emits", emits)):
        for name, values in entries.items():
            _strings(values, f"{label}.{name}")
    classes = fields.keys() - {"integrity"}
    permitted = classes | {name + "_not" for name in classes} | {"present", "integrity"}
    if fields.keys() & {"present"} or any(f.endswith("_not") for f in fields):
        raise ProfileError("profile field-class name is reserved")
    if any("|" in f for values in (*fields.values(), *emits.values()) for f in values):
        raise ProfileError("profile field names cannot contain a modifier separator")
    for section in ("levels", "bounds"):
        if section == "bounds" and "bounds" not in prof:
            continue
        levels = _mapping(prof.get(section), section)
        if set(levels) != set(LEVELS):
            raise ProfileError(f"profile {section} must explicitly define FREE, UNPRIV, PRIV and FORGE")
        for name, spec in levels.items():
            spec = _mapping(spec, name)
            if spec.keys() - permitted or type(spec.get("present", False)) is not bool:
                raise ProfileError(f"invalid constraints at {section}.{name}")
            if "integrity" in spec and ("integrity" not in fields or spec["integrity"] != "locked"):
                raise ProfileError(f"invalid integrity constraint at {section}.{name}")
            for key in spec.keys() - {"present", "integrity"}:
                _strings(spec[key], f"{section}.{name}.{key}")
                if set(spec[key]) - sets.keys():
                    raise ProfileError(f"undefined value set at {section}.{name}.{key}")
    prof["_path"] = p
    prof["_sha256"] = sha256(original).hexdigest()
    return prof


def profile_for(rule, override=None):
    logsource = rule.logsource or {}
    product = logsource.get("product", "").lower()
    name = override or {"windows": "windows", "linux": "linux", "macos": "linux"}.get(product)
    if not name:
        raise ProfileError("no applicable default threat profile")
    profile = load_profile(name)
    if not all(logsource.get(k, "").lower() in {v.lower() for v in values}
               for k, values in profile["applies_to"].items()):
        raise ProfileError(f"profile {profile['name']} does not apply to this logsource")
    return profile


def _lang(field, patterns):
    return Or(*[compile_value(field, [], v, f"{field} (profile)") for v in patterns])


def _absent(field):
    return ("atom", Atom(field, "null", None, f"{field} absent"))


def _integrity_unmodelled(prof, spec, query):
    integrity = prof.get("fields", {}).get("integrity", [])
    return spec.get("integrity") == "locked" and any(
        atom.field in integrity or atom.kind == "keyword" for atom in formula_atoms(query))


def has_bounds(prof) -> bool:
    return isinstance(prof.get("bounds"), dict)


def _spec(prof, level, kind):
    if kind not in ("catalogue", "bound"):
        raise ValueError(kind)
    return prof["levels" if kind == "catalogue" else "bounds"][level] or {}


def level_formula(prof: dict, level: str, query, category=None, kind="catalogue"):
    """`category` is the rule's logsource category; with a level's `present: true`, every field
    the profile lists under emits[category] is required to be present (the attacker cannot make
    the sensor omit a field that event type always carries). `kind` selects the catalogue or
    the capability bound of the level."""
    spec = _spec(prof, level, kind)
    sets = prof.get("sets") or {}
    fields = prof.get("fields") or {}
    cons = []
    for cls, flist in fields.items():
        allowed = spec.get(cls)
        denied = spec.get(cls + "_not")
        if cls == "integrity":
            if _integrity_unmodelled(prof, spec, query):
                cons.append(("atom", Atom(KEYWORD_FIELD, "unsup", "locked integrity lacks an event model",
                                          "profile integrity assumption")))
            continue
        for f in flist:
            if allowed:
                pats = [v for s in allowed for v in sets.get(s, [])]
                cons.append(Or(_absent(f), _lang(f, pats)))
            if denied:
                pats = [v for s in denied for v in sets.get(s, [])]
                cons.append(Not(_lang(f, pats)))
    if spec.get("present") and category:
        for f in (prof.get("emits") or {}).get(str(category), []):
            cons.append(Not(_absent(f)))
    return And(*cons)


def matches_level(prof, level, query, event, category=None, kind="catalogue"):
    """Replay concrete profile tests on the witness using raw profile values."""
    spec = _spec(prof, level, kind)
    if _integrity_unmodelled(prof, spec, query):
        return None
    if spec.get("present") and any(event.get(key) is None for key in prof.get("emits", {}).get(category, ())):
        return False
    for cls, names in prof.get("fields", {}).items():
        if cls == "integrity":
            continue
        for suffix, expected in (("", True), ("_not", False)):
            patterns = [value for name in spec.get(cls + suffix, ()) for value in prof["sets"][name]]
            if not patterns:
                continue
            for name in names:
                if event.get(name) is None:
                    continue
                result = matcher.evaluate_search({"detection": {"test": {name: patterns}}}, "test", event)
                if result is not expected:
                    return result if result is None else False
    return True
