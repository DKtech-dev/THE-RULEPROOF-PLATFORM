"""Measure a controlled repair on time-separated real benign Sysmon process events."""
import argparse
import gzip
import json

from ruleproof import analyses, matcher
from ruleproof.sigma import compile_rule


def measure(path, train_count):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        events = [event for event in map(json.loads, stream)
                  if event.get("_category") == "process_creation" and isinstance(event.get("Image"), str)]
    events.sort(key=lambda event: str(event.get("UtcTime") or ""))
    if not 0 < train_count < len(events):
        raise ValueError("training count must leave a held-out sample")
    train, held_out = events[:train_count], events[train_count:]
    control = compile_rule({
        "title": "Controlled benign process filter",
        "detection": {
            "selection": {"Image|exists": True},
            "filter": {"Image|contains": "\\Windows\\System32\\"},
            "condition": "selection and not filter",
        },
    })
    repaired = analyses.harden_from_evidence(control, train)
    result = {"training_events": len(train), "held_out_events": len(held_out),
              "accepted": repaired["accepted"], "reason": repaired.get("why"),
              "engine_no_lost_detections": repaired.get("no_lost_detections")}
    if repaired["accepted"]:
        result["training_replay"] = repaired["false_positive_impact"].copy()
        result["training_replay"].pop("example")
        candidate = repaired["hardened_rule"]
        pairs = [(matcher.evaluate(control.doc, event), matcher.evaluate(candidate, event)) for event in held_out]
        result.update(held_out_suppressed=sum(old is False for old, _ in pairs),
                      held_out_suppressions_preserved=sum(old is False and new is False for old, new in pairs),
                      held_out_new_alerts=sum(old is False and new is True for old, new in pairs),
                      held_out_undecided=sum(old is None or new is None for old, new in pairs))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("events")
    parser.add_argument("--train", type=int, default=400)
    args = parser.parse_args()
    print(json.dumps(measure(args.events, args.train), indent=2))
