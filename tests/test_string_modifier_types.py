"""String modifiers on numbers and Booleans are unsupported: pySigma 2.x raises SigmaTypeError
("incompatible to value type"), so the rule never deploys there, and RSigma 0.28 never matches
it. Found by E16 on SigmaHQ file_change_win_2022_timestomping.yml (`startswith: 202`)."""
import pytest

from ruleproof import matcher
from ruleproof.analyses import check
from ruleproof.sigma import compile_rule, load_yaml_docs


def _rule(item):
    return compile_rule(load_yaml_docs("title: t\nlogsource: {product: windows}\ndetection:\n"
                                       f"  sel:\n    {item}\n  condition: sel\n")[0])


@pytest.mark.parametrize("item", ["F|startswith: 202", "F|contains: true", "F|endswith: 2.5",
                                  "F|windash: 7", "F|base64: 202", "F|cased: 202",
                                  "F|contains|all: [1, 2]"])
def test_string_modifier_on_non_string_is_unsupported(item):
    out = check(_rule(item))["rule_satisfiable"]
    assert out["status"] == "UNKNOWN"
    assert "pySigma rejects it" in out["reasons"][0]
    assert matcher.evaluate(_rule(item).doc, {"F": "202"}) is None


@pytest.mark.parametrize("item", ["F|startswith: '202'", "F: 202", "F|all: [1, 1]", "F|gt: 202"])
def test_quoted_strings_and_plain_numbers_still_decided(item):
    assert check(_rule(item))["rule_satisfiable"]["status"] == "SAT"
