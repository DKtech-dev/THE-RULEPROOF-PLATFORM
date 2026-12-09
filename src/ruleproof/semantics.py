"""Versioned event domains shared by the solver and independent matcher."""

SCALAR = "scalar-v1"
INDEXED_VALUES = "indexed-values-v1"
PROFILES = (SCALAR, INDEXED_VALUES)


def require_profile(profile):
    if profile not in PROFILES:
        raise ValueError(f"unknown semantic profile {profile!r}")
    return profile
