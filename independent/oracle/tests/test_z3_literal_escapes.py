"""Regression: z3.StringVal interprets \\uXXXX / \\u{..} escapes; rule literals must not be."""
import pytest

z3 = pytest.importorskip("z3")

from sigmaoracle.smt import _z3_literal  # noqa: E402
from sigmaoracle.decide import relation  # noqa: E402
from sigmaoracle.rule import load_rule_text  # noqa: E402


@pytest.mark.parametrize("text", ["\\u202e", "\\u{41}", "a\\u00e9x", "\\\\u0041", "\u202e", "\\", "\U0001F600", ""])
def test_literal_length_is_preserved(text):
    assert z3.simplify(z3.Length(_z3_literal(text))).as_long() == len(text)


RULE = """title: t
logsource: {product: windows, category: process_creation}
detection:
  selection:
    CommandLine|contains:
%s
  condition: selection
"""


def test_backslash_u_text_is_not_the_escaped_character():
    # SigmaHQ d4d12bdd (proc_creation_win_susp_right_to_left_override.yml): adding the real
    # U+202E to a list that already had the text '\\u202e' broadens the rule.
    a = load_rule_text(RULE % "      - '\\u202e'\n      - '[U+202E]'")
    b = load_rule_text(RULE % "      - '\\u202e'\n      - '[U+202E]'\n      - '\u202e'")
    r = relation(a, b, ("z3",), 5.0)
    assert r["directions"]["B_and_not_A"]["status"] == "sat"
    assert r["directions"]["A_and_not_B"]["status"] == "unsat"
