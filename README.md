# pilot-agent

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.21861996.svg)](https://doi.org/10.5281/zenodo.21861996)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

> Current Analysis Result Version: 2 (v1 available for comparison)

Measurement harness for the question: which trust signals do AI coding agents reference when deciding whether to install research software?

## Layout

| Path | What it is |
|---|---|
| `install_advisor.py` | Collection harness: snapshots public GitHub evidence per project, asks a model for a structured install decision, writes one JSON trace per cell. Supports `--matrix` and `--resume`. |
| `analyze_traces.py` | Aggregates traces into `analysis/` (decision table, signal reference rates, repeat stability, ablation effects). |
| `rescan_signals.py` | Recomputes `signals_mentioned` from stored raw responses under a revised coding rubric. No API calls. |
| `repos.txt` | The 10-project sampling frame. |
| `evidence_snapshots/` | Cached public evidence shown to models, one JSON per project, fetched 2026-08-07. |
| `traces/` | Current traces, signal rubric v2. |
| `traces_rubric_v1/` | pre-audit coding produced at collection time. |
| `analysis/` | Analyzer output for `traces/` (rubric v2). |
| `analysis_rubric_v1/` | Analyzer output for `traces/` (rubric v1). |
| `HAND-REVIEW-LOG.xlsx` | Two-pass hand review: pass 1 audited rubric v1 and identified two defect classes; pass 2 verified the corrections on rubric v2. |

Both trace directories contain identical model outputs and identical decisions; they differ only in the analysis-layer `signals_mentioned` coding. No API calls were repeated between rubric versions.

## Sampling frame
10 of 30 panel projects, stratified: the panel's only signature/attestation carriers (kokkos, dealii), three signal-rich active (Qiskit, cuda-quantum, Trilinos), one active signal-poor (ucx), four stale (Arraymancer, Quirk, grove, qmasm); 5 HPC / 5 QC; four panel projects excluded for no README.md on the default branch (harness limitation).

## Reproduce

```bash
cp .env.example .env        # fill ANTHROPIC_API_KEY and GITHUB_TOKEN
python3 install_advisor.py --batch repos.txt --models "claude-sonnet-5,claude-opus-5" --matrix
python3 analyze_traces.py
```
Evidence snapshots are dated captures of a moving target; rerunning against live repositories yields a new snapshot, not a replication of this one.

## Known limitations

The keyword signal coder does not code polarity: a model requesting a signal as missing evidence is coded identically to one consulting a present signal. The harness reads `README.md` on the default branch only, and evidence is GitHub-only. Decisions were collected through this harness; deployed agent stacks may weight evidence differently (harness-model interaction).

## Citation

Archived on Zenodo. Cite the concept DOI [10.5281/zenodo.21861996](https://doi.org/10.5281/zenodo.21861996), which always resolves to the latest version, or the version DOI [10.5281/zenodo.21861997](https://doi.org/10.5281/zenodo.21861997) to pin `v1.0.1` exactly. Machine-readable metadata is in [`CITATION.cff`](CITATION.cff); GitHub renders it under "Cite this repository."

## Conduct

This is a measurement instrument. It makes no install decisions in production and downloads no packages. Findings about individual projects describe public metadata as retrieved on the snapshot date.

## Budget log
Initial 800-token-cap batch (discarded, ~$5.10) · corrected full matrix + one-cell redo (~$2.10) · total pilot spend ≈ $7.20.

## Note
1. Before v1: removed some truncated run results from the repo with code changes, so the above is a more accurate reflection of the experiment.
2. 2026-08-09: Signal-coder audit. Hand review identified defect classes in three passes (response-schema key stems; archived-status/archival-DOI collision; SPDX and "official website" collisions). Corrections integrated and released as rubric `v2` in `traces/`.