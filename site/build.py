#!/usr/bin/env python3
"""Build the RuleProof website into site/_site.

Every number on the site comes from docs/assets/validation-confirmatory.json (the same file that
generates docs/validation-confirmatory.md) or from site/tests/equivalence-result.json. The
browser engine is the released wheel, recorded with its SHA-256; Pyodide and its PyYAML wheel
are copied from the pinned npm package and checked against Pyodide's own lock file.

    python site/build.py --wheel dist/ruleproof-X-py3-none-any.whl --pyodide site/node_modules/pyodide
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
SRC = SITE / "src"
SITE_URL = "https://dktech-dev.github.io/THE-RULEPROOF-PLATFORM/"
PYODIDE_VERSION = "0.27.7"
PYODIDE_FILES = ("pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json")
PYODIDE_CDN = f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE_VERSION}/full/"
DOC_IMAGES = ("social-preview.png", "architecture.svg")
BASE_PATH = "/THE-RULEPROOF-PLATFORM/"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fmt(n: int) -> str:
    return f"{n:,}"


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}%"


def version() -> str:
    text = (ROOT / "src/ruleproof/__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__ = "([^"]+)"', text).group(1)


def numbers(data: dict, equiv: dict) -> dict:
    h, c, p, r = data["history"], data["checks"], data["proxy"], data["rsac_holdout"]["ruleproof"]
    alt = [v for k, v in h["coverage_definitions"].items() if not k.startswith("A.")]
    shares = sorted(100 * v["decided"] / v["total"] for v in alt)
    st = p["tables"]["structural"]
    wrong = st["broadened | NARROWED"] + st["narrowed | BROADENED"]
    forged = c["checker2"]["forged_reordered"] + sum(v.get("rejected", 0) for k, v in c["forged_semantic"].items()
                                         if k.endswith("/ ruleproof"))
    assert c["checker2"]["forged_reordered_rejected_by_both"] == c["checker2"]["forged_reordered"]
    assert all(v.get("rejected", 0) == 500 for k, v in c["forged_semantic"].items() if "/" in k)
    decided = sum(v for k, v in h["verdicts"].items() if k != "UNDETERMINED")
    assert decided == h["coverage_definitions"][next(iter(h["coverage_definitions"]))]["decided"]
    assert r["incorrect"] == 0 and r["definitive"] + r["justified_abstention"] + r["unjustified_abstention"] == r["n"]
    return {
        "h_detection_edits": fmt(h["detection_edits"]),
        "h_decided_pct": pct(decided, h["detection_edits"]),
        "h_alt_range": f"{shares[0]:.1f} to {shares[-1]:.1f}%",
        "p_decided": fmt(p["decided"]),
        "p_structural_wrong": fmt(wrong),
        "p_ratchet_other_narrowed": fmt(p["tables"]["ratchet"]["other | NARROWED"]),
        "f_forged": fmt(forged),
        "r_correct": fmt(r["correct_definitive_strict"]),
        "r_def": fmt(r["definitive"]),
        "r_n": fmt(r["n"]),
        "r_abst_ok": fmt(r["justified_abstention"]),
        "r_abst_bad": fmt(r["unjustified_abstention"]),
        "e_pairs": fmt(equiv["pairs"]),
        "e_contradictions": fmt(equiv["contradictions"]),
        "e_same": fmt(equiv["same_verdict"]),
    }


def front_matter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text
    head, body = text[4:].split("\n---\n", 1)
    meta = {}
    for line in head.splitlines():
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip()
    return meta, body


def fill(text: str, values: dict) -> str:
    def sub(m):
        key = m.group(1)
        if key not in values:
            raise SystemExit(f"build: no value for placeholder {{{{{key}}}}}")
        return values[key]
    return re.sub(r"\{\{(\w+)\}\}", sub, text)


def svg_size(path: Path) -> tuple[int, int] | None:
    head = path.read_text(encoding="utf-8", errors="replace")[:2000]
    m = re.search(r'<svg[^>]*\bviewBox="\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)', head)
    if m:
        return round(float(m.group(1))), round(float(m.group(2)))
    w, hgt = re.search(r'<svg[^>]*\bwidth="([\d.]+)', head), re.search(r'<svg[^>]*\bheight="([\d.]+)', head)
    return (round(float(w.group(1))), round(float(hgt.group(1)))) if w and hgt else None


def fix_image_sizes(page: str, out: Path) -> str:
    def sub(m):
        tag = m.group(0)
        src = re.search(r'src="([^"]+\.svg)"', tag)
        if not src or not (out / src.group(1)).exists():
            return tag
        size = svg_size(out / src.group(1))
        if not size:
            return tag
        tag = re.sub(r'\s(width|height)="\d+"', "", tag)
        return tag.replace("<img ", f'<img width="{size[0]}" height="{size[1]}" ', 1)
    return re.sub(r"<img\b[^>]*>", sub, page)


def vendor_pyodide(source: Path, out: Path) -> None:
    dest = out / "pyodide"
    dest.mkdir(parents=True)
    pkg = json.loads((source / "package.json").read_text())
    if pkg["version"] != PYODIDE_VERSION:
        raise SystemExit(f"build: Pyodide {pkg['version']} found, {PYODIDE_VERSION} pinned")
    for name in PYODIDE_FILES:
        shutil.copy2(source / name, dest / name)
    lock = json.loads((dest / "pyodide-lock.json").read_text())
    entry = lock["packages"]["pyyaml"]
    wheel = dest / entry["file_name"]
    cached = source / entry["file_name"]
    if cached.exists():
        shutil.copy2(cached, wheel)
    else:
        with urllib.request.urlopen(PYODIDE_CDN + entry["file_name"], timeout=60) as resp:
            wheel.write_bytes(resp.read())
    if sha256(wheel) != entry["sha256"]:
        raise SystemExit("build: PyYAML wheel does not match pyodide-lock.json")


def examples() -> list:
    ex = ROOT / "examples"
    read = lambda rel: (ex / rel).read_text(encoding="utf-8")
    v1 = read("rule_v1.yml")
    lolbin = read("comparison/lolbin_exclusion.yml")
    def edit(text, old, new):
        if old not in text:
            raise SystemExit(f"build: example edit {old!r} no longer applies")
        return text.replace(old, new)

    return [
        {"key": "narrowed", "mode": "diff", "label": "Tightened image list", "a": v1, "b": read("rule_v2.yml"),
         "files": ["rule_v1.yml", "rule_v2.yml"],
         "note": "From examples/rule_v1.yml and rule_v2.yml: pwsh.exe and the dash variants of -enc were dropped."},
        {"key": "broadened", "mode": "diff", "label": "Specific rule made broad",
         "a": read("overlap/specific_cmd.yml"), "b": read("overlap/broad_cmd.yml"), "files": ["specific_cmd.yml", "broad_cmd.yml"],
         "note": "From examples/overlap. Matching is case-insensitive, so WINWORD.EXE and winword.exe agree."},
        {"key": "equivalent", "mode": "diff", "label": "Selections rewritten",
         "a": read("overlap/broad_cmd.yml"), "b": read("overlap/rewritten_broad.yml"), "files": ["broad_cmd.yml", "rewritten_broad.yml"],
         "note": "From examples/overlap. The selections were split and recombined; nothing changed."},
        {"key": "changed", "mode": "diff", "label": "Exclusion moved", "a": lolbin,
         "b": edit(lolbin, "ParentImage|endswith: '\\explorer.exe'", "ParentImage|endswith: '\\cmd.exe'"),
         "files": ["lolbin_exclusion.yml", "edited.yml"],
         "note": "The old version ignored explorer.exe children; the new one ignores cmd.exe children instead."},
        {"key": "scope", "mode": "diff", "label": "Log source changed", "a": v1,
         "b": edit(v1, "category: process_creation", "category: ps_script"), "files": ["rule_v1.yml", "edited.yml"],
         "note": "Different log sources need a field mapping to compare, so RuleProof abstains and compares the logic alone."},
        {"key": "dead", "mode": "check", "label": "Contradictory selections (dead rule)", "a": read("comparison/dead_rule.yml")},
        {"key": "swallowed", "mode": "check", "label": "Exclusion swallows the selection", "a": read("comparison/inert_selection.yml")},
        {"key": "inert", "mode": "check", "label": "Selections that never matter", "a": read("comparison/inert_alternatives.yml")},
        {"key": "healthy", "mode": "check", "label": "A rule with an exclusion", "a": lolbin},
    ]


def favicon() -> str:
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 68 68"><rect width="68" height="68" rx="15" fill="#0f1f35"/>'
            '<path d="M24 17 V51 M24 34 H49" stroke="#fff" stroke-width="6" stroke-linecap="round" fill="none"/>'
            '<circle cx="50" cy="50" r="5.4" fill="#52d7c1"/></svg>\n')


_STYLE_RULES: dict = {}


def inline_styles_to_classes(page: str, out: Path) -> str:
    """The site's security policy forbids inline style attributes, so each one becomes a class whose
    rule is written to assets/inline.css (one rule per distinct declaration list)."""
    def tag(m):
        t = m.group(0)
        decl = html.unescape(re.search(r'\sstyle="([^"]*)"', t).group(1)).strip().rstrip(";")
        name = "s-" + hashlib.sha256(decl.encode()).hexdigest()[:8]
        _STYLE_RULES[name] = decl
        t = re.sub(r'\sstyle="[^"]*"', "", t, count=1)
        if re.search(r'\sclass="', t):
            return re.sub(r'\sclass="([^"]*)"', lambda c: f' class="{c.group(1)} {name}"', t, count=1)
        return re.sub(r"(/?>)$", f' class="{name}"\\1', t, count=1)
    page = re.sub(r'<[a-zA-Z][^<>]*\sstyle="[^"]*"[^<>]*>', tag, page)
    (out / "assets/inline.css").write_text("".join(f".{k}{{{v}}}\n" for k, v in sorted(_STYLE_RULES.items())))
    return page


def fingerprint_assets(out: Path) -> None:
    """Add ?v=<content hash> to every stylesheet and script reference. GitHub Pages lets browsers
    cache files for ten minutes under their plain names, so without this a new page could load
    with an old stylesheet. Assets that reference other assets (theme.css imports fonts.css, the
    page scripts start engine-worker.js) are hashed after their references are rewritten."""
    assets = out / "assets"
    names = sorted(p.name for p in assets.iterdir() if p.suffix in (".css", ".js"))
    originals = {n: (assets / n).read_text(encoding="utf-8") for n in names}

    def rewrite(text, tags):
        for n in names:
            text = re.sub(r'((?:assets/)?' + re.escape(n) + r')(?=["\')])', lambda m: f"{m.group(1)}?v={tags[n]}", text)
        return text

    tags = {n: "" for n in names}
    for _ in range(len(names) + 1):            # settles once every reference carries its final hash
        new = {n: hashlib.sha256(rewrite(originals[n], tags).encode()).hexdigest()[:10] for n in names}
        if new == tags:
            break
        tags = new
    for n in names:
        (assets / n).write_text(rewrite(originals[n], tags), encoding="utf-8")
    for page in out.glob("*.html"):
        page.write_text(rewrite(page.read_text(encoding="utf-8"), tags), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wheel", required=True, type=Path)
    ap.add_argument("--pyodide", required=True, type=Path, help="directory of the pyodide npm package")
    ap.add_argument("--out", type=Path, default=SITE / "_site")
    a = ap.parse_args()

    ver = version()
    if not a.wheel.name.startswith(f"ruleproof-{ver}-"):
        raise SystemExit(f"build: wheel {a.wheel.name} is not RuleProof {ver}")
    data = json.loads((ROOT / "docs/assets/validation-confirmatory.json").read_text())
    equiv = json.loads((SITE / "tests/equivalence-result.json").read_text())
    e19 = json.loads((ROOT / "docs/evidence/e19-commit-disclosure.json").read_text())
    if equiv["contradictions"]:
        raise SystemExit("build: the browser engine contradicts the native engine; not publishing")

    out = a.out
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(SRC / "assets", out / "assets")
    for name in DOC_IMAGES:
        shutil.copy2(ROOT / "docs/assets" / name, out / "assets" / name)
    (out / "assets/favicon.svg").write_text(favicon())
    (out / "assets/examples.json").write_text(json.dumps(examples(), ensure_ascii=False))
    evidence = {"confirmatory": data, "browser": equiv, "version": ver}
    (out / "assets/evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, separators=(",", ":")))

    (out / "engine").mkdir()
    shutil.copy2(a.wheel, out / "engine" / a.wheel.name)
    manifest = {"wheel": a.wheel.name, "sha256": sha256(a.wheel), "version": ver, "pyodide": PYODIDE_VERSION}
    (out / "engine/engine.json").write_text(json.dumps(manifest, indent=1) + "\n")
    vendor_pyodide(a.pyodide, out)

    import tempfile
    import zipfile
    engine_dir = Path(tempfile.mkdtemp(prefix="ruleproof-engine-"))
    zipfile.ZipFile(a.wheel).extractall(engine_dir)
    sys.path.insert(0, str(engine_dir))
    os.environ["RULEPROOF_ENGINE_PATH"] = str(engine_dir)
    import render
    if not render.analyses.__file__.startswith(str(engine_dir)):
        raise SystemExit("build: the page fragments must be computed by the release wheel")
    ex = {x["key"]: x for x in examples()}
    specs = [render.specimen(ex[k]) for k in ("narrowed", "broadened", "equivalent", "changed")]
    scope = render.specimen(ex["scope"])
    (out / "assets/specimens.json").write_text(json.dumps({s["key"]: {"verdict": s["verdict"]} for s in specs + [scope]}))
    commit = os.environ.get("GITHUB_SHA") or subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                                                           capture_output=True, text=True).stdout.strip() or "unknown"
    checks = [render.check_specimen(ex[k]) for k in ("dead", "swallowed", "inert", "healthy")]
    outs = render.cli_outputs(engine_dir)
    row1, row2 = render.bento_rows(outs)
    moments = "\n".join(f'<link rel="modulepreload" href="assets/kit/moments/{m}">' for m in
                        ("moments.js", "lib.js", "counter-rolls/moment.js"))
    values = dict(numbers(data, equiv), version=ver, site_url=SITE_URL, wheel_sha256=manifest["sha256"],
                  pyodide_version=PYODIDE_VERSION, build_commit=commit, build_commit_short=commit[:7],
                  hero_window=render.hero_window(specs[0], ver), app_frame=render.app_frame(specs + [scope] + checks),
                  steps=render.steps3(specs[0]), bento_row1=row1, bento_row2=row2,
                  counters=render.counters(data, equiv), ledger_panel=render.ledger_panel(data, equiv),
                  ci_panel=render.ci_panel(outs), faq_window=render.reason_window(scope),
                  compare_cards=render.comparison_cards(render.comparison_numbers(data, json.loads((ROOT / "docs/evidence/e17-sigma-blindspot.json").read_text()))),
                  capability_table=render.capability_table(),
                  disclosure_chart=render.disclosure_chart(e19), e19_lost=f'{sum(e19["counts"]["lost"].values()):,}',
                  e19_silent=f'{e19["counts"]["lost"]["cosmetic"] + e19["counts"]["lost"]["generic"]:,}',
                  e19_silent_pct=f'{100 * (e19["counts"]["lost"]["cosmetic"] + e19["counts"]["lost"]["generic"]) / sum(e19["counts"]["lost"].values()):.1f}%',
                  e19_cosmetic=f'{e19["counts"]["lost"]["cosmetic"]:,}',
                  e19_base=f'{100 * e19["counts"]["equivalent"]["discloses"] / sum(e19["counts"]["equivalent"].values()):.1f}%',
                  ck_sample=f'{data["checks"]["checker2"]["sample"]:,}',
                  ck_unconfirmed=f'{data["checks"]["checker2"]["sample"] - data["checks"]["checker2"]["accepted"]:,}',
                  menu_relation=render.relation_svg("NARROWED", "A narrowing edit"),
                  relation_never=render.relation_svg("EMPTY", "No page in the set of pages at this address"),
                  bench="", blindspots="", derivation="", ledger=render.ledger(data, equiv))
    layout = (SRC / "_layout.html").read_text(encoding="utf-8")
    pages = []
    for page in sorted(SRC.glob("*.html")):
        if page.name.startswith("_"):
            continue
        meta, body = front_matter(page.read_text(encoding="utf-8"))
        nav = meta.get("nav", "")
        scripts = "\n".join(f'<script src="{s.strip()}" defer></script>' for s in meta.get("scripts", "").split(",") if s.strip())
        page_values = dict(values, title=html.escape(meta.get("title", "RuleProof")),
                           description=html.escape(meta.get("description", "")), path=meta.get("path", page.name),
                           scripts=scripts, content=fill(body, values))
        page_values["nav"] = nav or "page"
        page_values["preloads"] = moments if meta.get("preloads") == "moments" else ""
        page_values["nav_method"] = ""
        page_values["doc"] = "" if nav == "home" else " doc"
        for item in ("playground", "evidence", "research"):
            page_values[f"nav_{item}"] = ' aria-current="page"' if nav == item else ""
        rendered = inline_styles_to_classes(fix_image_sizes(fill(layout, page_values), out), out)
        if re.search(r"""<[^>]*\sstyle\s*=""", rendered):   # the CSP would silently drop it
            raise SystemExit(f"{page.name}: an inline style attribute survived the build")
        if page.name == "404.html":   # served for missing paths at any depth: anchor relative links
            rendered = rendered.replace("<head>\n", f'<head>\n<base href="{BASE_PATH}">\n', 1)
        if re.search(r"\{\{\w+\}\}", rendered):
            raise SystemExit(f"build: unfilled placeholder in {page.name}")
        (out / page.name).write_text(rendered, encoding="utf-8")
        if meta.get("sitemap", "yes") != "no":
            pages.append(meta.get("path", page.name))

    fingerprint_assets(out)
    (out / ".nojekyll").write_text("")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}sitemap.xml\n")
    urls = "".join(f"  <url><loc>{SITE_URL}{p}</loc></url>\n" for p in pages)
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                     '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + urls + "</urlset>\n")
    total = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"built {len(pages)} pages into {out} ({total / 1e6:.1f} MB); engine {manifest['wheel']} {manifest['sha256'][:12]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
