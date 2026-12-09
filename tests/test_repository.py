"""Repository hygiene: documentation links resolve and README figures exist and are current."""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")


def test_every_relative_documentation_link_resolves():
    result = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "check_links.py")],
                            capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert result.returncode == 0, result.stdout


def test_readme_figures_exist_and_benchmark_data_is_consistent():
    readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    images = re.findall(r'src="(docs/assets/[^"]+)"', readme)
    assert len(images) >= 6
    for image in images:
        path = os.path.join(ROOT, image)
        assert os.path.getsize(path) > 500
        with open(path, "rb") as stream:
            head = stream.read(8)
        assert head.lstrip().startswith(b"<svg") or head == b"\x89PNG\r\n\x1a\n", image
    data = json.load(open(os.path.join(ROOT, "docs", "assets", "benchmarks.json")))
    assert data["certificates"]["after"] / data["certificates"]["rules"] * 100 == pytest_approx(data["certificates"]["after_pct"])
    for group in data["repair"]["groups"]:
        assert group["reviewed"] <= group["legacy"]


def pytest_approx(value):
    import pytest
    return pytest.approx(value, abs=0.05)
