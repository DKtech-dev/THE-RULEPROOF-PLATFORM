"""Fail if any relative Markdown link or image in the repository points at a missing file."""
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)|<img [^>]*src=\"([^\"]+)\"")
missing = []
for base, dirs, files in os.walk(ROOT):
    # installed or generated trees (site/node_modules, site/_site) are not repository content
    dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("__pycache__", "node_modules", "_site")]
    for name in files:
        if not name.endswith(".md"):
            continue
        path = os.path.join(base, name)
        for match in LINK.finditer(open(path, encoding="utf-8").read()):
            target = (match.group(1) or match.group(2)).split("#")[0]
            if not target or "://" in target or target.startswith(("mailto:", "#")):
                continue
            if not os.path.exists(os.path.normpath(os.path.join(base, target))):
                missing.append(f"{os.path.relpath(path, ROOT)} -> {target}")
print("\n".join(missing) or "all relative links resolve")
sys.exit(1 if missing else 0)
