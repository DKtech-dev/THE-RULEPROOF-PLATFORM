"""Build release artifacts from a commit and check that a second build is byte-identical.

Steps: export the commit twice with `git archive` into fresh directories, build the sdist and
wheel in each with SOURCE_DATE_EPOCH set to the commit time, compare the artifacts byte for
byte, then write SHA256SUMS, a CycloneDX 1.5 SBOM and a provenance record next to them.

Usage: python scripts/release.py [--commit HEAD] [--out release/<version>]
Nothing is uploaded or signed; publication needs separate authorization.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True, text=True).stdout.strip()


def build(commit, workdir, epoch):
    src = workdir / "src"
    src.mkdir()
    # tar.umask fixes the archive's file modes (git's default 0002 leaves group-writable modes that a
    # root extraction keeps and a user extraction strips, which changes the sdist).
    archive = subprocess.run(["git", "-C", str(ROOT), "-c", "tar.umask=0022", "archive", "--format=tar", commit],
                             check=True, capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(src)], input=archive, check=True)
    env = dict(os.environ, SOURCE_DATE_EPOCH=str(epoch), PYTHONHASHSEED="0")
    subprocess.run([sys.executable, "-m", "build", "--outdir", str(workdir / "dist"), str(src)],
                   check=True, capture_output=True, env=env)
    artifacts = sorted((workdir / "dist").iterdir())
    for path in artifacts:
        if path.name.endswith(".tar.gz"):
            normalize_sdist(path, epoch)
    return artifacts


def normalize_sdist(path, epoch):
    """Rewrite an sdist deterministically: setuptools records build-time mtimes in PAX headers
    for generated files, and gzip stores its own timestamp. Contents and order are unchanged."""
    import gzip
    import io
    import tarfile
    with tarfile.open(path, "r:gz") as source:
        members = [(m, source.extractfile(m).read() if m.isfile() else None) for m in source.getmembers()]
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.USTAR_FORMAT) as target:
        for member, data in members:
            member.mtime, member.uid, member.gid, member.uname, member.gname = epoch, 0, 0, "", ""
            member.pax_headers = {}
            target.addfile(member, io.BytesIO(data) if data is not None else None)
    with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as stream:
        stream.write(buffer.getvalue())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", default="HEAD")
    ap.add_argument("--out")
    args = ap.parse_args()
    commit = git("rev-parse", args.commit + "^{commit}")
    if git("status", "--porcelain", "--untracked-files=no") and args.commit == "HEAD":
        print("note: the working tree has uncommitted changes; artifacts are built from the commit only")
    epoch = int(git("show", "-s", "--format=%ct", commit))
    project = tomllib.loads(git("show", f"{commit}:pyproject.toml"))["project"]
    version = project["version"]
    out = Path(args.out or ROOT / "release" / version)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
        a, b = build(commit, Path(first), epoch), build(commit, Path(second), epoch)
        reproducible = {p.name: digest(p) == digest(q) for p, q in zip(a, b)}
        for path in a:
            shutil.copy2(path, out / path.name)
    artifacts = sorted(p for p in out.iterdir() if p.suffix in (".whl", ".gz"))
    sums = {p.name: digest(p) for p in artifacts}
    (out / "SHA256SUMS").write_text("".join(f"{h}  {n}\n" for n, h in sums.items()))
    sbom = {
        "bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
        "serialNumber": f"urn:uuid:{sha256((commit + version).encode()).hexdigest()[:8]}-0000-4000-8000-"
                        f"{sha256(commit.encode()).hexdigest()[:12]}",
        "metadata": {"timestamp": subprocess.run(["date", "-u", "-d", f"@{epoch}", "+%Y-%m-%dT%H:%M:%SZ"],
                                                 capture_output=True, text=True).stdout.strip(),
                     "component": {"type": "application", "name": project["name"], "version": version,
                                   "purl": f"pkg:pypi/{project['name']}@{version}",
                                   "licenses": [{"license": {"id": project["license"]}}],
                                   "hashes": [{"alg": "SHA-256", "content": h} for h in sums.values()]}},
        "components": [{"type": "library", "name": dep.split(">")[0].split("<")[0].split("=")[0].strip(),
                        "description": f"runtime requirement {dep}", "scope": "required"}
                       for dep in project.get("dependencies", [])],
    }
    (out / "sbom.cdx.json").write_text(json.dumps(sbom, indent=2) + "\n")
    provenance = {
        "commit": commit, "version": version, "source_date_epoch": epoch,
        "builder": {"python": platform.python_version(), "platform": platform.platform(),
                    # "build --version" also prints its install path; keep only name and version.
                    "build": " ".join(subprocess.run([sys.executable, "-m", "build", "--version"], capture_output=True,
                                                     text=True).stdout.split()[:2])},
        "artifacts": sums, "reproducible_second_build": reproducible,
        "statement": "Built locally from git archive of the commit. Not signed and not published. "
                     "No SLSA level is claimed.",
    }
    (out / "provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
    print(json.dumps({"out": str(out), "reproducible": reproducible, "sha256": sums}, indent=2))
    return 0 if all(reproducible.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
