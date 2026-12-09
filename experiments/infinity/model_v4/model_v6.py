"""Model v6 (registry F-ORD, item 2): v5 with the modifiers composed in the profile file's order,
which is the order ArgFuscator's UI applies after loading a profile (src/Types/Json.ts,
ApplyTemplate: moveItem(..., i++); code.ts applies checked options in document order).

`enable()` patches ToolProfile.ordered to return the profile's modifiers in file order. Call it
before any model is loaded or built: transducers and global models are cached per profile.
Frozen code is not edited.

v5's SHIFT stage stays sound when modifiers follow Sed. SHIFT's image contains every real Sed
output on the token: the prefix before the first expanding character, followed by anything.
Every later stage is a sound over-approximation on all inputs, and images are monotone, so the
composition still contains the real outputs. v5's assertion that no modifier follows Sed was
only true of the alphabetical order. In v6 mode it is replaced by this argument
(check_assumptions keeps the Find-character conditions).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "src"))

import model_v5 as m5  # noqa: E402
from ruleproof import argfuscator as af  # noqa: E402

_ENABLED = False


def file_order(self) -> list:
    """The enabled modifiers in the profile file's order (the UI's default after loading)."""
    return list(self.modifiers)


def enable():
    global _ENABLED
    af.ToolProfile.ordered = file_order
    m5.AFTER_SED = ()            # the argument above replaces v5's ordering assertion
    _ENABLED = True


GlobalModelV6 = m5.GlobalModelV5
closure6 = m5.closure5
generates6 = m5.generates5
