from decimal import Decimal

import pytest

from sigmaoracle.errors import Unsupported
from sigmaoracle.yamlload import Ambiguous, YBool, YDec, YInt, classify_plain, load_yaml_text


@pytest.mark.parametrize("text", ["010", "yes", "1e3", "1_000", "0o17", "1:30", "+5", "-0", "True",
                                  "NO", "on", "0x10", "0b101", ".5", "1.", "1.0e+3", ".inf", ".nan",
                                  "2024-01-01", "=", "<<", "12345678901234567890.5", "0777", "-09"])
def test_ambiguous_plain_scalars(text):
    assert isinstance(classify_plain(text), Ambiguous)


def test_plain_types():
    assert classify_plain("00000429") == "00000429"
    assert classify_plain("09") == "09"
    assert classify_plain("4688") == YInt(4688, "4688")
    assert classify_plain("-7") == YInt(-7, "-7")
    assert classify_plain("true") == YBool(True)
    assert classify_plain("false") == YBool(False)
    assert classify_plain("1.50") == YDec("1.50", Decimal("1.50"))
    assert classify_plain("null") is None and classify_plain("~") is None and classify_plain("") is None
    assert classify_plain("cmd.exe") == "cmd.exe"
    assert classify_plain("10.0.0.0/8") == "10.0.0.0/8"


def test_quoted_are_strings():
    d = load_yaml_text("a: '010'\nb: \"yes\"\nc: |\n  x\n")
    assert d == {"a": "010", "b": "yes", "c": "x\n"}


@pytest.mark.parametrize("text", ["a: 1\na: 2\n", "a: &x 1\nb: *x\n", "a: !!str 1\n",
                                  "---\na: 1\n---\nb: 2\n", "a: [\n", "1: x\n"])
def test_rejected_documents(text):
    with pytest.raises(Unsupported):
        load_yaml_text(text)
