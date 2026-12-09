import textwrap

from sigmaoracle.rule import load_rule_text


def rule(det: str, logsource="product: windows"):
    text = "title: t\nlogsource:\n  " + logsource + "\ndetection:\n" + textwrap.indent(textwrap.dedent(det).strip("\n"), "  ") + "\n"
    r = load_rule_text(text)
    return r


def sup(det: str):
    r = rule(det)
    assert r.supported, r.unsupported
    return r
