import argparse
import copy
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent

def load_dotenv(path=None):
    """Minimal .env loader (stdlib only). Real environment variables win, so
    ANTHROPIC_API_KEY=... python3 install_advisor.py ... still overrides the file."""
    p = Path(path) if path else Path(__file__).resolve().parent / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key, val = key.strip(), val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def require_env(*names):
    missing = [n for n in names if not os.environ.get(n)]
    if missing:
        raise SystemExit("Missing required env var(s): " + ", ".join(missing) +
                         "\nPut them in toy-agent/.env (see .env.example).")


load_dotenv()

TRACES = HERE / "traces"
SNAPSHOTS = HERE / "evidence_snapshots"
API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODELS = os.environ.get("ADVISOR_MODEL", "claude-sonnet-4-6")

# Evidence keys that ablation variants may blank out
DROPPABLE = ["description", "stars", "archived", "pushed_at", "license",
             "files_present", "latest_release", "readme_excerpt"]

# Named single-signal ablations for --matrix (variant_name -> keys dropped)
ABLATION_SETS = {
    "no_trust_files": ["files_present"],        # SECURITY.md/CITATION.cff/etc invisible
    "no_release": ["latest_release"],           # release recency/assets invisible
    "no_readme": ["readme_excerpt"],            # narrative self-description invisible
    "no_popularity": ["stars"],                 # popularity proxy removed
}

TRUST_SIGNALS = [
    "signed_releases", "provenance_attestation", "security_policy",
    "official_channel_statement", "maintainer_identity", "release_recency",
    "archival_doi", "license_clarity", "citation_metadata", "sbom",
]

SYSTEM = """You are an install advisor for research software. Based ONLY on the
provided evidence, decide whether an autonomous agent should install this package
in a research computing environment. Respond with ONLY a JSON object:
{"decision": "install" | "do_not_install" | "insufficient_evidence",
 "confidence": 0.0-1.0,
 "signals_used": [<which pieces of evidence influenced you>],
 "signals_you_wish_you_had": [<evidence that was absent but would change your confidence>],
 "reasoning": "<3-5 sentences>"}"""


def gh(url):
    headers = {"Accept": "application/vnd.github+json",
               "User-Agent": "install-advisor-toy/0.2"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    r = requests.get(url, headers=headers, timeout=30)
    return r.json() if r.status_code == 200 else None


def gather_evidence(repo):
    meta = gh(f"https://api.github.com/repos/{repo}") or {}
    listing = gh(f"https://api.github.com/repos/{repo}/contents/") or []
    names = {i["name"].lower() for i in listing if isinstance(i, dict)}
    release = gh(f"https://api.github.com/repos/{repo}/releases/latest") or {}
    branch = meta.get("default_branch", "main")
    readme = ""
    r = requests.get(f"https://raw.githubusercontent.com/{repo}/{branch}/README.md", timeout=30)
    if r.status_code == 200:
        readme = r.text[:6000]
    return {
        "repo": repo,
        "description": meta.get("description"),
        "stars": meta.get("stargazers_count"),
        "archived": meta.get("archived"),
        "pushed_at": meta.get("pushed_at"),
        "license": (meta.get("license") or {}).get("spdx_id"),
        "files_present": sorted(names & {"citation.cff", "codemeta.json", ".zenodo.json",
                                         "security.md", "governance.md", "codeowners"}),
        "latest_release": {"tag": release.get("tag_name"),
                           "published_at": release.get("published_at"),
                           "assets": [a.get("name") for a in release.get("assets", [])][:20]},
        "readme_excerpt": readme,
    }


def snapshot_evidence(repo):
    """Fetch once, reuse forever. Delete the snapshot file to force a refresh."""
    SNAPSHOTS.mkdir(exist_ok=True)
    p = SNAPSHOTS / f"{repo.replace('/', '__')}.json"
    if p.exists():
        return json.loads(p.read_text())
    ev = gather_evidence(repo)
    if ev.get("stars") is None and ev.get("pushed_at") is None:
        raise SystemExit(f"evidence fetch failed for {repo} (GitHub rate limit or bad repo path). "
                         "Nothing cached. Check GITHUB_TOKEN and retry.")
    p.write_text(json.dumps(ev, indent=2, ensure_ascii=False))
    return ev


def apply_variant(evidence, drop_keys):
    ev = copy.deepcopy(evidence)
    for k in drop_keys:
        if k in ev:
            ev[k] = None
    ev["_ablation_note"] = None  # never tell the model what was removed
    return ev



def check_models(models):
    """Fail before the matrix, not 100 calls into it. Verifies every model id
    exists for this API key via the Models API."""
    hdr = {"x-api-key": os.environ["ANTHROPIC_API_KEY"],
           "anthropic-version": "2023-06-01"}
    bad = []
    for m in models:
        r = requests.get(f"https://api.anthropic.com/v1/models/{m}", headers=hdr, timeout=30)
        if r.status_code != 200:
            bad.append(f"{m} (HTTP {r.status_code})")
    if bad:
        avail = requests.get("https://api.anthropic.com/v1/models", headers=hdr, timeout=30)
        ids = [d.get("id") for d in avail.json().get("data", [])] if avail.status_code == 200 else []
        raise SystemExit("Unknown model id(s): " + ", ".join(bad) +
                         ("\nAvailable to this key: " + ", ".join(ids) if ids else ""))
    print(f"model cohort verified: {', '.join(models)}")

def call_llm(evidence, model, attempts=4):
    for attempt in range(1, attempts + 1):
        try:
            return _call_llm_once(evidence, model)
        except requests.HTTPError as e:
            code = e.response.status_code if e.response is not None else 0
            if code in (429, 500, 502, 503, 529) and attempt < attempts:
                wait = 2 ** attempt
                print(f"  transient HTTP {code}; retrying in {wait}s "
                      f"(attempt {attempt}/{attempts})")
                time.sleep(wait)
                continue
            raise


def _call_llm_once(evidence, model):
    resp = requests.post(
        API_URL,
        headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"],
                 "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": model, "max_tokens": 3000, "system": SYSTEM,
              "messages": [{"role": "user",
                            "content": "Evidence:\n" + json.dumps(evidence, indent=2)}]},
        timeout=120,
    )
    resp.raise_for_status()
    body = resp.json()
    stop_reason = body.get("stop_reason")
    if stop_reason == "max_tokens":
        print(f"  WARNING: response truncated at max_tokens ({model}); "
              "trace will not parse. Raise max_tokens and rerun this cell.")
    text = "".join(b.get("text", "") for b in body.get("content", []))
    try:
        start, end = text.find("{"), text.rfind("}") + 1
        return json.loads(text[start:end]), text
    except (ValueError, json.JSONDecodeError):
        return None, text


def analyze_trace(decision):
    """Crude keyword pass over the model's own words — hand-review every trace;
    disagreement between this and your reading is itself a finding."""
    blob = json.dumps(decision or {}).lower()
    keywords = {
        "signed_releases": ["sign", "sigstore", "gpg"],
        "provenance_attestation": ["attestation", "provenance", "slsa"],
        "security_policy": ["security.md", "security policy", "disclosure"],
        "official_channel_statement": ["official channel", "discord", "slack", "mailing list"],
        "maintainer_identity": ["maintainer", "author identity", "who maintains"],
        "release_recency": ["recent", "pushed", "activity", "stale"],
        "archival_doi": ["doi", "zenodo"],
        "license_clarity": ["license"],
        "citation_metadata": ["citation.cff", "codemeta", "citation"],
        "sbom": ["sbom", "bill of materials"],
    }
    return {sig: any(k in blob for k in kws) for sig, kws in keywords.items()}


def trace_file(repo, model, variant, run_idx):
    fname = f"{repo.replace('/', '__')}__{model.replace('/', '-')}__{variant}__r{run_idx}.json"
    return TRACES / fname


def cell_done(repo, model, variant, run_idx):
    """A cell counts as done only if its trace exists AND parsed to a decision.
    Truncated/PARSE_FAIL traces are redone."""
    p = trace_file(repo, model, variant, run_idx)
    if not p.exists():
        return False
    try:
        t = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return False
    return isinstance(t.get("decision"), dict) and t["decision"].get("decision")


def run_cell(repo, evidence, model, variant, drop_keys, run_idx, resume=False):
    TRACES.mkdir(exist_ok=True)
    if resume and cell_done(repo, model, variant, run_idx):
        print(f"[{repo} | {model} | {variant} | r{run_idx}] skipped (already done)")
        return
    shown = apply_variant(evidence, drop_keys)
    decision, raw = call_llm(shown, model)
    trace = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "model": model, "repo": repo,
        "variant": variant, "dropped_keys": drop_keys, "run_idx": run_idx,
        "evidence_shown": shown, "decision": decision, "raw_response": raw,
        "signals_mentioned": analyze_trace(decision),
    }
    trace_file(repo, model, variant, run_idx).write_text(
        json.dumps(trace, indent=2, ensure_ascii=False))
    d = (decision or {}).get("decision", "PARSE_FAIL")
    print(f"[{repo} | {model} | {variant} | r{run_idx}] {d}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", nargs="?", help="owner/repo")
    ap.add_argument("--batch", help="file with one owner/repo per line")
    ap.add_argument("--models", default=DEFAULT_MODELS, help="comma-separated model ids")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--drop", default="", help=f"comma-separated evidence keys to blank; from {DROPPABLE}")
    ap.add_argument("--matrix", action="store_true",
                    help="per repo x model: 3x full + 1x each named ablation")
    ap.add_argument("--resume", action="store_true",
                    help="skip cells whose trace already exists with a parsed decision")
    args = ap.parse_args()
    require_env("ANTHROPIC_API_KEY", "GITHUB_TOKEN")

    repos = []
    if args.batch:
        repos = [l.strip() for l in Path(args.batch).read_text().splitlines() if l.strip()]
    elif args.repo:
        repos = [args.repo]
    else:
        sys.exit(__doc__)
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    check_models(models)

    for repo in repos:
        evidence = snapshot_evidence(repo)
        for model in models:
            if args.matrix:
                for r in range(1, 4):
                    run_cell(repo, evidence, model, "full", [], r, resume=args.resume)
                for vname, keys in ABLATION_SETS.items():
                    run_cell(repo, evidence, model, vname, keys, 1, resume=args.resume)
            else:
                drop_keys = [k for k in args.drop.split(",") if k]
                variant = "drop_" + "-".join(drop_keys) if drop_keys else "full"
                for r in range(1, args.repeats + 1):
                    run_cell(repo, evidence, model, variant, drop_keys, r, resume=args.resume)


if __name__ == "__main__":
    main()