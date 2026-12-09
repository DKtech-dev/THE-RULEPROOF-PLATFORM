"""E6: rerun the SQLite execution cross-check with NUMERIC column affinity.

The default cross-check stores every event value as text. pySigma compiles integer rule values
to numeric SQL comparisons (logtype=2000), which a text column never equals. With NUMERIC
affinity SQLite stores numeric-looking text as numbers, as typed telemetry stores would.
Usage: exp_xcheck_typed.py <sigma_rules_dir> <out.json> [--workers N]"""
import os
import runpy
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from ruleproof import xcheck  # noqa: E402

_original = xcheck._compare_sql


def _typed(query, rows, truth, cols, quote, register, nocase):
    typed_quote = lambda name: quote(name) + (" NUMERIC" if name in cols else "")
    return _original(query, rows, truth, cols, typed_quote, register, nocase)


xcheck._compare_sql = _typed
sys.argv[0] = os.path.join(os.path.dirname(__file__), "exp_xcheck_sqlite.py")
runpy.run_path(sys.argv[0], run_name="__main__")
