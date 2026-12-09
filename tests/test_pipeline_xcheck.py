import pytest

from ruleproof import pipeline
from ruleproof.xcheck import one


def test_real_pysigma_pipeline_agrees_on_mapped_sqlite_rows(tmp_path):
    pytest.importorskip("sigma.backends.sqlite.strict")
    example = tmp_path / "example.yml"
    example.write_text("""title: Harmless color fixture
logsource: {category: process_creation, product: windows}
detection:
  s: {Color|startswith: bl}
  e: {Size|gt: 4}
  condition: s and e
""")
    mapping = tmp_path / "map.yml"
    mapping.write_text("""name: Sample field mapping
transformations:
  - type: field_name_mapping
    mapping: {Color: Label, Size: Amount}
  - type: field_name_mapping
    mapping: {Label: DisplayName}
""")
    config = pipeline.load(mapping)
    row, = one(example, pipeline=config)
    assert row["pipeline_sha256"] == config[1]
    assert row["portable"]["compared"] >= 2
    assert row["portable"]["disagreements"] == 0
    assert row["unicode"]["disagreements"] == 0


@pytest.mark.parametrize("clause", [
    "type: add_condition", "type: field_name_mapping\n    mapping: {F: [G, H]}",
    "type: field_name_mapping\n    mapping: {F: G}\n    rule_conditions: []",
])
def test_pipeline_declines_transformations_outside_scope(tmp_path, clause):
    path = tmp_path / "pipeline.yml"
    path.write_text(f"transformations:\n  - {clause}\n")
    with pytest.raises(ValueError, match="pipeline"):
        pipeline.load(path)
