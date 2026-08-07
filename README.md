## Setup
```bash
pip install requests
export ANTHROPIC_API_KEY=sk-ant-...
export GITHUB_TOKEN=ghp_...        # recommended
```

## Run
```bash

python3 install_advisor.py kokkos/kokkos # test run

python3 install_advisor.py --batch repos.txt --models "claude-sonnet-5,claude-opus-5" --matrix --resume

python3 analyze_traces.py
```

Named ablations (`--matrix`): `no_trust_files` (SECURITY.md/CITATION.cff etc.
invisible), `no_release`, `no_readme`, `no_popularity` (stars hidden). The model
is never told something was removed.

## Outputs
`traces/<repo>__<model>__<variant>__r<N>.json` — evidence shown, decision JSON,
raw response, and a keyword pass over which of 10 trust signals the model
referenced. `analyze_traces.py` writes to `analysis/`:
- `signal_mention_rates.csv` — per model, % of full-variant traces referencing each signal
- `decision_stability.csv` — do repeats agree? (cf. the 43% recurrence finding in Spracklen et al.)
- `ablation_effects.csv` — did hiding a signal flip the decision?
- `traces_table.csv` — everything, one row per trace

## Budget Log
- one-cell redo (cents)
- total pilot spend ≈ $7.20

Note that I removed some truncated run results from the repo with code changes, so the above is a more accurate reflection of the experiment.