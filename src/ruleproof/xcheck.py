"""Translation validation of pySigma's sqlite backend against RuleProof's reference semantics.

Optional dependency: pySigma + pySigma-backend-sqlite (pip install ruleproof[xcheck]).
For each rule, a small table of solver-generated boundary events (and case mutations) is built;
the reference matcher gives the ground truth and the backend's SQL query gives its answer."""
import json
import sqlite3
from contextlib import closing

from .semantics import SCALAR, require_profile
from .limits import WallTimeout, wall_limit
from .sigma import dump_rule, load_rules
from . import clear_caches, matcher, pipeline as mapping_pipeline
from .solver import solve, Budget, SAT, UNKNOWN
from .logic import And, Not, atoms
from .structure import UnsupportedStructure, shadow_formula, exclusion_branches


def _backend():
    from sigma.collection import SigmaCollection
    from sigma.backends.sqlite import sqliteBackend
    from sigma.backends.sqlite.strict import register_sqlite_functions
    from sigma.backends.sqlite.correlation import quote
    return SigmaCollection, sqliteBackend, register_sqlite_functions, quote


MODES = (("portable", "portable", True), ("unicode", "unicode", False), ("portable_plain", "portable", False))


def _mutations(event):
    yield event
    for change in (str.upper, str.swapcase):
        yield {key: change(value) if isinstance(value, str) else value for key, value in event.items()}


def witnesses(rule, deadline=None):
    rows, seen, unresolved = [], set(), []

    def collect(tag, formula, verify):
        result = solve(formula, Budget(50_000, 20_000, deadline=deadline))
        if result.status == UNKNOWN:
            unresolved.append(tag)
        if result.status != SAT:
            return
        if verify(result.witness) is not True:
            unresolved.append(tag)
            return
        for event in _mutations(result.witness):
            key = json.dumps(event, sort_keys=True)
            if key not in seen:
                seen.add(key)
                rows.append((tag, event))

    def suppressed(event):
        return (matcher.evaluate(rule.doc, event) is False
                and matcher.evaluate(rule.doc, event, shadow=True) is True)

    collect("rule", rule.formula, lambda w: matcher.evaluate(rule.doc, w))
    collect("nonmatch", Not(rule.formula), lambda w: matcher.evaluate(rule.doc, w) is False)
    try:
        shadow = shadow_formula(rule)
        excluded = And(shadow, Not(rule.formula))
        collect("suppressed", excluded, suppressed)
        for label, guard, branch, _ in exclusion_branches(rule):
            collect("branch:" + label, And(excluded, branch),
                    lambda w: suppressed(w) and matcher.evaluate_guard(rule.doc, guard, w))
    except (UnsupportedStructure, RecursionError):
        unresolved.append("exclusion structure")
    for name, formula in rule.ids.items():
        collect("ident:" + name, formula, lambda w: matcher.evaluate_search(rule.doc, name, w))
    return rows, unresolved


def _compare_sql(query, rows, truth, cols, quote, register, nocase):
    row_key = "_ruleproof_row"
    while row_key.casefold() in {name.casefold() for name in cols}:
        row_key += "_"
    quoted_key = quote(row_key)
    definitions = [quoted_key + " INTEGER"]
    definitions.extend(quote(c) + (" COLLATE NOCASE" if nocase else "") for c in cols)
    with closing(sqlite3.connect(":memory:")) as con:
        register(con)
        con.execute("CREATE TABLE logs (" + ", ".join(definitions) + ")")
        insert = "INSERT INTO logs VALUES (" + ", ".join("?" for _ in definitions) + ")"
        con.executemany(insert, ([index, *(event.get(c) for c in cols)]
                                for index, (_, event) in enumerate(rows)))
        got = {x[0] for x in con.execute(query.replace("SELECT *", "SELECT " + quoted_key, 1))}
    examples = [{"tag": tag, "event": event, "reference": expected, "backend": index in got}
                for index, ((tag, event), expected) in enumerate(zip(rows, truth))
                if expected is not None and (index in got) != expected]
    return {"disagreements": len(examples), "examples": examples[:3],
            "compared": sum(value is not None for value in truth)}


def one(path, seconds=30, *, semantic_profile=SCALAR, pipeline=None):
    require_profile(semantic_profile)
    if semantic_profile != SCALAR:
        return [{"path": path, "title": "", "semantic_profile": semantic_profile,
                 "skip": "the pySigma SQLite adapter supports scalar-v1 only"}]
    collection, backend, register, quote = _backend()
    if pipeline is not None:
        from sigma.processing.pipeline import ProcessingPipeline

        profile, digest = pipeline
    try:
        with wall_limit(seconds):
            rules = load_rules(path)
    except (OSError, WallTimeout) as exc:
        return [{"path": path, "title": "", "skip": str(exc)}]
    out = []
    for rule in rules:
        clear_caches()
        row = {"path": path, "id": rule.rid, "title": rule.title, "semantic_profile": semantic_profile}
        out.append(row)
        if not rule.ok:
            row["skip"] = "ruleproof: " + str(rule.error)[:120]
            continue
        original = rule
        if pipeline is not None:
            row["pipeline_sha256"] = digest
            try:
                with wall_limit(seconds):
                    rule = mapping_pipeline.apply(rule, profile)
            except (ValueError, WallTimeout) as exc:
                row["skip"] = str(exc)
                continue
        rule_atoms = atoms(rule.formula)
        if any(atom.kind in {"unsup", "keyword"} for atom in rule_atoms):
            row["skip"] = "keyword or unsupported atom"
            continue
        try:
            with wall_limit(seconds) as deadline:
                rows, unresolved = witnesses(rule, deadline)
                truth = [matcher.evaluate(rule.doc, event) for _, event in rows]
                row["events"] = len(rows)
                row["undecided_events"] = truth.count(None)
                row["undetermined_queries"] = unresolved
                if not any(value is not None for value in truth):
                    row["skip"] = "no independently evaluable samples"
                    continue
                cols = sorted({a.field for a in rule_atoms} | {key for _, event in rows for key in event})
                text = dump_rule(original.doc)
                for mode, text_mode, nocase in MODES:
                    try:
                        processing = ProcessingPipeline.from_dict(profile) if pipeline is not None else None
                        queries = backend(text_mode=text_mode, processing_pipeline=processing).convert(
                            collection.from_yaml(text))
                        if len(queries) != 1 or not isinstance(queries[0], str):
                            row[mode] = {"skip": f"{len(queries)} backend queries"}
                            continue
                        row[mode] = _compare_sql(queries[0], rows, truth, cols, quote, register, nocase)
                    except WallTimeout:
                        raise
                    except Exception as exc:
                        row[mode] = {"skip": f"{type(exc).__name__}: {str(exc)[:160]}"}
        except WallTimeout:
            row["skip"] = "timeout"
    return out
