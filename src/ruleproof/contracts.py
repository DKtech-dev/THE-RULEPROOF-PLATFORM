"""Deployment contracts: compare rules whose logsource declarations differ.

Two rule versions with different logsource declarations are comparable only under an explicit
statement of how a deployment selects events for each declaration. A contract supplies that
statement as pySigma processing pipelines: each declaration is rewritten into explicit
conditions (for Windows, `Channel` and `EventID`) and the rewritten rules are compared under
the reference semantics.

Contract `windows-sysmon` (pySigma pipelines `sysmon` then `windows-logsources`): all Windows
event log channels are stored together and distinguished only by the `Channel` (and, for
generic categories, `EventID`) values those pipelines add. A rule is *resolved* when the
windows-logsources pipeline added its Channel condition; anything else stays undetermined.

Guards, each of which yields UNDETERMINED instead of a verdict:
  * pySigma or a pipeline rejects a version;
  * a version is not resolved (no Channel condition);
  * re-serialising a version through pySigma without any pipeline does not give a rule that
    RuleProof proves equivalent to the original (the serialisation step is checked, not
    trusted).
"""
from __future__ import annotations

import copy

from .sigma import compile_rule

CONTRACTS = ("windows-sysmon",)
_PLACEHOLDER_SCOPE = {"product": "windows", "service": "ruleproof-contract-windows-sysmon"}


class ContractError(ValueError):
    pass


def _pipeline(name):
    if name != "windows-sysmon":
        raise ContractError(f"unknown contract {name!r}; known: {', '.join(CONTRACTS)}")
    try:
        from sigma.pipelines.sysmon import sysmon_pipeline
        from sigma.pipelines.windows import windows_logsource_pipeline
    except ImportError as exc:   # optional dependency
        raise ContractError("contract windows-sysmon needs pySigma-pipeline-sysmon and "
                            "pySigma-pipeline-windows (pip install 'ruleproof[contracts]')") from exc
    return sysmon_pipeline() + windows_logsource_pipeline()


def _sigma_rule(doc):
    from sigma.collection import SigmaCollection
    from .sigma import dump_rule
    text = dump_rule(doc)
    collection = SigmaCollection.from_yaml(text)
    if len(collection.rules) != 1 or collection.errors:
        raise ContractError("pySigma did not produce exactly one rule")
    return collection.rules[0]


def _deployed_doc(rule, scope):
    d = rule.to_dict()
    detection = {k: v for k, v in d["detection"].items() if k != "condition"}
    detection["condition"] = [c.condition for c in rule.detection.parsed_condition]
    if len(detection["condition"]) == 1:
        detection["condition"] = detection["condition"][0]
    return {"title": d.get("title", ""), "logsource": dict(scope), "detection": detection}


def deploy(doc, contract, path="<contract>"):
    """(original rule re-serialised, rewritten rule, resolved?) for one rule document."""
    pipeline = _pipeline(contract)
    try:
        plain = _sigma_rule(doc)
        processed = _sigma_rule(doc)
        pipeline.apply(processed)
        # Serialising back can fail too (e.g. SigmaDetectionError "Detection is empty after
        # conversion to plain data type" on a rule whose only values are empty).
        plain_doc = _deployed_doc(plain, doc.get("logsource", {}))
        processed_doc = _deployed_doc(processed, _PLACEHOLDER_SCOPE)
    except ContractError:
        raise
    except Exception as exc:  # noqa: BLE001 - any pySigma rejection is an undetermined case
        raise ContractError(f"pySigma rejected the rule: {type(exc).__name__}: {exc}") from exc
    applied = set(getattr(processed, "applied_processing_items", ()) or ())
    resolved = any(item.startswith("windows_logsource_") for item in applied)
    roundtrip = compile_rule(plain_doc, path)
    rewritten = compile_rule(processed_doc, path)
    return roundtrip, rewritten, resolved, sorted(applied)


def diff_under_contract(doc_a, doc_b, contract, cfg=None):
    """Diff two rule documents with different logsource declarations under a contract."""
    from . import analyses
    out = {"contract": contract, "verdict": "UNDETERMINED"}
    try:
        ra0, ra, res_a, applied_a = deploy(copy.deepcopy(doc_a), contract, "a")
        rb0, rb, res_b, applied_b = deploy(copy.deepcopy(doc_b), contract, "b")
    except ContractError as exc:
        out["reason"] = str(exc)
        return out
    out["applied"] = {"a": applied_a, "b": applied_b}
    if not (res_a and res_b):
        out["reason"] = "the contract does not resolve the logsource of " + \
            ("both versions" if not (res_a or res_b) else "one version")
        return out
    for original, again, name in ((doc_a, ra0, "a"), (doc_b, rb0, "b")):
        check = analyses.diff(compile_rule(copy.deepcopy(original), name), again, cfg)
        if check["verdict"] != "EQUIVALENT":
            out["reason"] = f"pySigma re-serialisation of version {name} is not proven equivalent " \
                            f"({check['verdict']})"
            return out
    result = analyses.diff(ra, rb, cfg)
    out.update(verdict=result["verdict"], lost_detections=result["lost_detections"],
               new_matches=result["new_matches"])
    return out
