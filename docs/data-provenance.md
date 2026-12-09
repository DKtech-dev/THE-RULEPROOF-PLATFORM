# Data provenance

All data is public, defensive and harmless. No malware, no samples, no live systems.

| dataset | source | version | used for | size |
|---|---|---|---|---|
| SigmaHQ rules | https://github.com/SigmaHQ/sigma (full clone; E10 needs the history) | commit `ddf1d4f87fd283513ac1dbf7e178c8a4064047df` (2026-11-28), 16,978 commits | E1, E4–E14 | `rules/`: 3,164 files. E2 loads `rules/` plus `rules-emerging-threats` (474), `rules-threat-hunting` (141), `rules-compliance` (3) and `rules-placeholder` (25): 3,807 files |
| SigmaHQ regression data | same repo, `regression_data/` (true-positive EVTX-derived JSON events with expected match counts) | same commit | E2 matcher and proof validation | 474 JSON event files |
| Windows 11 benign baseline | https://github.com/NextronSystems/evtx-baseline, release `v0.8.5`, asset `win11-client.tgz` (the baseline SigmaHQ's CI uses) | v0.8.5 | E4 benign replay and evidence-guided repair; field-presence measurement for the profile | Sysmon EVTX 1,743,781,888 bytes, sha256 `49100e4e…d5c86e`; converted to 1,725,047 JSON events |
| Example rules/events in `examples/` | written for this project; `rule_vss.yml` is trimmed from a SigmaHQ rule | — | demo, CLI tests | tiny, synthetic |

Conversion: `scripts/evtx_to_jsonl.py <Sysmon.evtx> sysmon_win11.jsonl.gz` (EventData fields flattened,
plus EventID/Channel/Provider_Name/Computer; Sysmon EventID tagged with its Sigma category in `_category`).

Caveats
* The baseline host is French-localised (`AUTORITE NT\Système`), so rules matching the English
  `NT AUTHORITY\SYSTEM` behave differently on it.
* SigmaHQ already tunes rules against this baseline in CI, so few alerts on it are expected; it is
  used here to measure **what exclusions suppress**, not to claim FP rates for other estates.
* Large event types are stride-sampled for E4 (cap stated in the results file), preserving time order.

## Win7 goodware sample

The first repair study used the Win7 client archive from the Nextron Systems
`v0.8.5` release. Its published archive SHA-256 is
`e755f3cd48f8a3dc8877c46622339cd44fa0929981fcfd79ada63c2bafb62b9f`.
The selected `win7-x86/Microsoft-Windows-Sysmon%4Operational.evtx` member has SHA-256
`783dc57569e24573ccc21512a2bae6b9741e86997dcbe2c1efce8f70376783df`.
Conversion produced 126,036 records, including 659 process creation records with a string
`Image` value. The controlled repair uses a chronological training and hold-out split.
No source telemetry is copied into this repository.
[Release assets](https://github.com/NextronSystems/evtx-baseline/releases/tag/v0.8.5)
[Dataset project license](https://github.com/NextronSystems/evtx-baseline/blob/master/LICENSE)

## Second goodware host (release-candidate repair study)

The same Nextron Systems `v0.8.5` release, asset `win10-client.tgz` (70,844,052 bytes). The
GitHub-published SHA-256 `d48f1b328d48db6c6dfaa9b6e232dbb454d93e833c6e1248efc0faf690b6808e`
matched the downloaded file. The member `Logs_Client/Microsoft-Windows-Sysmon%4Operational.evtx`
(799,084,544 bytes) has SHA-256
`efbc4d4cd450eddf7665f5965b0f6cfe30088f8f69225886e1d433329fb950cb`. `scripts/evtx_to_jsonl.py`
converted it to 749,437 records spanning 2022-02-08 08:09:37 to 12:45:10 UTC. The repair study
stride-samples each EventID to at most 30,000 records in time order. It is a different Windows
version, host and period from the Win7 sample, so it serves as an independent host for transfer
evaluation. No telemetry is copied into this repository.

## Benchmark inputs added for the release benchmarks

All are public. They are downloaded into the git-ignored `.bench-data/` directory and never
copied into the repository.

| Input | Version / digest | Licence | Used for |
|---|---|---|---|
| [EVTX-ATTACK-SAMPLES](https://github.com/sbousseaden/EVTX-ATTACK-SAMPLES) | commit `4ceed2f4706daf601c212a8f91c113dd85349a2c`, 278 EVTX files | GPL-3.0 | E7 detection on attack recordings |
| [OTRF Security-Datasets](https://github.com/OTRF/Security-Datasets), `datasets/atomic/windows` (sparse checkout) | commit `d9d40ef123d2c87d5d3df28c96bcab4f0faccc87`, 155 archives (131 with JSON logs) | MIT | E7 detection on attack recordings |
| Nextron `evtx-baseline` v0.8.5 `win11-client.tgz` | SHA-256 `6caab8391ac3cf7135e2fd5f545c7b116a2b445ec061f83d05873f8081ff0202` (matches the published digest). Sysmon member `Logs_Win11/Microsoft-Windows-Sysmon%4Operational.evtx`, SHA-256 `49100e4e292a823ffc8669166d0f6b3ce7b1a57e8f267a7352bf0e822cd5c86e`, 1,725,047 records, 2022-03-01 16:52 to 2022-03-02 18:29 UTC | see release | E4 third benign host |
| Nextron `evtx-baseline` v0.8.5 `win2022-0-20348-azure.tgz` (Windows Server 2022, Azure) | SHA-256 `4b3337d857f8e03273f831ad25db75e02a5a8b26b5ec14bb63727459250a5a73` (matches the published digest). Sysmon member SHA-256 `5c5bcdc579a572acb14bad770062680cba27a032ed1ffa900fd06744200e45e6`, 1,393,959 records, 2022-09-18 09:32 to 14:37 UTC | see release | E4 server benign host |
| OpenSearch container `docker.io/opensearchproject/opensearch:2.17.1` | image `d606c82a3c23`, Lucene 9.11.1 | Apache-2.0 | E8 real-backend execution (localhost only, security plugin disabled, 3 GB heap) |
| sigma-cli 3.1.0, pySigma 1.5.1, pySigma OpenSearch backend 2.0.3 | installed from PyPI with `uv` into a separate tools environment (the OpenSearch backend requires pySigma 1.x; the SQLite results use pySigma 2.1.2) | LGPL-2.1 | Tool comparison and Lucene conversion (E8) |
