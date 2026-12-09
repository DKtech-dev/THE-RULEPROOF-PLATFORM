"""Certificates for numeric comparisons and IPv4 cidr (exact representative-value emptiness)."""
import ipaddress
import json
import random
from fractions import Fraction

import pytest
import yaml

from ruleproof import certificate as CERT, matcher


def _write(tmp_path, name, det):
    doc = {"title": name, "logsource": {"product": "x"}, "detection": {**det, "condition": "s"}}
    p = tmp_path / f"{name}.yml"
    p.write_text(yaml.safe_dump(doc))
    return str(p), doc


def _certified(paths, claim):
    try:
        proof = CERT.certify(paths, claim)
    except CERT.CertificateError:
        return None
    CERT.verify(json.loads(CERT.serialize(proof)), paths, claim=claim)
    return proof


def test_numeric_subsumption(tmp_path):
    a, _ = _write(tmp_path, "a", {"s": {"F|gt": 5}})
    b, _ = _write(tmp_path, "b", {"s": {"F|gte": 3}})
    assert _certified([a, b], "subsumes")
    assert _certified([b, a], "subsumes") is None


def test_numeric_boundary_equality(tmp_path):
    a, _ = _write(tmp_path, "a", {"s": {"F|gte": 3, "G": "x"}})
    b, _ = _write(tmp_path, "b", {"s": [{"F|gt": 3, "G": "x"}, {"F|gte": 3, "F|lte": 3.0, "G": "x"}]})
    assert _certified([a, b], "equivalent")


def test_comparison_on_quoted_string_is_outside(tmp_path):
    # pySigma rejects `lte: '3'` (SigmaTypeError), so RuleProof refuses it.
    a, _ = _write(tmp_path, "a", {"s": {"F|lte": "3"}})
    with pytest.raises(CERT.CertificateError):
        CERT.certify([a], "unsat")


def test_cidr_subsumption(tmp_path):
    a, _ = _write(tmp_path, "a", {"s": {"Ip|cidr": "10.1.0.0/16"}})
    b, _ = _write(tmp_path, "b", {"s": {"Ip|cidr": ["10.0.0.0/15", "192.168.0.0/16"]}})
    assert _certified([a, b], "subsumes")
    assert _certified([b, a], "subsumes") is None


def test_forged_certificate_rejected(tmp_path):
    a, _ = _write(tmp_path, "a", {"s": {"F|gt": 5}})
    b, _ = _write(tmp_path, "b", {"s": {"F|gte": 3}})
    proof = json.loads(CERT.serialize(CERT.certify([a, b], "subsumes")))
    with pytest.raises(CERT.CertificateError):
        CERT.verify(proof, [b, a], claim="subsumes")


def test_wildcard_mixed_with_numeric_is_outside(tmp_path):
    a, _ = _write(tmp_path, "a", {"s": {"F|gt": 5, "F|startswith": "1"}})
    b, _ = _write(tmp_path, "b", {"s": {"F|gte": 3}})
    with pytest.raises(CERT.CertificateError):
        CERT.certify([a, b], "subsumes")


def _random_value(rng):
    if rng.random() < 0.5:
        return rng.choice([-2, -1, 0, 1, 2, 3, 4, 5, "2.5", "0.5", "-1.5"])
    base = rng.choice(["10.0.0.0", "10.1.0.0", "10.2.0.0", "192.168.0.0", "0.0.0.0"])
    return f"{base}/{rng.choice([8, 15, 16, 24, 32])}"


def _grid():
    numbers = [str(Fraction(k, 4)) if k % 4 else str(k // 4) for k in range(-16, 32)]
    numbers = [str(float(Fraction(x))) if "/" in x else x for x in numbers]
    ips = set()
    for base in ("10.0.0.0", "10.1.0.0", "10.2.0.0", "192.168.0.0", "0.0.0.0", "255.255.255.255"):
        n = int(ipaddress.IPv4Address(base))
        for d in (-1, 0, 1, 255, 256, 65535, 65536, 2 ** 24 - 1, 2 ** 24):
            if 0 <= n + d < 2 ** 32:
                ips.add(str(ipaddress.IPv4Address(n + d)))
    return [None, "x", *numbers, *sorted(ips)]


def test_random_claims_are_sound(tmp_path):
    rng = random.Random(7)
    grid = _grid()
    checked = 0
    for i in range(120):
        dets = []
        for j in range(2):
            items = {}
            for _ in range(rng.randint(1, 2)):
                v = _random_value(rng)
                if isinstance(v, str) and "/" in v:
                    items.setdefault("Ip|cidr", []).append(v)
                else:
                    items.setdefault(f"F|{rng.choice(['lt', 'lte', 'gt', 'gte'])}", v)
            dets.append({"s": items})
        pa, da = _write(tmp_path, f"a{i}", dets[0])
        pb, db = _write(tmp_path, f"b{i}", dets[1])
        if _certified([pa, pb], "subsumes"):
            checked += 1
            for f in grid:
                for ip in grid:
                    ev = {k: v for k, v in (("F", f), ("Ip", ip)) if v is not None}
                    assert not (matcher.evaluate(da, ev) and not matcher.evaluate(db, ev)), (dets, ev)
    assert checked > 5
