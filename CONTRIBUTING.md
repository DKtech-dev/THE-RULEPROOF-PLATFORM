# Contributing

Thanks for helping. A few rules keep RuleProof trustworthy.

## Setup

```bash
python -m venv .venv && .venv/bin/pip install -e '.[test,xcheck]'
.venv/bin/python -m pytest -q
```

## Ground rules

- **Never approximate.** A new Sigma construct is either modelled exactly, on both the engine
  side and the matcher side, or it becomes an unsupported predicate with a reason.
- **Every bug fix comes with a regression test**, ideally the smallest rule and event that show
  it.
- **Changes to `sigma.py`, `solver.py`, `product.py`, `regex.py`, `matcher.py` or `certificate.py`**
  must keep the Z3 differential, the pySigma tests and the harnesses in `experiments/harness/`
  free of counterexamples. Run them before opening a pull request:

  ```bash
  .venv/bin/python experiments/harness/fuzz.py 1 400
  .venv/bin/python experiments/harness/rxfuzz.py 11 700
  .venv/bin/python experiments/harness/certfuzz.py 1 300 --wild
  ```

- **Profiles are data.** A change to `profiles/*.yml` needs a comment explaining why a level
  can or cannot produce a value. A capability bound needs a stated assumption.
- **Documentation claims need a measurement.** If a number goes into the README, the run that
  produced it goes into [docs/benchmarks.md](docs/benchmarks.md).

Run `python scripts/check_links.py` after moving documents and `python scripts/check_claims.py`
after changing a published number. Figures are generated, never edited: `scripts/render_figures.py`
renders the earlier benchmarks and `scripts/render_validation_figures.py` the 1.0.0rc3 validation
charts. The separately written oracle in `independent/oracle` has its own test suite
(`python -m pytest -q tests` in that directory); it must not import RuleProof.
