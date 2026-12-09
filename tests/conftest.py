import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest


@pytest.fixture(autouse=True)
def _cold_caches():
    """Every test starts with RuleProof's module-level caches empty.

    A cached result left by an earlier test, or inherited by a process forked from one that already
    ran the suite (as mutation testing does), would otherwise stand in for running the code under
    test, and the test would pass without exercising it."""
    import ruleproof
    ruleproof.clear_caches()          # the solver's and compiler's dictionary caches
    for name, module in list(sys.modules.items()):
        if name == "ruleproof" or name.startswith("ruleproof."):
            for value in list(vars(module).values()):
                clear = getattr(value, "cache_clear", None)
                if callable(clear):
                    clear()           # every functools.lru_cache
    yield
