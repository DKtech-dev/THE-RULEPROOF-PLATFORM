"""Safe text for output: untrusted rule text may hold lone surrogates.

YAML's "\\ud800" escape yields a lone surrogate. UTF-8 cannot encode it, and `surrogateescape`
only covers U+DC80–U+DCFF (undecodable file-name bytes), so writing such a title used to abort
the whole run. Lone surrogates are shown as the escape `\\udXXX` instead; JSON and SARIF output
gets the same text so strict parsers accept it.
"""
from __future__ import annotations


def _escape_surrogates(text: str) -> str:
    if not any(0xD800 <= ord(c) <= 0xDFFF for c in text):
        return text
    out = []
    for c in text:
        code = ord(c)
        if 0xDC80 <= code <= 0xDCFF:            # an undecodable byte from a file name
            out.append(f"\\x{code - 0xDC00:02x}")
        elif 0xD800 <= code <= 0xDFFF:
            out.append(f"\\u{code:04x}")
        else:
            out.append(c)
    return "".join(out)


def printable(value) -> str:
    """Text that UTF-8 can always encode: surrogates become visible escapes."""
    return _escape_surrogates(value if isinstance(value, str) else str(value))


def json_safe(obj):
    """A copy of a JSON-like structure whose strings (and keys) contain no lone surrogates."""
    if isinstance(obj, str):
        return _escape_surrogates(obj)
    if isinstance(obj, dict):
        return {json_safe(k) if isinstance(k, str) else k: json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_safe(x) for x in obj]
    return obj
