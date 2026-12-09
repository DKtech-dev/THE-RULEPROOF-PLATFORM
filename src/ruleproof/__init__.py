"""RuleProof: exact, witness-backed static analysis of Sigma detection rules."""
__version__ = "1.0.0rc3"


def clear_caches(*, matcher_patterns=True):
    """Drop process-wide caches (compiled NFAs, lazy DFAs, field results and, unless
    matcher_patterns is False, matcher patterns). Results never depend on the caches; call this
    between rules to bound memory on large corpora."""
    from . import sigma, product, solver, matcher
    for c in (sigma._NFA_CACHE, product._DFA, product._UNION, solver._FIELD_CACHE, solver._UNION_CACHE):
        c.clear()
    if matcher_patterns:
        matcher._cached_patterns.cache_clear()
        matcher._keyword_pattern.cache_clear()
