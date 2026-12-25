#!/usr/bin/env python3
"""CPP-OMS-016: reconcile a fresh four-language inventory with the archived dashboard.

The archived OMS-COVERAGE-001 baseline and its qualification receipts are bound
to the source they recorded and are not rewritten. This reads that baseline and
a complete `oms_coverage.py` inventory of the current source, and fails unless
the only changed evaluations are closed-schema C++ codec cells that moved from
NOT_READY to READY for the CPP-OMS-015 and CPP-OMS-016 constructs.
"""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

import oms_coverage as oms

ARCHIVE = oms.REPO / "docs/evidence/oms-coverage/inventory.json.gz"
TASKS = {"uninhabited abstract": "CPP-OMS-015", "Unicode 3.1": "CPP-OMS-016"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    old, new = oms.read_json(ARCHIVE), oms.read_json(args.current)
    oms.require(old["releases"] == new["releases"] and old["configurations"] == new["configurations"],
                "pinned inventory or configurations differ")
    oms.require(new["completeness"]["complete"], "incomplete campaign")
    before = {oms.key(row): row for row in old["evaluations"]}
    after = {oms.key(row): row for row in new["evaluations"]}
    oms.require(before.keys() == after.keys(), "evaluation identities differ")

    changed = []
    for key, previous in sorted(before.items()):
        current = after[key]
        if previous == current:
            continue
        release, message, world, language, _, mode = key
        oms.require((world, language, mode) == ("closed-schema", "cpp", "codec"), f"unrelated change: {key}")
        was, now = previous["details"]["codec"], current["details"]["codec"]
        oms.require((was["state"], now["state"]) == ("NOT_READY", "READY"), f"unexpected transition: {key}")
        tasks = [task for needle, task in TASKS.items() if needle in was["blocker"]["diagnostic"]]
        oms.require(len(tasks) == 1, f"unattributed change: {key}")
        oms.require(all(previous["details"][name] == current["details"][name]
                        for name in ("model", "api", "selected", "support")), f"model or API changed: {key}")
        changed.append((release, oms.local(message), tasks[0], was["blocker"]["diagnostic"]))

    counts = Counter((release, task) for release, _, task, _ in changed)
    oms.require(counts == {("2.5", "CPP-OMS-015"): 22, ("2.5", "CPP-OMS-016"): 11,
                           ("2.6", "CPP-OMS-015"): 22, ("2.6", "CPP-OMS-016"): 11}, f"unexpected delta: {counts}")

    def closed_codec(data):
        ready = {f"{m['release']}/{m['language']}/{m['runtime']}": m["states"]["READY"]
                 for m in data["summary"]["matrices"]
                 if (m["world"], m["capability"]) == ("closed-schema", "codec")}
        parity = {p["release"]: p["patterns"] for p in data["summary"]["parity"]
                  if (p["world"], p["capability"]) == ("closed-schema", "codec")}
        return dict(ready=ready, parity=parity)

    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "coverage-delta.tsv").open("w", newline="") as file:
        ledger = csv.writer(file, delimiter="\t", lineterminator="\n")
        ledger.writerow(("uci", "message", "task", "archived first blocker"))
        ledger.writerows(changed)
    result = dict(archived_generator=old["generator"], current_generator=new["generator"],
                  evaluations=len(after), changed=len(changed), unchanged=len(after) - len(changed),
                  closed_schema_codec=dict(archived=closed_codec(old), current=closed_codec(new)))
    (args.output / "coverage-reconciliation.json").write_text(json.dumps(result, indent=2) + "\n")
    print(f"CPP_OMS_016_COVERAGE_RECONCILED evaluations={len(after)} changed={len(changed)}")


if __name__ == "__main__":
    main()
