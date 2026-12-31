#!/usr/bin/env python3
"""ADA-OMS-CODEC-001: readiness delta of the cpp17-charconv-v1 Ada profile.

Reads two complete `oms_coverage.py` inventories: one of the pre-change source
(which has no such profile) and one of the current source. Fails unless every
evaluation both share is identical, and the new profile admits exactly the
messages the glibc-2.41 lossless profile admits, by name, in every release and
world. Writes the per-message ledger and a summary.
"""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

import oms_coverage as oms

NEW, REFERENCE, PORTABLE = "cpp17-charconv-v1", "linux-x86_64-glibc-2.41-lossless-v1", "portable"
EXPECTED = 409


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    old, new = oms.read_json(args.baseline), oms.read_json(args.current)
    oms.validate(new)
    oms.require(old["completeness"]["complete"] and old["releases"] == new["releases"], "baseline inventory mismatch")
    before = {oms.key(row): row for row in old["evaluations"]}
    after = {oms.key(row): row for row in new["evaluations"]}
    added = after.keys() - before.keys()
    oms.require(before.keys() <= after.keys() and all(key[4] == NEW for key in added), "evaluation identities differ")
    changed = [key for key, row in before.items() if after[key] != row]
    oms.require(not changed, f"{len(changed)} existing evaluations changed, first {changed[:1]}")

    ready = {}
    for (release, message, world, language, runtime, mode), row in after.items():
        if language == "ada" and mode == "codec" and oms.state(row, "codec") == "READY":
            ready.setdefault((release, world, runtime), set()).add(message)
    summary = []
    for release in oms.DENOMINATORS:
        for world in oms.WORLDS:
            current, reference, portable = (ready[release, world, runtime] for runtime in (NEW, REFERENCE, PORTABLE))
            oms.require(current == reference and len(current) == EXPECTED,
                        f"{release} {world}: {len(current)} ready, reference {len(reference)}, "
                        f"missing {sorted(reference - current)[:3]}, additional {sorted(current - reference)[:3]}")
            oms.require(portable < current, f"{release} {world}: a portable message was lost")
            blockers = Counter(oms.category(after[release, m, world, "ada", NEW, "codec"]["details"]["codec"]["blocker"])
                               for r in new["releases"] if r["release"] == release for m in r["messages"]
                               if oms.state(after[release, m, world, "ada", NEW, "codec"], "codec") == "NOT_READY")
            summary.append(dict(release=release, world=world, denominator=oms.DENOMINATORS[release],
                                ready=len(current), percent=oms.percent(len(current), oms.DENOMINATORS[release]),
                                identical_to_lossless=True, additional=[], missing=[],
                                gained_over_portable=len(current - portable),
                                codec_first_blockers=dict(sorted(blockers.items()))))
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "readiness.tsv").open("w", newline="") as file:
        ledger = csv.writer(file, delimiter="\t", lineterminator="\n")
        ledger.writerow(("uci", "world", "message", PORTABLE, REFERENCE, NEW))
        for release, message, world, *_ in sorted(added):
            ledger.writerow((release, world, oms.local(message),
                             *(oms.state(after[release, message, world, "ada", runtime, "codec"], "codec")
                               for runtime in (PORTABLE, REFERENCE, NEW))))
    result = dict(baseline_generator=old["generator"], current_generator=new["generator"],
                  shared_evaluations=len(before), changed=0, added=len(added), profile=NEW, matrices=summary)
    (args.output / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    print(f"ADA_OMS_CODEC_001_COVERAGE shared={len(before)} changed=0 added={len(added)} "
          f"ready={'/'.join(str(row['ready']) for row in summary)}")


if __name__ == "__main__":
    main()
