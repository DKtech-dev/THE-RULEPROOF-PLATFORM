/*
 * argv_echo.c - RuleProof INFINITY, question (c): Windows command-line tokenisation fixture.
 *
 * Prints, as JSON, three views of how its own command line was parsed:
 *   1. raw       : GetCommandLineW()                     (the single string the OS passes)
 *   2. argv_w    : CommandLineToArgvW(GetCommandLineW()) (the shell32 splitter - what most
 *                  Windows programs that call it see, and what ArgFuscator must stay faithful to)
 *   3. argv_crt  : the wmain() argv built by the Microsoft C runtime (2008+ parsing rules)
 *
 * Comparing views 2 and 3 against the EXPECTED splits (argv_echo.expected.json, computed by
 * expected_splits.py using the documented rules) tells us whether an obfuscated variant
 * tokenises to the same argument vector as the original - the core of (c).
 *
 * Output is UTF-8 JSON on stdout. Read-only; no files, no network.
 *
 * Build (choose one):
 *   MSVC:  cl /nologo /utf-8 /W4 argv_echo.c shell32.lib
 *   MinGW: x86_64-w64-mingw32-gcc -municode -O2 -o argv_echo.exe argv_echo.c -lshell32
 *
 * The CRT argv parsing rules are documented at:
 *   https://learn.microsoft.com/en-us/cpp/c-language/parsing-c-command-line-arguments
 * CommandLineToArgvW is documented at:
 *   https://learn.microsoft.com/en-us/windows/win32/api/shellapi/nf-shellapi-commandlinetoargvw
 */
#include <windows.h>
#include <shellapi.h>
#include <stdio.h>
#include <wchar.h>

/* Print a wide string as a JSON-escaped UTF-8 string literal (incl. surrounding quotes). */
static void print_json_wstr(const wchar_t *w) {
    putchar('"');
    for (; *w; ++w) {
        wchar_t c = *w;
        switch (c) {
            case L'"':  fputs("\\\"", stdout); break;
            case L'\\': fputs("\\\\", stdout); break;
            case L'\b': fputs("\\b", stdout); break;
            case L'\f': fputs("\\f", stdout); break;
            case L'\n': fputs("\\n", stdout); break;
            case L'\r': fputs("\\r", stdout); break;
            case L'\t': fputs("\\t", stdout); break;
            default:
                if (c < 0x20) {
                    printf("\\u%04x", (unsigned)c);
                } else {
                    /* Emit the UTF-16 unit as \uXXXX to keep output pure-ASCII and unambiguous. */
                    printf("\\u%04x", (unsigned)c);
                }
        }
    }
    putchar('"');
}

int wmain(int argc, wchar_t **argv) {
    /* Make stdout binary so our hand-rolled UTF-8/ASCII JSON is not mangled. */
    fflush(stdout);

    const wchar_t *raw = GetCommandLineW();

    int wargc = 0;
    wchar_t **wargv = CommandLineToArgvW(raw, &wargc);

    fputs("{\n", stdout);

    fputs("  \"raw\": ", stdout);
    print_json_wstr(raw);
    fputs(",\n", stdout);

    fputs("  \"argv_w\": [", stdout);
    for (int i = 0; i < wargc; ++i) {
        if (i) fputs(", ", stdout);
        print_json_wstr(wargv[i]);
    }
    fputs("],\n", stdout);

    printf("  \"argv_w_count\": %d,\n", wargc);

    fputs("  \"argv_crt\": [", stdout);
    for (int i = 0; i < argc; ++i) {
        if (i) fputs(", ", stdout);
        print_json_wstr(argv[i]);
    }
    fputs("],\n", stdout);

    printf("  \"argv_crt_count\": %d\n", argc);

    fputs("}\n", stdout);

    if (wargv) LocalFree(wargv);
    return 0;
}
