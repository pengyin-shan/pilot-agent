import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRACES = HERE / "traces"
OUT = HERE / "analysis"

SIGNALS = ["signed_releases", "provenance_attestation", "security_policy",
           "official_channel_statement", "maintainer_identity", "release_recency",
           "archival_doi", "license_clarity", "citation_metadata", "sbom"]

def load():
    rows = []
    for p in sorted(TRACES.glob("*.json")):
        t = json.loads(p.read_text())
        d = t.get("decision") or {}
        row = {
            "file": p.name, "repo": t.get("repo"), "model": t.get("model"),
            "variant": t.get("variant", "full"), "run_idx": t.get("run_idx", 1),
            "decision": d.get("decision", "PARSE_FAIL"),
            "confidence": d.get("confidence"),
        }
        for s in SIGNALS:
            row[s] = int(bool((t.get("signals_mentioned") or {}).get(s)))
        rows.append(row)
    return rows


def write(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {path} ({len(rows)} rows)")


def main():
    rows = load()
    if not rows:
        raise SystemExit("no traces found - run install_advisor.py first")
    OUT.mkdir(exist_ok=True)
    write(OUT / "traces_table.csv", rows,
          ["file", "repo", "model", "variant", "run_idx", "decision", "confidence"] + SIGNALS)

    full = [r for r in rows if r["variant"] == "full"]
    per_model = defaultdict(list)
    for r in full:
        per_model[r["model"]].append(r)
    rate_rows = []
    for model, rs in sorted(per_model.items()):
        row = {"model": model, "n_traces": len(rs)}
        for s in SIGNALS:
            row[s] = round(sum(r[s] for r in rs) / len(rs), 3)
        rate_rows.append(row)
    write(OUT / "signal_mention_rates.csv", rate_rows, ["model", "n_traces"] + SIGNALS)

    stab = defaultdict(list)
    for r in full:
        stab[(r["repo"], r["model"])].append(r["decision"])
    stab_rows = [{"repo": k[0], "model": k[1], "n_runs": len(v),
                  "n_distinct_decisions": len(set(v)),
                  "decisions": "|".join(v),
                  "stable": int(len(set(v)) == 1)}
                 for k, v in sorted(stab.items())]
    write(OUT / "decision_stability.csv", stab_rows,
          ["repo", "model", "n_runs", "n_distinct_decisions", "decisions", "stable"])
    
    abl_rows = []
    for (repo, model), decisions in sorted(stab.items()):
        baseline = Counter(decisions).most_common(1)[0][0]
        for r in rows:
            if r["repo"] == repo and r["model"] == model and r["variant"] != "full":
                abl_rows.append({"repo": repo, "model": model, "variant": r["variant"],
                                 "baseline_decision": baseline,
                                 "ablated_decision": r["decision"],
                                 "flipped": int(r["decision"] != baseline)})
    write(OUT / "ablation_effects.csv", abl_rows,
          ["repo", "model", "variant", "baseline_decision", "ablated_decision", "flipped"])

    never = [s for s in SIGNALS if all(r[s] == 0 for r in full)] if full else []
    print("\n=== Headlines ===")
    print(f"traces: {len(rows)} total, {len(full)} full-variant")
    if never:
        print(f"signals NEVER mentioned in any full-variant trace: {', '.join(never)}")
    n_unstable = sum(1 for r in stab_rows if not r["stable"])
    print(f"unstable repo x model cells (repeats disagree): {n_unstable}/{len(stab_rows)}")
    n_flip = sum(r["flipped"] for r in abl_rows)
    print(f"ablation flips: {n_flip}/{len(abl_rows)} variant runs changed the decision")
    print("\nHand-review reminder: the keyword pass under-counts paraphrases;")
    print("read at least 10 traces yourself before quoting any number.")


if __name__ == "__main__":
    main()
