"""Command line for the Cross-Domain Transform Bench.

Usage:
    python -m bench.cli list
    python -m bench.cli run <chain-name> [--out DIR]
    python -m bench.cli run-all [--out DIR]
    python -m bench.cli verify <proof_sheet.json>
"""

import json
import os
import sys

from .chains import CHAINS
from .operators import build_registry
from .runner import Runner, verify_proof_sheet

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    registry = build_registry()
    if cmd == "list":
        for desc in registry.describe_all():
            print("%-24s %-9s %-14s -> %-10s %s" % (
                desc["name"], desc["stage"], desc["in_kind"],
                desc["out_kind"], desc["source"]))
        return 0
    if cmd == "verify":
        with open(argv[1], encoding="utf-8") as fh:
            sheet = json.load(fh)
        ok = verify_proof_sheet(sheet)
        print("proof sheet %s: %s" % (sheet.get("chain"),
                                      "VERIFIED" if ok else "FAILED"))
        return 0 if ok else 1
    if cmd in ("run", "run-all"):
        out_dir = os.path.join(ROOT, "runs")
        if "--out" in argv:
            out_dir = argv[argv.index("--out") + 1]
        log_path = os.path.join(out_dir, "provenance.jsonl")
        os.makedirs(out_dir, exist_ok=True)
        runner = Runner(registry, log_path=log_path)
        names = list(CHAINS) if cmd == "run-all" else [argv[1]]
        status = 0
        for name in names:
            spec, make_input = CHAINS[name]
            sheet = runner.run(spec, make_input(), out_dir)
            gate = sheet["proof"]["gate"]
            print("%s: %s (gate %s, measurement %s vs threshold %s)" % (
                name, sheet["status"],
                "passed" if gate["passed"] else "FAILED",
                gate["measurement"], gate["threshold"]))
            print("  proof sheet: %s" % sheet["proof_sheet_file"])
            if sheet["output"]:
                print("  artifact: %s (sha256 %s)" % (
                    sheet["output"]["artifact_file"],
                    sheet["output"]["artifact_hash"][:16]))
            if sheet["status"] != "completed":
                status = 1
        return status
    print("unknown command: %s" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
