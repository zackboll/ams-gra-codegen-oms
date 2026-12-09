#!/usr/bin/env python3
"""CPP-OMS-014R2 (test-only): record reviewed Ada deep-pack qualification input updates.

Uses the existing reviewed mechanism of scripts/ada_deep_pack/source-reconciliation.json:
an input whose bytes differ from the incorporated main is listed in
`retained_pack_changes` with its main and current SHA-256 and a review statement,
and scripts/ada_deep_pack/inventory.json pins the current SHA-256. Nothing else
(compiler matrix, suites, packs, commands, counts, historical identity) changes,
and historical receipts are never regenerated: they remain evidence only for the
bytes they name.

  reconcile_ada_pack.py --check       exit 1 when an update is still required
  reconcile_ada_pack.py --write       apply exactly the reviewed updates below
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / 'scripts/ada_deep_pack/inventory.json'
RECONCILIATION = ROOT / 'scripts/ada_deep_pack/source-reconciliation.json'
REVIEW = ('CPP-OMS-014R2: select the broker/decoder boundary from the exact verified broker '
          'identity. The original pin (default) keeps every original expectation byte for byte; '
          'only the reviewed corrected-53393423 identity requires the exact BROKER_REJECTED '
          'category and member path, no observer MSG and recovery on the original subscription, '
          'with CLIENT_DECODER_REJECTED coverage kept by an independent MSG peer '
          '(scripts/cpp_oms_014/ada_decoder_peer.py). Compiler matrix, policies, consumers, '
          'counts and evidence checks are unchanged. No historical receipt qualifies these bytes.')
# Only these reviewed inputs may be updated by this task.
REVIEWED = {f'scripts/task{task}/sleet.py' for task in range(101, 107)}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def plan():
    inventory = json.loads(INVENTORY.read_text())
    report = json.loads(RECONCILIATION.read_text())
    main = report['incorporated_main']['sha']
    updates = {}
    for path in sorted(REVIEWED):
        current = sha((ROOT / path).read_bytes())
        if path not in inventory['qualification_sha256'] or path in report['main_changes']:
            raise SystemExit(f'{path}: not an unchanged reviewed pack input')
        main_digest = sha(subprocess.check_output(['git', 'show', f'{main}:{path}'], cwd=ROOT))
        if inventory['qualification_sha256'][path] != current:
            updates[path] = dict(main_sha256=main_digest, current_sha256=current, review=REVIEW)
    return inventory, report, updates


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--write', action='store_true')
    args = parser.parse_args()
    inventory, report, updates = plan()
    for path, update in updates.items():
        print(f'{path}: {inventory["qualification_sha256"][path]} -> {update["current_sha256"]}')
    if args.check:
        return 1 if updates else 0
    for path, update in updates.items():
        inventory['qualification_sha256'][path] = update['current_sha256']
        report['qualification_sha256'][path] = update['current_sha256']
        report['retained_pack_changes'][path] = update
    INVENTORY.write_text(json.dumps(inventory, indent=2) + '\n')
    RECONCILIATION.write_text(json.dumps(report, indent=2) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())