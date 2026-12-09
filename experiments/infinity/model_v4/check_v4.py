#!/usr/bin/env python3
"""E12 membership check against model v4 (see model_v4.py); same inputs and output format as
../t25_conformance/check_membership.py, with over_ii / over_i / exact computed by v4. Originals
outside D4 are counted as out of domain."""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "t25_conformance"))
import model_v4 as m4  # noqa: E402
import check_membership as cm  # noqa: E402

_orig_check = cm.af.ToolProfile.check_domain


def check_domain4(self, command, tokens=None):
    if not m4.in_domain4(command):
        raise cm.af.OutOfDomain("v4: multi-character upper case")
    return _orig_check(self, command, tokens)


cm.af.ToolProfile.check_domain = check_domain4
cm.ag.GlobalModel = m4.GlobalModelV4
cm.af.ToolProfile.generates = lambda self, c, x: m4.generates4(self, c, x)

if __name__ == "__main__":
    cm.main()
