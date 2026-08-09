import json
import re
import sys
from pathlib import Path

SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("traces")
DST = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("traces_rubric_v2")

PATTERNS = {
    "signed_releases": r"\bsigned\b|\bsignatures?\b|\bsigning\b|\bgpg\b|\bpgp\b|\bchecksums?\b|\bsha-?256\b|\.asc\b",
    "provenance_attestation": r"\battest\w*\b|\bin-?toto\b|\bslsa\b|\bprovenance\b",
    "security_policy": r"\bsecurity\.md\b|\bsecurity polic\w+\b|\bvulnerability disclosure\b|\bdisclosure polic\w+\b",
    "official_channel_statement": r"\bofficial channels?\b|\bofficial communication\w*\b",   # v2: dropped 'official website'
    "maintainer_identity": r"\bmaintainers?\b|\bwho maintains\b|\bauthor identity\b",
    "release_recency": r"\b(last|latest|recent) release\b|\brelease recency\b|\bstale\b|\bstagna\w+\b|\babandon\w+\b|\brecent maintenance\b",
    "archival_doi": r"\bdoi\b|\bzenodo\b|\barchival\b",                                      # v2: dropped 'archiv\w+'
    "license_clarity": r"\blicen[sc]e\w*\b",
    "citation_metadata": r"\bcitation\b|\bcite\b|\bbibtex\b|\bcodemeta\b",
    "sbom": r"\bsbom\b|\bsoftware bill of materials\b|\bcyclonedx\b",                        # v2: dropped 'spdx'
}
COMPILED = {k: re.compile(v, re.IGNORECASE) for k, v in PATTERNS.items()}

def string_values(obj):
    """Yield every string VALUE in a parsed JSON structure; keys are excluded."""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from string_values(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from string_values(v)

def extract_json(text):
    if not text:
        return None
    start = text.find("{")
    while start != -1:
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start:i + 1])
                    except json.JSONDecodeError:
                        break
        start = text.find("{", start + 1)
    return None

if DST.exists() and any(DST.glob("*.json")):
    raise SystemExit(f"{DST}/ already contains traces; pass an explicit empty destination.")

def main():
    if not SRC.is_dir():
        raise SystemExit(f"no {SRC}/ directory here")
    DST.mkdir(exist_ok=True)
    fallback = 0
    for f in sorted(SRC.glob("*.json")):
        trace = json.loads(f.read_text(encoding="utf-8"))
        raw = trace.get("raw_response") or trace.get("raw") or ""
        parsed = trace.get("decision") if isinstance(trace.get("decision"), dict) else extract_json(raw)
        if parsed:
            scan_text = "\n".join(string_values(parsed))
        else:
            scan_text = raw
            fallback += 1
        trace["signals_mentioned"] = {k: bool(p.search(scan_text)) for k, p in COMPILED.items()}
        trace["signal_rubric"] = "v (schema-excluding, word-boundary; polarity not coded)"
        (DST / f.name).write_text(json.dumps(trace, indent=2, ensure_ascii=False), encoding="utf-8")
    n = len(list(SRC.glob("*.json")))
    print(f"rescanned {n} traces -> {DST}/  (raw-text fallback used on {fallback})")
    print("Next: swap the directory in and re-run analyze_traces.py; record rubric v2 in RUN-LOG.md.")

if __name__ == "__main__":
    main()
