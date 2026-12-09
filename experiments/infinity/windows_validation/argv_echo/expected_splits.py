#!/usr/bin/env python3
# -I recommended: python3 -I expected_splits.py
"""
expected_splits.py - RuleProof INFINITY question (c).

Reference implementation of the Windows CommandLineToArgvW / Microsoft C runtime
(2008+) command-line tokenisation rules, used to compute the EXPECTED argv split for
each test command line WITHOUT running Windows. run_validation.ps1 / argv_echo.exe
produce the ACTUAL splits on real Windows; they must match these.

Documented rules:
  CommandLineToArgvW:
    https://learn.microsoft.com/en-us/windows/win32/api/shellapi/nf-shellapi-commandlinetoargvw
  Parsing C command-line arguments (CRT, 2008+):
    https://learn.microsoft.com/en-us/cpp/c-language/parsing-c-command-line-arguments

Rules implemented (for arguments after argv[0]):
  * Arguments are separated by whitespace (space or tab) outside quotes.
  * 2n backslashes followed by a '"'  -> n backslashes, and the '"' is a quote delimiter
    (toggles the in-quotes state); it is NOT emitted literally.
  * (2n+1) backslashes followed by '"' -> n backslashes and a literal '"'; no toggle.
  * n backslashes NOT followed by '"'  -> n literal backslashes.
  * A '"' while in-quotes immediately followed by another '"' emits one literal '"' and
    stays in-quotes (the ""->" rule, CommandLineToArgvW / CRT 2008+).
argv[0] special rule: if it starts with '"', it runs to the next '"'; otherwise to the
first whitespace. Backslashes/quotes inside are not otherwise special.
"""
import json, os, sys

def split_argv0(s, i):
    """Parse argv[0] per the special program-name rule. Returns (token, new_index)."""
    out = []
    n = len(s)
    if i < n and s[i] == '"':
        i += 1
        while i < n and s[i] != '"':
            out.append(s[i]); i += 1
        if i < n and s[i] == '"':
            i += 1  # consume closing quote
    else:
        while i < n and s[i] not in ' \t':
            out.append(s[i]); i += 1
    return ''.join(out), i

def split_commandline(s):
    """Full CommandLineToArgvW-equivalent split, including the argv[0] rule."""
    args = []
    n = len(s)
    i = 0
    # skip leading whitespace
    while i < n and s[i] in ' \t':
        i += 1
    if i >= n:
        return args
    a0, i = split_argv0(s, i)
    args.append(a0)
    while True:
        while i < n and s[i] in ' \t':
            i += 1
        if i >= n:
            break
        tok = []
        in_quotes = False
        while i < n:
            # count backslashes
            nbs = 0
            while i < n and s[i] == '\\':
                nbs += 1; i += 1
            if i < n and s[i] == '"':
                tok.append('\\' * (nbs // 2))
                if nbs % 2 == 1:
                    tok.append('"')          # escaped literal quote
                    i += 1
                else:
                    if in_quotes and i + 1 < n and s[i + 1] == '"':
                        tok.append('"')      # "" inside quotes -> literal "
                        i += 2
                    else:
                        in_quotes = not in_quotes
                        i += 1
            else:
                tok.append('\\' * nbs)
                if i < n:
                    c = s[i]
                    if c in ' \t' and not in_quotes:
                        i += 1
                        break
                    tok.append(c); i += 1
                # loop continues; end-of-string handled by while condition
        args.append(''.join(tok))
    return args

# ---- self-test against the canonical Microsoft examples -------------------
def _selftest():
    cases = {
        r'prog "a b c" d e':            ['prog', 'a b c', 'd', 'e'],
        r'prog "ab\"c" "\\" d':         ['prog', 'ab"c', '\\', 'd'],
        r'prog a\\\b d"e f"g h':        ['prog', r'a\\\b', 'de fg', 'h'],
        r'prog a\\\"b c d':             ['prog', r'a\"b', 'c', 'd'],
        r'prog a\\\\"b c" d e':         ['prog', r'a\\b c', 'd', 'e'],
        r'prog "a""b"':                 ['prog', 'a"b'],
    }
    ok = True
    for cmd, exp in cases.items():
        got = split_commandline(cmd)
        if got != exp:
            ok = False
            print(f"SELFTEST FAIL: {cmd!r}\n  expected {exp}\n  got      {got}", file=sys.stderr)
    if not ok:
        sys.exit(1)
    print("selftest: all canonical CommandLineToArgvW examples pass", file=sys.stderr)

# ---- test command lines (harmless; argv_echo.exe just echoes) -------------
# These exercise the obfuscations ArgFuscator produces (QuoteInsertion, backslash/quote
# sequences, path slashes) plus the documented edge cases.
TEST_COMMANDLINES = [
    r'argv_echo.exe whoami /user /fo list',
    r'argv_echo.exe who"am"i /u"se"r',                     # QuoteInsertion mid-token -> collapses
    r'argv_echo.exe /fo "list"',                           # quoted value
    r'argv_echo.exe "c:\windows\temp\a.txt"',              # quoted path, single backslashes
    r'argv_echo.exe c:\\windows\\temp\\a.txt',             # doubled backslashes, unquoted
    r'argv_echo.exe "c:\temp\\" x',                        # trailing \\ before closing quote
    r'argv_echo.exe "" a',                                 # empty quoted arg
    r'argv_echo.exe "a""b" c',                             # ""->" rule
    r'argv_echo.exe a\\\"b c',                             # odd backslashes + quote
    r'argv_echo.exe ping -n 1 127.0.0.1',
    r'argv_echo.exe fi"nd"str /L RULE"PROOF" file.txt',    # QuoteInsertion on a few tokens
]

def main():
    _selftest()
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'argv_echo.expected.json')
    if len(sys.argv) > 1:
        out = sys.argv[1]
    results = []
    for cmd in TEST_COMMANDLINES:
        results.append({
            'commandline': cmd,
            'expected_argv': split_commandline(cmd),
        })
    doc = {
        'description': 'Expected CommandLineToArgvW / CRT-2008+ argv splits for the argv_echo test command lines, computed by the reference implementation in expected_splits.py.',
        'references': [
            'https://learn.microsoft.com/en-us/windows/win32/api/shellapi/nf-shellapi-commandlinetoargvw',
            'https://learn.microsoft.com/en-us/cpp/c-language/parsing-c-command-line-arguments',
        ],
        'note': 'argv_echo.exe prints argv_w (CommandLineToArgvW) and argv_crt (CRT wmain). Both should equal expected_argv[1:] for these cases; argv[0] handling can differ for exotic program-name quoting, which these cases avoid.',
        'cases': results,
    }
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(doc, f, indent=2, ensure_ascii=False)
    print(f"wrote {out}: {len(results)} command lines")

if __name__ == '__main__':
    main()
