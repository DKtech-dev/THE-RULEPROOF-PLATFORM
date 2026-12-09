# Reproducing the results

Everything below runs offline once the public inputs are downloaded. Use fresh output paths.
Timing figures depend on the machine and on its load, so compare versions on the same machine
and prefer the per-rule comparison over totals.

## Install and test

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[test,xcheck,evtx]'
.venv/bin/python -m pytest -q
```

`test` installs pytest and Z3, `xcheck` installs pySigma and its SQLite backend, and `evtx`
installs the EVTX converter used for the benign telemetry.

## Inputs

```bash
git clone https://github.com/SigmaHQ/sigma.git /tmp/sigma
git -C /tmp/sigma checkout ddf1d4f87fd283513ac1dbf7e178c8a4064047df

mkdir -p /tmp/benign && cd /tmp/benign
curl -fLO https://github.com/NextronSystems/evtx-baseline/releases/download/v0.8.5/win7-x86.tgz
curl -fLO https://github.com/NextronSystems/evtx-baseline/releases/download/v0.8.5/win10-client.tgz
sha256sum win7-x86.tgz win10-client.tgz      # compare with data-provenance.md
tar -xOzf win7-x86.tgz 'win7-x86/Microsoft-Windows-Sysmon%4Operational.evtx' > win7.evtx
tar -xOzf win10-client.tgz 'Logs_Client/Microsoft-Windows-Sysmon%4Operational.evtx' > win10.evtx
cd - && .venv/bin/python scripts/evtx_to_jsonl.py /tmp/benign/win7.evtx /tmp/benign/win7.jsonl.gz
.venv/bin/python scripts/evtx_to_jsonl.py /tmp/benign/win10.evtx /tmp/benign/win10.jsonl.gz
```

See [data provenance](data-provenance.md) for digests and licences.

## Experiments

| Id | What | Command |
|---|---|---|
| E1 | Whole-corpus satisfiability and exclusions | `experiments/exp_corpus.py /tmp/sigma/rules /tmp/e1.json --workers 5 --rule-seconds 3` |
| E2 | Agreement with SigmaHQ's recorded attack events | `experiments/exp_regression_events.py /tmp/sigma /tmp/e2.json --rule-seconds 5` |
| E4 | Repair review on benign telemetry, with cross-host transfer | `experiments/exp_repair_review.py /tmp/sigma/rules /tmp/benign/win10.jsonl.gz /tmp/e4.json --workers 4 --cap 30000 --transfer /tmp/benign/win7.jsonl.gz` |
| E5 | Repairs replayed on attack recordings | `experiments/exp_attack_preservation.py /tmp/sigma /tmp/e5.json --workers 3` |
| E6 | pySigma queries executed in SQLite | `experiments/exp_xcheck_sqlite.py /tmp/sigma/rules /tmp/e6.json --workers 5` and `experiments/exp_xcheck_typed.py ...` |
| E7 | Rules on public attack recordings, plus repair checks | `experiments/exp_attack_detection.py /tmp/sigma /data/EVTX-ATTACK-SAMPLES /tmp/e7.json --format evtx` (or `--format otrf` on `Security-Datasets/datasets/atomic/windows`) |
| E8 | pySigma Lucene queries executed in OpenSearch | see below |
| E9 | RuleProof's matcher vs SigmaHQ's own matcher (pySigma `sigma.matching`) | `experiments/exp_pysigma_matcher.py /tmp/sigma /tmp/e9.json --workers 4` |
| E10 | Every rule edit in SigmaHQ's history: diff verdicts, Z3, certificates, pySigma baselines | `experiments/exp_history.py /tmp/sigma /tmp/e10.json --workers 4 --rule-seconds 5 --cert-seconds 30` (needs a full, non-shallow clone) |
| E11 | Repository-wide overlap with certificates and SigmaHQ CI's duplicate test | `experiments/exp_overlap.py /tmp/sigma/rules /tmp/e11.json` |
| E12 | Metamorphic mutations of real rules | `experiments/exp_mutations.py /tmp/sigma/rules /tmp/e12.json --rules-count 100000` |
| E13 | Redundant search identifiers, confirmed by Z3 and certificates | `experiments/exp_redundancy.py /tmp/sigma/rules /tmp/e13.json --workers 4` |
| E14 | Certificate coverage and cost | `experiments/exp_certificates.py /tmp/sigma/rules /tmp/e14.json --workers 4` |
| — | pySigma validators on planted defects | `experiments/exp_validator_comparison.py` |
| — | Current sigma-cli with the SigmaHQ validators on the same defects | `pip install 'sigma-cli==4.1.0' pySigma-validators-sigmahq`, then `sigma check examples/comparison/<file>.yml` |

E8 needs a local OpenSearch and pySigma's OpenSearch backend, which requires pySigma 1.x. Keep it
in its own environment so the project keeps pySigma 2.x:

```bash
podman run -d --name rp-opensearch -p 127.0.0.1:9200:9200 -e discovery.type=single-node \
  -e DISABLE_SECURITY_PLUGIN=true -e DISABLE_INSTALL_DEMO_CONFIG=true \
  -e "OPENSEARCH_JAVA_OPTS=-Xms3g -Xmx3g" docker.io/opensearchproject/opensearch:2.17.1
uv venv tools && uv pip install -p tools/bin/python sigma-cli pySigma-backend-opensearch requests
tools/bin/python experiments/exp_opensearch.py /tmp/sigma/rules /tmp/e8.json
podman rm -f rp-opensearch
```

Compare two E1 runs rule by rule with `experiments/harness/compare_e1.py before.json after.json`,
and summarise one with `experiments/harness/summarize_e1.py e1.json`.

## Differential and fuzz harnesses

```bash
.venv/bin/python experiments/harness/fuzz.py 1 400                       # scalar events
.venv/bin/python experiments/harness/fuzz.py 1 250 indexed-values-v1     # multi-valued events
.venv/bin/python experiments/harness/rxfuzz.py 11 700                    # regex and automata
.venv/bin/python experiments/harness/certfuzz.py 1 300                   # literal certificates
.venv/bin/python experiments/harness/certfuzz.py 1 120 --wild            # wildcard certificates
.venv/bin/python experiments/harness/parserfuzz.py 1 1500                # malformed input
```

A clean run reports zero `bad` or `failures`. Enumeration can find counterexamples. It cannot
prove their absence.

## Release artifacts

```bash
.venv/bin/python scripts/release.py --out release/1.0.0rc2   # builds twice, compares byte for byte
cd release/1.0.0rc2 && sha256sum -c SHA256SUMS
.venv/bin/python scripts/check_claims.py                      # evidence index against the repository
```

## Figures

```bash
.venv/bin/python scripts/render_figures.py     # charts from docs/assets/benchmarks.json
.venv/bin/python scripts/render_terminal.py    # terminal images from real command output
.venv/bin/python scripts/check_links.py        # every relative link resolves
```
