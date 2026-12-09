"""Search identifiers outside the condition token charset, reached through a pattern.
SigmaHQ proc_creation_win_dotnet_arbitrary_dll_csproj_execution.yml had `filter_optional_notepad++`
under `not 1 of filter_optional_*`; pySigma accepts it."""
from ruleproof import matcher
from ruleproof.analyses import check, diff
from ruleproof.sigma import compile_rule, load_yaml_docs

TEXT = """title: t
logsource: {product: windows, category: process_creation}
detection:
  selection:
    Image|endswith: '\\\\dotnet.exe'
  filter_optional_notepad++:
    ParentImage|endswith: '\\\\notepad++.exe'
  condition: selection and not 1 of filter_optional_*
"""


def test_pattern_reaches_identifier_with_special_characters():
    doc = load_yaml_docs(TEXT)[0]
    r = compile_rule(doc)
    assert r.ok, r.error
    assert matcher.evaluate(doc, {"Image": "C:\\dotnet.exe", "ParentImage": "C:\\notepad++.exe"}) is False
    assert matcher.evaluate(doc, {"Image": "C:\\dotnet.exe", "ParentImage": "C:\\x.exe"}) is True
    renamed = compile_rule(load_yaml_docs(TEXT.replace("filter_optional_notepad++:", "filter_optional_notepadplus_plus:"))[0])
    assert diff(r, renamed)["verdict"] == "EQUIVALENT"


def test_whitespace_and_pipe_names_still_refused():
    assert "invalid search identifier" in compile_rule(load_yaml_docs(TEXT.replace("filter_optional_notepad++:", "filter_optional_note pad:"))[0]).error
    out = check(compile_rule(load_yaml_docs(TEXT.replace("notepad++:", "x|y z:"))[0]))
    assert out["rule_satisfiable"]["status"] == "UNKNOWN"
