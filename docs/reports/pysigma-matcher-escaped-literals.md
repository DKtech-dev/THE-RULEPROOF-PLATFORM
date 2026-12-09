# Draft report: pySigma's matcher compares escaped literals against their re-escaped text

**Status:** draft for the pySigma maintainers, not yet submitted. Reproduced on pySigma 2.2.0
(released 2026-11-29), the latest release on 2026-11-30, and earlier on the 2.1 series during
experiment E9.

## Summary

`sigma.matching` (added in pySigma 2.1.0) compiles a plain string value, one without
wildcards, to an equality check against `str(value)`. For a `SigmaString` that contains an
*escaped* wildcard (`\*` or `\?`), `str()` returns the re-escaped spelling (`a\*b`), not the
parsed literal (`a*b`). The matcher therefore misses events containing the literal and
matches events containing the backslash spelling. pySigma's own parser and its SQLite backend
use the literal, so the matcher disagrees with pySigma's backends for the same rule.

## Reproduction

```python
from datetime import datetime, timezone
from sigma.collection import SigmaCollection
from sigma.matching import Event, EventLogSource, SigmaMatcher
from sigma.backends.sqlite import sqliteBackend

collection = SigmaCollection.from_yaml(r"""
title: Escaped wildcard literal
logsource: {category: test, product: test}
detection:
  sel:
    Marker: 'a\*b'
  condition: sel
""")
matcher = SigmaMatcher(collection)
source = EventLogSource(category="test", product="test")
match = lambda data: bool(matcher.match(Event(datetime.now(timezone.utc), source, data)))
print(collection.rules[0].detection.detections["sel"].detection_items[0].value[0].s)  # ['a*b']
print(match({"Marker": "a*b"}))      # False, expected True
print(match({"Marker": r"a\*b"}))    # True, expected False
print(sqliteBackend().convert(collection)[0])   # ... WHERE Marker='a*b'  (the literal)
```

Observed on pySigma 2.2.0 with pySigma-backend-sqlite 2.3:

```
['a*b']
False
True
SELECT * FROM logs WHERE Marker='a*b'
```

## Cause

`sigma/matching/compiler.py`, `MatchCompiler._compile_string_match`:

```python
if not value.contains_special():
    plain = str(value)          # re-escapes '*' and '?'
```

`SigmaString.__str__` (and `to_plain()`) re-escape special characters, while `value.s` holds the
parsed parts. With no special characters present, every part is a `str`.

## Suggested fix

```python
if not value.contains_special():
    plain = "".join(value.s)    # the parsed literal
```

A regression test should cover `a\*b`, `a\?b` and a value ending in an escaped backslash,
in both case-sensitive (`|cased`) and default modes.

## Impact in SigmaHQ

In experiment E9 (see `docs/benchmarks.md`), 7 SigmaHQ rules at commit `ddf1d4f8` disagreed
between RuleProof's reference matcher and `sigma.matching` for this reason, for example
*Hiding Files with Attrib.exe*. The affected rules use escaped wildcards in values without
other wildcards. The defect affects users who run `sigma.matching` or `sigma match` (sigma-cli
4.1.0); converted backend queries are not affected.

## How it was found

RuleProof generates boundary events for each rule and replays them through its own reference
matcher and through `sigma.matching`. The disagreement was then minimised by hand and checked
against pySigma's parser output and its SQLite backend.
