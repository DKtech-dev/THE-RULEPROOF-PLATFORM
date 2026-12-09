#!/usr/bin/env python3
"""E12 membership check against model v6 (registry F-ORD; see model_v6.py): v5 composed in the
profile file's order. Same interface and output as check_v5.py."""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "t25_conformance"))
import model_v6 as m6  # noqa: E402
m6.enable()
import check_v5  # noqa: E402,F401  (applies the v5 patches to check_membership)
import check_membership as cm  # noqa: E402

if __name__ == "__main__":
    cm.main()
