"""Exceptions used by the oracle.

`Unsupported` means: the oracle abstains.  It is raised for anything outside the
supported domain (see DESIGN.md) *and* for malformed input; `kind` distinguishes them.
"""


class Unsupported(Exception):
    def __init__(self, reason: str, kind: str = "unsupported"):
        super().__init__(reason)
        self.reason = reason
        self.kind = kind  # "unsupported" | "malformed" | "budget"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.kind}: {self.reason}"


def malformed(reason: str) -> Unsupported:
    return Unsupported(reason, kind="malformed")


def budget(reason: str) -> Unsupported:
    return Unsupported(reason, kind="budget")
