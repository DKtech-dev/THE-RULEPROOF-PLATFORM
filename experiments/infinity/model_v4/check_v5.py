#!/usr/bin/env python3
"""E12 membership check against model v5 (registry V5; see model_v5.py). Same inputs and output
format as ../t25_conformance/check_membership.py and check_v4.py; over_ii / over_i / exact are
computed by v5. Originals outside D4' (D4 without U+1E9E, amendment A2) are counted as out of domain."""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "t25_conformance"))
import model_v5 as m5  # noqa: E402
import check_membership as cm  # noqa: E402

_orig_check = cm.af.ToolProfile.check_domain


def check_domain4(self, command, tokens=None):
    if not m5.in_domain5(command):
        raise cm.af.OutOfDomain("v5: outside D4' (multi-character upper case, or U+1E9E)")
    return _orig_check(self, command, tokens)


cm.af.ToolProfile.check_domain = check_domain4
cm.ag.GlobalModel = m5.GlobalModelV5
cm.af.ToolProfile.generates = lambda self, c, x: m5.generates5(self, c, x)

if __name__ == "__main__":
    cm.main()
