import re
from decimal import Decimal

from hypothesis import given, settings, strategies as st

from sigmaoracle import ir, numeric
from sigmaoracle.matcher import num_compare, is_ambiguous_number, cidr_match

canon = st.from_regex(re.compile(r"-?(0|[1-9][0-9]{0,3})(\.[0-9]{1,4})?\Z"), fullmatch=True)
bounds = st.decimals(min_value=-2000, max_value=2000, places=3, allow_nan=False, allow_infinity=False)


@settings(max_examples=300, deadline=None)
@given(bounds, st.lists(canon, min_size=1, max_size=20), st.sampled_from(["lt", "lte", "gt", "gte"]))
def test_compare_language_exact(b, xs, op):
    rx = re.compile(ir.to_python_regex(numeric.compare_language(op, b)), re.DOTALL)
    for x in xs:
        expect = num_compare(op, x, b)
        assert expect is not None
        assert (rx.fullmatch(x) is not None) == expect, (op, b, x)


def test_compare_language_edges():
    for b in [Decimal(0), Decimal("0.0"), Decimal("5"), Decimal("-5"), Decimal("0.05"), Decimal("10.5"), Decimal("-0.001")]:
        for op in ["lt", "lte", "gt", "gte"]:
            rx = re.compile(ir.to_python_regex(numeric.compare_language(op, b)), re.DOTALL)
            for x in ["0", "-0", "0.0", "-0.0", "5", "5.0", "5.00", "-5", "4.999", "5.001", "10", "10.5",
                      "10.50", "0.05", "0.050", "-0.001", "-0.0010", "100", "9", "0.04", "-0.002"]:
                assert (rx.fullmatch(x) is not None) == num_compare(op, x, b), (op, b, x)


def test_canonical_and_ambiguous():
    assert not is_ambiguous_number("abc")
    for x in ["+5", "05", "1e3", ".5", "5.", " 5", "inf", "NaN", "٥", "0x10", "1_000"]:
        assert is_ambiguous_number(x), x
    for x in ["5", "-5", "0.5", "-0"]:
        assert not is_ambiguous_number(x)


def test_cidr_matcher():
    assert cidr_match("10.0.0.0/8", "10.255.0.1")
    assert not cidr_match("10.0.0.0/8", "010.0.0.1")
    assert not cidr_match("10.0.0.0/8", "10.0.0.256")
    assert not cidr_match("10.0.0.0/8", "11.0.0.1")
    assert cidr_match("172.16.0.0/12", "172.31.255.255") and not cidr_match("172.16.0.0/12", "172.32.0.0")


@settings(max_examples=200, deadline=None)
@given(st.integers(0, 2**32 - 1), st.integers(0, 32), st.lists(st.integers(0, 2**32 - 1), max_size=10))
def test_cidr_language_exact(addr, plen, probes):
    import ipaddress
    net = ipaddress.IPv4Network((addr, plen), strict=False)
    rx = re.compile(ir.to_python_regex(numeric.cidr_language(net.with_prefixlen)), re.DOTALL)
    probes = probes + [int(net.network_address), int(net.broadcast_address)]
    for p in probes:
        s = str(ipaddress.IPv4Address(p))
        assert (rx.fullmatch(s) is not None) == cidr_match(net.with_prefixlen, s)
