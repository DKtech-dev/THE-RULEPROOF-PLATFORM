import sys, random, re, itertools
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'src'))
from ruleproof.sigma import Atom, atom_nfa, compile_value
from ruleproof.regex import Unsupported
from ruleproof.product import search
from ruleproof import clear_caches
ALPHA = ["a", "b", "A", "\n", "0", "-", "K"]
STRS = [""] + ["".join(t) for n in range(1, 5) for t in itertools.product(ALPHA, repeat=n)]
def rx(r, d=0):
    x = r.random()
    if d > 3 or x < 0.3:
        return r.choice(["a", "b", "A", ".", "\\n", "\\d", "\\w", "\\W", "\\s", "[ab]", "[^a]", "[a-b]", "[^\\n]", "\\-", "-", "[A-a]", "\\x41", "\\101", "\\0"])
    if x < 0.4: return r.choice(["^", "$", "\\A", "\\Z"])
    if x < 0.55: return rx(r, d+1) + rx(r, d+1)
    if x < 0.65: return "(?:" + rx(r, d+1) + "|" + rx(r, d+1) + ")"
    if x < 0.8: return "(?:" + rx(r, d+1) + ")" + r.choice(["*", "+", "?", "{2}", "{0,2}", "{1,}", "*?", "{,1}"])
    if x < 0.85: return "(?i:" + rx(r, d+1) + ")"
    return "(" + rx(r, d+1) + ")"
def main(seed, n):
    r = random.Random(seed); bad = 0; tested = 0; unsat = 0
    for it in range(n):
        atoms = []
        for _ in range(r.randint(1, 3)):
            if r.random() < 0.5:
                pat = rx(r); flags = r.choice([(False, False), (True, False), (False, True)])
                try: re.compile(pat, re.ASCII | (re.I if flags[0] else 0) | (re.S if flags[1] else 0))
                except re.error: continue
                a = Atom("F", "regex", (pat, flags[0], flags[1]), pat)
                py = re.compile(pat, re.ASCII | (re.I if flags[0] else 0) | (re.S if flags[1] else 0))
                fn = lambda s, py=py: py.search(s) is not None
            else:
                v = r.choice(["a*", "*b", "?", "a?b", "*-*", "A", "k", "*\n", "a", ""])
                mods = r.choice([[], ["cased"], ["windash"], ["contains"]])
                f = compile_value("F", mods, v, "F")
                if f[0] != "atom": continue
                a = f[1]
                import ruleproof.matcher as M
                doc = {"detection": {"s": {"|".join(["F"] + mods): v}, "condition": "s"}}
                fn = lambda s, doc=doc: M.evaluate(doc, {"F": s})
            try: atom_nfa(a)
            except Unsupported: continue
            atoms.append((a, r.random() < 0.6, fn))
        if not atoms: continue
        # NFA membership vs reference
        for a, _, fn in atoms:
            nfa = atom_nfa(a)
            for s in STRS:
                if nfa.accepts(s) != fn(s):
                    bad += 1; print("MEMBER", repr(a.payload), repr(s), nfa.accepts(s), fn(s)); break
        pos = [atom_nfa(a) for a, p, _ in atoms if p]; neg = [atom_nfa(a) for a, p, _ in atoms if not p]
        st, w = search(pos, neg, 200000)
        tested += 1
        ok = lambda s: all(fn(s) == p for _, p, fn in atoms)
        if st == "SAT":
            if not ok(w): bad += 1; print("BADWIT", [(x.payload, p) for x, p, _ in atoms], repr(w))
        elif st == "UNSAT":
            unsat += 1
            for s in STRS:
                if ok(s): bad += 1; print("FALSE UNSAT", [(x.payload, p) for x, p, _ in atoms], repr(s)); break
        if it % 200 == 0: clear_caches()
    print(seed, "tested", tested, "unsat", unsat, "bad", bad)
main(int(sys.argv[1]), int(sys.argv[2]))
