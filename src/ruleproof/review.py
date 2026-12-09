"""Review committed Sigma changes using Git objects and isolated analysis workers."""
from __future__ import annotations

import multiprocessing
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryFile
from time import monotonic

import yaml

from . import analyses
from .sigma import MAX_RULE_BYTES, compile_rule, expand_collection, load_yaml_docs

_GIT_OUTPUT = 4_000_000
_RULE_PATHS = (":(glob,icase)**/*.yml", ":(glob,icase)**/*.yaml")
_OID = re.compile(rb"(?:[0-9a-f]{40}|[0-9a-f]{64})")


class ReviewBudgetExceeded(ValueError):
    """A Git step exceeded its time or output budget: the review is undetermined, not invalid."""


def _git(repo, *args, limit=_GIT_OUTPUT):
    with TemporaryFile() as output:
        try:
            proc = subprocess.run(["git", "-C", str(repo), *args], stdout=output,
                                  stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=20)
        except subprocess.TimeoutExpired as exc:
            raise ReviewBudgetExceeded("Git operation exceeded its 20-second limit") from exc
        if proc.returncode:
            raise ValueError(f"Git {args[0]} failed in the review repository")
        output.seek(0)
        data = output.read(limit + 1)
    if len(data) > limit:
        raise ReviewBudgetExceeded(f"Git {args[0]} exceeded the review output limit")
    return data


def _commit(repo, rev):
    ref = _git(repo, "rev-parse", "--verify", "--end-of-options", rev + "^{commit}", limit=128).strip()
    if not _OID.fullmatch(ref):
        raise ValueError("invalid Git commit ID")
    return ref.decode("ascii")


def _changes(repo, base, head, pathspecs):
    raw = _git(repo, "diff", "--raw", "-z", "--no-abbrev", "--no-color", "--no-ext-diff",
               "--no-textconv", "--find-renames", base, head, "--", *(pathspecs or _RULE_PATHS))
    parts = iter(raw.split(b"\0")[:-1])
    for record in parts:
        old_mode, new_mode, old_id, new_id, status = record.removeprefix(b":").split()
        old_path = next(parts).decode("utf-8", errors="surrogateescape")
        new_path = next(parts).decode("utf-8", errors="surrogateescape") if status.startswith((b"R", b"C")) else old_path
        if not old_path.lower().endswith((".yml", ".yaml")):
            old_mode = b"000000"
        if not new_path.lower().endswith((".yml", ".yaml")):
            new_mode = b"000000"
        if old_mode != b"000000" or new_mode != b"000000":
            yield (old_mode, old_id, old_path), (new_mode, new_id, new_path)


def _blob(repo, entry):
    mode, oid, path = entry
    if mode == b"000000":
        return None
    if mode not in (b"100644", b"100755") or not _OID.fullmatch(oid):
        raise ValueError(f"rule path is not a regular Git blob: {path}")
    reference = oid.decode("ascii")
    size = int(_git(repo, "cat-file", "-s", reference, limit=32))
    if size > MAX_RULE_BYTES:
        raise ValueError(f"rule blob exceeds the input limit: {path}")
    return _git(repo, "cat-file", "blob", reference, limit=MAX_RULE_BYTES)


def _rules(data, path):
    if data is None:
        return {}
    docs = expand_collection(load_yaml_docs(data.decode("utf-8")))
    if not docs:
        raise ValueError("empty rule file")
    rules = [compile_rule(doc, path) for doc in docs]
    identities = [rule.rid or ("" if len(rules) == 1 else None) for rule in rules]
    if None in identities or len(set(identities)) != len(rules):
        raise ValueError("multiple documents require unique rule IDs")
    return dict(zip(identities, rules))


def _undetermined(path, reason):
    return {"path": path, "verdict": "UNDETERMINED", "error": str(reason)}


_RANK = {"EVADABLE_FREE": 0, "EVADABLE_UNPRIV": 1, "POSSIBLY_EVADABLE_FREE": 2, "POSSIBLY_EVADABLE_UNPRIV": 3,
         "RESISTS_UNPRIV": 4, "POSSIBLY_EVADABLE_PRIV": 5, "RESISTS_PRIV": 6, "INERT_EXCLUSIONS": 7,
         "NO_EXCLUSIONS": 7}


def exclusion_regression(before, after, cfg):
    """Compare exclusion verdicts of two rule versions. A regression is a witnessed catalogue
    evasion (EVADABLE_*) in the new version at a lower capability than the old version had."""
    new = analyses.exclusions(after, cfg)
    old = analyses.exclusions(before, cfg) if before is not None else {"verdict": "NO_EXCLUSIONS"}
    record = {"before": old.get("verdict"), "after": new.get("verdict")}
    witnessed = str(record["after"]).startswith("EVADABLE")
    old_rank, new_rank = _RANK.get(record["before"]), _RANK.get(record["after"])
    record["regressed"] = bool(witnessed and (old_rank is None or new_rank < old_rank)
                               and record["before"] != "UNDETERMINED")
    record["undetermined"] = "UNDETERMINED" in (record["before"], record["after"])
    if witnessed:
        branch = next((b for b in new.get("branches", []) if b.get("capability") or b.get("witnessed_level")), {})
        record.update(branch=branch.get("branch"), level=branch.get("witnessed_level"),
                      evasion_witness=branch.get("evasion_witness"))
    return record


def _compare(old, new, paths, cfg):
    before, after = (_rules(data, path) for data, path in zip((old, new), paths))
    rows = []
    check_exclusions = cfg.get("exclusions", True) and cfg.get("semantic_profile") == "scalar-v1"
    for rule_id in sorted(before.keys() | after.keys()):
        if rule_id in before and rule_id in after:
            row = analyses.diff(before[rule_id], after[rule_id], cfg)
        elif rule_id in before:
            check = analyses.check(before[rule_id], cfg)
            result = check["rule_satisfiable"]
            row = {"verdict": {"SAT": "REMOVED", "UNSAT": "REMOVED_INERT",
                               "UNKNOWN": "UNDETERMINED"}[result["status"]],
                   "title": check["rule"], "lost_detections": result, "new_matches": {"status": "UNSAT"}}
        else:
            check = analyses.check(after[rule_id], cfg)
            status = check["rule_satisfiable"]["status"]
            row = {**check, "title": check["rule"],
                   "verdict": {"SAT": "ADDED", "UNSAT": "ADDED_INERT", "UNKNOWN": "UNDETERMINED"}[status]}
        if check_exclusions and rule_id in after and after[rule_id].ok:
            row["exclusion_change"] = exclusion_regression(before.get(rule_id), after[rule_id], cfg)
        row.update(id=rule_id or None, a=paths[0] if old is not None else None,
                   b=paths[1] if new is not None else None,
                   path=paths[1] if new is not None and rule_id in after else paths[0],
                   semantic_profile=cfg["semantic_profile"])
        rows.append(row)
    return rows


def _worker(connection, old, new, paths, cfg, mib):
    try:
        if mib is not None:
            import resource

            limit = mib * 1024**2
            resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        rows = _compare(old, new, paths, cfg)
    except MemoryError:
        rows = [_undetermined(paths[1], "review worker exceeded its memory budget")]
    except (yaml.YAMLError, ValueError, RecursionError) as exc:
        rows = [_undetermined(paths[1], exc)]
    try:
        connection.send(rows)
    finally:
        connection.close()


def _isolated(old, new, paths, cfg, seconds, mib):
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    deadline = monotonic() + seconds
    proc = context.Process(target=_worker,
                           args=(sender, old, new, paths, dict(cfg, deadline=deadline), mib))
    try:
        proc.start()
        sender.close()
        if receiver.poll(max(0, deadline - monotonic())):
            try:
                rows = receiver.recv()
                if monotonic() < deadline:
                    return rows
            except EOFError:
                return [_undetermined(paths[1], "review worker exited without a result")]
        return [_undetermined(paths[1], "review worker exceeded its wall-clock budget")]
    finally:
        sender.close()
        receiver.close()
        if proc.pid is not None:
            if proc.is_alive():
                proc.kill()
            proc.join()
            proc.close()


def run(repo, base, head, cfg, *, seconds, memory_mib, max_changes, pathspecs=None):
    root = Path(repo).resolve()
    base_id, head_id = _commit(root, base), _commit(root, head)
    try:
        changes = list(_changes(root, base_id, head_id, pathspecs))
        budget_error = None
    except ReviewBudgetExceeded as exc:
        changes, budget_error = [], exc
    result = {"base": base_id, "head": head_id, "semantic_profile": cfg["semantic_profile"],
              "budget": {"seconds_per_file": seconds, "memory_mib": memory_mib, "max_changes": max_changes,
                         "max_nodes": cfg["max_nodes"], "max_product_states": cfg["max_product_states"]},
              "changed_files": len(changes), "pathspecs": list(pathspecs or _RULE_PATHS), "findings": []}
    if budget_error is not None:
        result["findings"].append(_undetermined(None, f"the change list exceeded the review budget: {budget_error}"))
        return result
    if len(changes) > max_changes:
        result["findings"].append(_undetermined(None, "changed rule count exceeds the review budget"))
        return result
    for before, after in changes:
        try:
            old, new = _blob(root, before), _blob(root, after)
        except ValueError as exc:
            result["findings"].append(_undetermined(after[2], exc))
            continue
        result["findings"].extend(_isolated(old, new, (before[2], after[2]), cfg, seconds, memory_mib))
    return result
