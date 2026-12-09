# Benign telemetry for the false-positive evaluation (L27, E6-A1)

Assessed 2026-12-05. The task was to find larger and more independent benign process-creation
telemetry than the public SOCBED sample, under licences that allow research use. Only the
datasets in the first table were downloaded or inspected. The second table records datasets
that were considered from their public descriptions only.

## Inspected

| Dataset | Licence | Format and size | Benign labelling | Decision |
|---|---|---|---|---|
| SOCBED public sample (shipped with AMIDES) | GPL-3.0 (artifact) | JSON, 701 process creations, 102 distinct command lines | Testbed-generated user simulation | **Used** (E6 measure c). Too small for a rate claim (L27) |
| Corrected DARPA OpTC, doi:10.57745/UXCWOC | CC-BY 4.0 (original: DARPA, Distribution Statement A) | eCAR JSON in one tar per day, 13–125 GB a day; Windows 10 enterprise clients | By period: 2019-09-16..22 benign collection, 23–25 red team | **Selected** (E6-A1). Streamed and MD5-checked; only benign days |
| Splunk BOTS v3 | CC0 1.0 | Splunk index buckets (`journal.gz`, `.tsidx`), 335,251,397-byte archive, SHA-256 `734b7af1…5153df1` | None. It is a capture-the-flag scenario: attack activity is interleaved with normal activity, and no event is labelled | **Rejected** for false-positive denominators. A match cannot be called a false positive without manual triage, and reading the buckets needs Splunk itself |

## Considered, not downloaded

| Dataset | Why not used |
|---|---|
| WinLOLBIN-GT (CC-BY 4.0, about 9 GB) | Lab-generated, scripted LOLBin executions with ground truth. It may serve later as a set of hard negatives (benign uses of the same binaries the rules target), but scripted runs are not independent of the LOLBAS descriptions the tools come from. Kept as a candidate |
| Attack-recording collections (for example OTRF Security-Datasets, EVTX-ATTACK-SAMPLES) | Recorded to contain attacks; not benign by construction |

## What OpTC does and does not give

- It is independent of AMIDES, SOCBED, SigmaHQ and ArgFuscator, and it is about two orders of
  magnitude larger than SOCBED.
- Its eCAR process events carry Image, ParentImage, CommandLine and User, but no
  OriginalFileName, Product, Description, Hashes or IntegrityLevel. Rules that need those fields
  are under-counted, and E6-A1 reports which pairs are affected.
- "Benign" means "in the benign collection period". DARPA did not triage individual events.
- It is one organisation in 2019. It does not make a deployment claim possible for other
  networks.

Raw OpTC data stays out of this repository. It is kept only in the private evidence store and
regenerated from the published archives with `experiments/infinity/scripts/optc_benign_extract.py`.

## Extraction log (aggregate counts only)

| Day | Archive bytes | MD5 | Clients | eCAR events | PROCESS CREATE | without command line | Distinct (Image, ParentImage, CommandLine, User) | Reconnects |
|---|---|---|---|---|---|---|---|---|
| 2019-09-16 | 13,437,603,840 | matches published | 350 | 240,868,321 | 227,230 | 1,679 | 33,832 | 1 |

Days 2019-09-17 to 2019-09-22 are queued and are added here as they finish. A day that fails is
listed with its failure.
- 2019-09-17 (second attempt; the first was cut off when the container was reclaimed):
  - 93,591,838,720 bytes; **MD5 ok**; 4 reconnects;
  - 350 clients;
  - 1,680,673,776 eCAR events, of which 1,381,718 PROCESS CREATE, 783 without a command line;
  - 141,881 distinct events.
- 2019-09-18:
  - 69,664,460,800 bytes; **MD5 ok**; 2 reconnects;
  - 595 archive members;
  - 1,253,791,520 eCAR events, of which 1,144,102 PROCESS CREATE, 1963 without a command line;
  - 121,761 distinct events.
- 2019-09-19:
  - 124,590,602,240 bytes; **MD5 ok**; 3 reconnects;
  - 475 archive members;
  - 2,228,084,854 eCAR events, of which 2,743,943 PROCESS CREATE, 36 without a command line;
  - 141,945 distinct events.
- 2019-09-20:
  - 89,917,859,840 bytes; **MD5 ok**; 4 reconnects;
  - 475 archive members;
  - 1,593,733,864 eCAR events, of which 2,009,665 PROCESS CREATE, 1,427 without a command line;
  - 71,510 distinct events.
- 2019-09-21:
  - 123,844,270,080 bytes; **MD5 ok**; 4 reconnects;
  - 475 archive members;
  - 2,161,911,394 eCAR events, of which 2,900,006 PROCESS CREATE;
  - the count without a command line is absent from the extraction summary (the key is
    missing, probably because the count is zero; not verified);
  - 136,070 distinct events.
- 2019-09-22:
  - 124,306,227,200 bytes; **MD5 ok**; 4 reconnects;
  - 475 archive members;
  - 2,151,389,080 eCAR events, of which 2,915,550 PROCESS CREATE;
  - the count without a command line is absent from the extraction summary (not verified);
  - 139,000 distinct events.

All seven days (2019-09-16 to 2019-09-22) are extracted, each matching the published MD5.
