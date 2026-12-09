# Website tests

## Engine smoke test (run in CI on every site build)

```sh
cd site && npm ci && cd ..
python site/build.py --wheel ruleproof-VERSION-py3-none-any.whl --pyodide site/node_modules/pyodide
node site/tests/smoke.mjs site/_site
```

It loads the vendored Pyodide and the engine wheel the way the playground's worker does (wheel
checksum first) and checks the verdict of every playground example.

## Browser/native equivalence (`equivalence-result.json`)

The playground runs the released wheel on Pyodide 0.27.7 (CPython 3.12.7, Unicode 15.0.0, 32-bit).
This experiment checks that it gives the native engine's answers on real rule edits.

Population: every single-document detection-changing edit of the SigmaHQ history run (E10), 9,979
pairs, with the native verdict recorded in the confirmatory run (`e10o.jsonl` in the release's
evidence archive). The browser side uses the same 5-second budget.

```sh
python site/tests/export_pairs.py SIGMAHQ_CHECKOUT e10o.jsonl pairs.json --n 100000
node site/tests/run_pyodide.mjs site/node_modules/pyodide/ ruleproof-VERSION-py3-none-any.whl pairs.json browser.json
python site/tests/compare.py pairs.json browser.json site/tests/equivalence-result.json
```

`compare.py` classifies each pair as the same verdict, undetermined on one side because a time
budget ran out, undetermined on one side for another reason, or a contradiction (two different
decided verdicts), and replays every example event the browser produced through the native
matcher. The site build refuses to publish if the result records any contradiction.

Recorded result (1.0.0rc3 wheel `86bb96d5…`): 9,952 same verdict, 27 undetermined on one side
within the time budget, 0 contradictions; 8,139 browser example events replayed natively, 0
rejected. Run in Node 22 on the laptop used for the confirmatory runs (about 26 minutes).

## Browser checks

`browser_checks.mjs` drives Chrome through the playground: every example and certificate, then
the security properties (rule text and example events rendered as text, the 64 KiB cap, the
12-second hard stop with a worker that never answers, no request to another origin). It needs
`playwright-core` and a Chrome binary, so it is run by hand against a local build or the live site.
