"""Text output survives a legacy code page (Windows redirects stdout with cp1252)."""
import io
import sys

from ruleproof import cli


def test_text_output_with_cp1252_stdout(tmp_path, monkeypatch):
    rule = tmp_path / "r.yml"
    rule.write_text("title: Homoglyph Μ ―\nlogsource: {product: windows}\n"
                    "detection:\n  sel:\n    F: x\n  condition: sel\n", encoding="utf-8")
    raw = io.BytesIO()
    legacy = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stdout", legacy)
    code = cli.main(["check", str(rule)])
    legacy.flush()
    assert code == 0
    assert "Homoglyph Μ ―" in raw.getvalue().decode("utf-8")
