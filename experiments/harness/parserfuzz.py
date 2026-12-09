"""Malformed-input campaign for every untrusted parser boundary.

Each generated input must produce a result or a documented error type, never another
exception, and must finish within a per-input time bound. Inputs: rule YAML (mutated
SigmaHQ-like documents, random bytes, deep nesting), conditions, regexes, certificates
(mutated valid proofs and arbitrary JSON) and events. Usage: parserfuzz.py SEED N
"""
import json
import os
import random
import string
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))
import yaml  # noqa: E402

from ruleproof import analyses, certificate as C, matcher  # noqa: E402
from ruleproof.sigma import ConditionError, compile_rule, load_yaml_docs, parse_condition  # noqa: E402

SEEDS = [
    "title: t\nlogsource: {product: windows}\ndetection:\n  sel: {Image|endswith: '\\\\cmd.exe', CommandLine|contains|all: [a, b]}\n"
    "  f: {User|re: '^(?i)nt auth'}\n  condition: sel and not 1 of f*\n",
    "detection:\n  k: [mimikatz, 'sekurlsa::*']\n  n: {F|gt: 5, G|cidr: 10.0.0.0/8, H: null, I|exists: false}\n  condition: k or n\n",
    "detection: {s: {F|base64offset|contains: abc, G|windash: -x}, condition: all of them}\n",
]
ALPHABET = string.printable + "|*?\\'\"{}[]:-éK\u0000﻿"
BUDGET = 5.0


def mutate(r, text):
    chars = list(text)
    for _ in range(r.randint(1, 8)):
        op = r.random()
        i = r.randrange(len(chars) + 1)
        if op < 0.4 and chars:
            del chars[min(i, len(chars) - 1)]
        elif op < 0.8:
            chars.insert(i, r.choice(ALPHABET))
        elif chars:
            j = r.randrange(len(chars))
            chars[i:i] = chars[j:j + r.randint(1, 20)]
    return "".join(chars)


def deep(r):
    kind = r.choice(["list", "map", "cond", "regex"])
    n = r.choice([50, 500, 5000])
    if kind == "list":
        return "detection: {s: {F: " + "[" * n + "a" + "]" * n + "}, condition: s}\n"
    if kind == "map":
        return "detection:\n  s: " + "{a: " * n + "b" + "}" * n + "\n  condition: s\n"
    if kind == "cond":
        return "detection: {s: {F: a}, condition: '" + "(" * n + "s" + ")" * n + "'}\n"
    return "detection: {s: {F|re: '" + "(" * n + "a" + ")" * n + "'}, condition: s}\n"


def timed(label, fn, allowed, failures):
    started = time.perf_counter()
    try:
        fn()
    except allowed:
        pass
    except Exception as exc:  # noqa: BLE001 - the point is to observe unexpected types
        failures.append((label, type(exc).__name__, str(exc)[:120]))
    elapsed = time.perf_counter() - started
    if elapsed > BUDGET:
        failures.append((label, "slow", f"{elapsed:.1f}s"))


def main(seed, n):
    r = random.Random(seed)
    failures, counts = [], {"rules": 0, "conditions": 0, "certificates": 0, "events": 0}
    with tempfile.TemporaryDirectory() as tmp:
        good = os.path.join(tmp, "good.yml")
        with open(good, "w") as fh:
            fh.write("title: g\nlogsource: {product: x}\ndetection:\n  s: {F: [a, b]}\n  f: {F: a}\n  condition: s and not f\n")
        other = os.path.join(tmp, "other.yml")
        with open(other, "w") as fh:
            fh.write("title: o\nlogsource: {product: x}\ndetection:\n  s: {F: b}\n  condition: s\n")
        valid = C.certify([good, other], "equivalent")
        for i in range(n):
            text = deep(r) if r.random() < 0.1 else mutate(r, r.choice(SEEDS))

            def rule_path():
                docs = load_yaml_docs(text)
                for doc in docs:
                    rule = compile_rule(doc)
                    if rule.ok:
                        analyses.check(rule, {"max_nodes": 2000, "max_product_states": 2000})
                        matcher.evaluate(rule.doc, {"F": "a", "Image": "x\\cmd.exe", "CommandLine": "a b"})

            timed(("rule", text[:80]), rule_path, (yaml.YAMLError, ValueError, RecursionError), failures)
            counts["rules"] += 1
            cond = mutate(r, r.choice(["sel and not 1 of f*", "(a or b) and not c", "all of them", "2 of x*"]))
            timed(("cond", cond), lambda: parse_condition(cond), (ConditionError,), failures)
            counts["conditions"] += 1

            cert = json.loads(json.dumps(valid))
            choice = r.random()
            if choice < 0.5:
                node = cert
                path = "proof"
                target = cert["proof"]
                while isinstance(target, list) and r.random() < 0.7:
                    idx = r.randrange(len(target))
                    node, path, target = target, idx, target[idx]
                replacement = r.choice([0, 1, -1, None, True, [], ["F"], ["F", []], ["Z", [0]], "x", [0, 0], {"a": 1}])
                node[path] = replacement
            elif choice < 0.8:
                key = r.choice(list(cert))
                cert[key] = r.choice([None, 0, "x", [], {}, cert[key]])
            else:
                cert = r.choice([[], "x", 0, None, {"proof": 0}, {"schema": C.SCHEMA}])
            path = os.path.join(tmp, "cert.json")
            with open(path, "w") as fh:
                fh.write(json.dumps(cert))
            timed(("cert", str(cert)[:80]), lambda: C.verify(C.load_certificate(path), [good, other]),
                  (C.CertificateError,), failures)
            counts["certificates"] += 1
            event = {mutate(r, "F")[:5] or "F": r.choice(["a", "", None, 5, 1.5, True, [], ["a", None], {"x": 1},
                                                          "K" * 1000, "a" * 100000])}
            timed(("event", str(event)[:60]),
                  lambda: [matcher.evaluate(load_yaml_docs(SEEDS[0])[0], event, semantic_profile=p)
                           for p in ("scalar-v1", "indexed-values-v1")], (), failures)
            counts["events"] += 1
        deep_json = os.path.join(tmp, "deep.json")
        with open(deep_json, "w") as fh:
            fh.write("[" * 100000 + "]" * 100000)
        timed(("cert", "deep json"), lambda: C.load_certificate(deep_json), (C.CertificateError,), failures)
    print(seed, counts, "failures", len(failures))
    for f in failures[:10]:
        print("  ", f)


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]))
