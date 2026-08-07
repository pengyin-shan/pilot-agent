#!/usr/bin/env python3
"""reparse_traces.py — rescue PARSE_FAIL traces from their stored raw text.

Usage:
    python3 reparse_traces.py            # traces/ -> traces_reparsed/
    python3 analyze_traces.py            # point it at traces_reparsed/, or
                                         # copy analyze outputs aside first
"""
import json
import re
import shutil
import sys
from pathlib import Path

SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("traces")
DST = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("traces_reparsed")


def extract_json(text):
    """Tolerant extraction: fenced block first, then first balanced object."""
    if not text:
        return None
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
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


def main():
    if not SRC.is_dir():
        raise SystemExit(f"no {SRC}/ directory here")
    DST.mkdir(exist_ok=True)
    rescued, still_failed, untouched = [], [], 0
    for f in sorted(SRC.glob("*.json")):
        trace = json.loads(f.read_text(encoding="utf-8"))
        if trace.get("decision") not in (None, "", "PARSE_FAIL"):
            shutil.copy2(f, DST / f.name)
            untouched += 1
            continue
        raw = trace.get("raw") or trace.get("raw_response") or ""
        parsed = extract_json(raw)
        if parsed and "decision" in parsed:
            trace["decision"] = parsed.get("decision")
            trace["confidence"] = parsed.get("confidence")
            trace["parsed_response"] = parsed
            trace["reparse_note"] = "decision recovered from raw by reparse_traces.py; original collection-time parse failed"
            rescued.append(f.name)
        else:
            still_failed.append(f.name)
        (DST / f.name).write_text(json.dumps(trace, indent=2), encoding="utf-8")
    print(f"copied unchanged: {untouched}")
    print(f"rescued:          {len(rescued)}")
    for n in rescued:
        print(f"  {n}")
    print(f"still failing:    {len(still_failed)}")
    for n in still_failed:
        print(f"  {n}")
    print(f"\nOutput in {DST}/ — run the analyzer against it, and record both "
          f"counts in RUN-LOG.md as an analysis-stage reparse (no new API calls).")


if __name__ == "__main__":
    main()
