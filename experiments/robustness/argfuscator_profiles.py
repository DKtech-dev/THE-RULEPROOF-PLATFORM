"""Build per-executable obfuscation profiles from ArgFuscator's validated models.

ArgFuscator (Wietze Beukema, https://argfuscator.net/, GPL-3.0) publishes, per Windows/Linux/
macOS executable, a machine-readable model recording which character-level command-line
transformations leave that executable's parsed arguments unchanged. Those models are validated
by their author against the real binaries. We read them at reproduction time (they are NOT
redistributed with RuleProof, which is MIT-licensed; clone ArgFuscator at the pinned commit) and
turn each model into a :class:`ruleproof.obfuscation.Profile` whose classes carry ArgFuscator as
their provenance, so every evasion witness produced under such a profile is backed by a
published, binary-validated equivalence for that specific executable.

Mapping (ArgFuscator modifier -> RuleProof obfuscation class):

    CharacterInsertion       -> char_insertion      (with the model's ignored-character set)
    QuoteInsertion           -> quote_insertion
    OptionCharSubstitution   -> option_char_substitution (with the model's option-lead set)
    RandomCase               -> random_case

Modifiers outside RuleProof's regular, substring-relevant fragment are deliberately not imported,
and are reported so the coverage gap is explicit:

    FilePathTransformer, ReorderArgs, Shorthands, Regex, UrlTransformer, Sed (homoglyphs).

``Sed`` is excluded on purpose: its homoglyph substitutions (e.g. ASCII 'a' -> superscript
modifier letters) are a *susceptibility* finding whose execution-equivalence is far more
delicate than quoting or ignored-character insertion, and importing it would risk unsound
witnesses.
"""
from __future__ import annotations
import glob, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))

from ruleproof.charset import CharSet
from ruleproof import obfuscation as ob

IMPORTED = {"CharacterInsertion", "QuoteInsertion", "OptionCharSubstitution", "RandomCase"}
SKIPPED = {"FilePathTransformer", "ReorderArgs", "Shorthands", "Regex", "UrlTransformer", "Sed"}


def _charset_from_codepoints(cps):
    ints = sorted({ord(c) if isinstance(c, str) else int(c) for c in cps})
    return CharSet([(i, i) for i in ints]) if ints else None


def _model_executable(model, fallback):
    for prof in model.get("profiles", []):
        cmd = prof.get("parameters", {}).get("command", [])
        if cmd and isinstance(cmd[0], dict) and "command" in cmd[0]:
            return str(cmd[0]["command"]).lower()
    return fallback


def _classes_from_profile(prof):
    """Return a list of RuleProof obfuscation classes for one ArgFuscator profile block."""
    mods = prof.get("parameters", {}).get("modifiers", {})
    classes = []
    present = set()
    for name, spec in mods.items():
        present.add(name)
        if name == "CharacterInsertion":
            cs = _charset_from_codepoints(spec.get("Characters", []))
            classes.append(ob.char_insertion(cs) if cs else ob.char_insertion())
        elif name == "QuoteInsertion":
            classes.append(ob.quote_insertion())
        elif name == "OptionCharSubstitution":
            leads = "".join(spec.get("OutputOptionChars", ["-", "/"]))
            classes.append(ob.option_char_substitution(leads or "-/"))
        elif name == "RandomCase":
            classes.append(ob.random_case())
    return classes, present


def load_profiles(models_dir):
    """Map executable basename (lowercased, e.g. 'certutil.exe') -> (Profile, imported, skipped).

    When a model has several profiles (OS/version variants) we take the union of their imported
    classes, which is conservative for robustness (a larger closure) and keeps witnesses valid
    for at least one validated variant.
    """
    out = {}
    for path in sorted(glob.glob(os.path.join(models_dir, "*.json"))):
        try:
            model = json.load(open(path, encoding="utf-8"))
        except Exception:
            continue
        exe = _model_executable(model, os.path.basename(path)[:-5].lower())
        classes, imported, skipped = {}, set(), set()
        for prof in model.get("profiles", []):
            cs, present = _classes_from_profile(prof)
            for c in cs:
                classes[c.name] = c
            imported |= (present & IMPORTED)
            skipped |= (present & SKIPPED)
        if classes:
            key = executable_of(exe)
            # a model's command may be a full path; key by basename, and also index the .exe form
            out[key] = (ob.Profile(f"argfuscator:{key}", tuple(classes.values())),
                        sorted(imported), sorted(skipped))
    return out


def executable_of(command: str) -> str:
    """Basename (lowercased) of the image invoked by a command line, for model lookup."""
    command = command.strip()
    if not command:
        return ""
    if command[0] == '"':
        end = command.find('"', 1)
        first = command[1:end] if end != -1 else command[1:]
    else:
        first = command.split()[0] if command.split() else ""
    base = first.replace("/", "\\").split("\\")[-1].lower()
    return base


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True, help="ArgFuscator models/ directory")
    args = ap.parse_args()
    profs = load_profiles(args.models)
    print(f"{len(profs)} executable profiles")
    for exe in list(profs)[:12]:
        _, imp, skp = profs[exe]
        print(f"  {exe:28s} imported={imp} skipped={skp}")
