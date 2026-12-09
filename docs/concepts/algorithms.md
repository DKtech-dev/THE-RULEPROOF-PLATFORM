# Core algorithms

## Compilation and Boolean search

The compiler builds Boolean formulas over field predicates and keyword quantifiers. It expands
condition selectors within a fixed combination limit and rejects invalid documents. Each
unsupported source occurrence has its own opaque Boolean identity. References to the same
compiled occurrence retain that identity. A contradiction can refute a branch when it holds for
every interpretation of the opaque predicates.

The solver normalizes negations and splits disjunctions. Each conjunction checks incremental
per-field constraints, then checks keyword constraints across the whole event. A branch is
satisfiable only when every conjunct has a compatible value. A disjunction is unsatisfiable
only when every alternative has an exact refutation. A refutation can remain valid when a
separate conjunct is unknown. When a branch adds constraints to an earlier unknown field,
the solver rechecks the stronger conjunction before deciding.

Before the search, every disjunction's positive text literals on one field are merged into
one union literal, and positive keyword literals likewise. For a field `x`,
`x in L1 or ... or x in Ln` holds exactly when `x` is in the union, and every text atom is false
on an absent or null field. `some field in K1 or some field in K2` holds exactly when some field
is in `K1 ∪ K2`. Each search node collects its literals first and then decides each changed
field once on its complete conjunction. Literal membership uses a hash set.

## Field theories

A field has three alternatives. Absence and explicit null are checked directly. For text, the
solver intersects positive regular languages and complements of negative languages. With
pure numeric literals, negated inequalities reverse the order relation for numeric inputs.
Nonnumeric text is an additional satisfiable alternative when every comparison is negated.

Numeric bounds use exact fractions. The strongest lower and upper endpoints define one
interval. A strict endpoint wins a tie on the same side. A lower endpoint above the upper
endpoint, or an open singleton, refutes the numeric alternative. Closed endpoints, an interior
midpoint, and offsets into unbounded tails supply exact finite decimal witnesses. Every
possible endpoint and midpoint has a denominator whose prime factors are 2 and 5. Mixed text
and numeric constraints use exact contradictions and rechecked witnesses. Any remaining
intersection is undetermined.

At a keyword leaf, every known named field must obey every negated keyword. Each positive
keyword can be assigned a fresh field satisfying that positive language and all negative
keyword constraints. This is complete because events may add arbitrarily named fields and
keyword predicates depend only on field values.

## Regular-language search

The Thompson NFAs have interval-labeled transitions plus epsilon and assertion edges. The
product determinizes each automaton lazily and unions the negative automata before taking
their complement. Elementary interval representatives preserve membership in every transition
label. For dollar assertions, newline is its own alphabet class. The product checks the
terminal newline transition with the special before-final-newline assertion enabled. The
ordinary transitions leave that assertion disabled. The terminal transition check preserves
both positive and complemented languages.

Unions of wildcard atoms are built as one prefix trie over their compiled parts. Concatenation
distributes over union, so the trie denotes the union exactly, and members that share a
leading `*` share one loop state. The excluded atoms of a conjunction form one such trie.

A subset of NFA states is universal when it contains a state in the greatest set `W` such that
each state in `W` has the accept state in its plain epsilon closure, and has a full-alphabet
transition from that closure back into `W`. Every such subset accepts every suffix, so all of
them are interned as one lazy DFA state. When the excluded union reaches that state, the product
state is dead and is pruned. This removes the exponential tracking of which excluded `contains`
patterns have already matched. A conjunction is refuted when any single positive with all
excluded languages is empty. A positive union member identical to an excluded atom is removed.
For unions of at least 64 members, a member probe first searches with each union narrowed to
one member. It uses only a `SAT` answer, which is valid because a member's language lies inside
its union.

A remaining-distance score orders the search. The score is the sum of the positive automata's lower bounds. It is not admissible, so
witnesses need not be shortest. A state can be pruned when a positive NFA has no path to
acceptance even with assertion edges treated as traversable. The complete reachable product
decides emptiness within the state budget.

## Evidence gates

The independent matcher walks the original rule with a separate condition parser,
concrete modifier evaluation, wildcard matching, Python regex and exact decimal comparisons.
A public analysis exposes SAT only after replay. Exclusion checks replay whole-rule,
shadow-rule, branch guard and profile observations. A catalogue witness must also satisfy the
level's capability bound. Only the bound can refute a level. Repair acceptance requires exact
refutations of both exclusion widening and lost detections, plus a replayed newly detected
event. Evidence-guided repair also replays the supplied confirmed benign suppressions.

See [reference semantics](semantics.md) for the supported domain and
[benchmarks](../benchmarks.md) for experimental coverage and the [release scope](../release.md) for open work.
