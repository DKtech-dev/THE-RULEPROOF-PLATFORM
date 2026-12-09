"""Aggregation edits lifted from event-level verdicts (T-AGG)."""
import copy

from ruleproof.aggregation import diff, parse, stream_alerts, AggregationUnsupported

BASE = {"title": "brute force", "logsource": {"product": "windows", "service": "security"},
        "detection": {"sel": {"EventID": 4625}, "condition": "sel | count() by IpAddress > 10",
                      "timeframe": "5m"}}


def edit(cond=None, sel=None, timeframe=None):
    d = copy.deepcopy(BASE)
    if cond:
        d["detection"]["condition"] = cond
    if sel is not None:
        d["detection"]["sel"] = sel
    if timeframe:
        d["detection"]["timeframe"] = timeframe
    return d


def test_parse_forms():
    _, spec = parse(edit("sel | count(TargetUserName) by IpAddress > 3"))
    assert spec == {"field": "TargetUserName", "by": ("IpAddress",), "op": ">", "n": 3, "timeframe": "5m"}
    _, spec = parse(edit("sel | count(dst_port) > 10 by src_ip"))
    assert spec["by"] == ("src_ip",)
    for bad in ("sel | count() by x < 5", "sel | near other", "sel | count(x) by x > 2"):
        try:
            parse(edit(bad))
        except AggregationUnsupported:
            continue
        raise AssertionError(bad)


def test_equivalent_base_lifts():
    out = diff(BASE, edit(sel={"EventID": [4625]}))
    assert out["verdict"] == "EQUIVALENT"


def test_broadened_with_stream_witness():
    out = diff(BASE, edit(sel={"EventID": [4625, 4771]}))
    assert out["verdict"] == "BROADENED"
    stream = out["new_matches"]["witness_stream"]
    assert len(stream) == 11
    base_new, spec = parse(edit(sel={"EventID": [4625, 4771]}))
    base_old, _ = parse(BASE)
    assert stream_alerts(base_new, spec, stream) and stream_alerts(base_old, spec, stream) == set()


def test_distinct_count_needs_distinct_values():
    old = edit("sel | count(TargetUserName) by IpAddress > 2")
    new = edit("sel | count(TargetUserName) by IpAddress > 2", sel={"EventID": [4625, 4771]})
    out = diff(old, new)
    assert out["verdict"] == "BROADENED"
    stream = out["new_matches"]["witness_stream"]
    assert len({e["TargetUserName"] for e in stream}) == 3


def test_distinct_count_strictness_can_fail_soundly():
    # Events only the new version selects must have TargetUserName == 'admin', so no stream of
    # new-only events reaches count(TargetUserName) > 2. The true stream-level verdict is still
    # BROADENED (two old events with distinct names plus one 'admin' event); the constructive
    # strictness search is incomplete here and must abstain rather than guess.
    old = edit("sel | count(TargetUserName) by IpAddress > 2")
    new = edit("sel | count(TargetUserName) by IpAddress > 2",
               sel=[{"EventID": 4625}, {"EventID": 4771, "TargetUserName|cased": "admin"}])
    out = diff(old, new)
    assert out["lost_detections"]["status"] == "UNSAT"
    assert out["verdict"] in ("UNDETERMINED", "EQUIVALENT")
    assert out["verdict"] == "UNDETERMINED"


def test_changed_aggregation_is_undetermined():
    assert diff(BASE, edit("sel | count() by IpAddress > 5"))["verdict"] == "UNDETERMINED"
    assert diff(BASE, edit(timeframe="10m"))["verdict"] == "UNDETERMINED"
