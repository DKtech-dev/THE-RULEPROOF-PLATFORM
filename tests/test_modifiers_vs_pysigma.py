"""Three-way check of modifier semantics on curated items: RuleProof's solver (via witnesses),
its independent reference matcher, and pySigma's sqlite backend (unicode text mode) must agree
on every boundary event. Skipped when pySigma is not installed."""
import os, tempfile, yaml, pytest

pytest.importorskip("sigma.backends.sqlite.strict")
from ruleproof.xcheck import one

ITEMS = [
    {"CommandLine|contains": "abc"}, {"CommandLine|startswith": "C:\\x"}, {"CommandLine|endswith": "\\y.exe"},
    {"CommandLine|contains|all": ["ab", "cd"]}, {"CommandLine|contains|cased": "AbC"},
    {"CommandLine|contains|windash": " -enc "}, {"CommandLine": "a*b?c"}, {"CommandLine": "lit\\*star"},
    {"CommandLine": "C:\\Temp\\\\*"}, {"CommandLine|base64": "evil"}, {"CommandLine|base64offset|contains": "evil"},
    {"CommandLine|wide|base64offset|contains": "ping"}, {"CommandLine|re": "^a[0-9]{2,3}b$"},
    {"CommandLine|re|i": "evil.*cmd"}, {"DestinationIp|cidr": "10.0.0.0/8"}, {"EventID|gt": 4000},
    {"User": None}, {"User|exists": True},
]


@pytest.mark.parametrize("item", ITEMS, ids=[next(iter(i)) for i in ITEMS])
def test_item(item):
    doc = {"title": "t", "id": "00000000-0000-4000-8000-0000000000aa", "status": "test",
           "logsource": {"product": "windows", "category": "process_creation"},
           "detection": {"sel": item, "filter": {"ParentImage|endswith": "\\explorer.exe"},
                         "condition": "sel and not filter"}}
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "r.yml")
        yaml.safe_dump(doc, open(p, "w"))
        rows = one(p)
    row = rows[0]
    assert "skip" not in row, row.get("skip")
    assert row["events"] >= 3          # rule, suppressed and branch witnesses (+ case mutations)
    for mode in ("unicode", "portable"):
        m = row[mode]
        if "skip" in m:
            pytest.skip(m["skip"])
        if "User|exists" in item:
            # SQLite collapses explicit null into SQL NULL. Sigma existence is key presence.
            assert m["disagreements"] > 0
            assert all(e["event"].get("User") is None and "User" in e["event"]
                       and e["reference"] is True and e["backend"] is False for e in m["examples"])
        else:
            assert m["disagreements"] == 0, m["examples"]
