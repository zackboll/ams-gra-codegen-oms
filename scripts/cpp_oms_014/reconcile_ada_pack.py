#!/usr/bin/env python3
"""CPP-OMS-014R2 (test-only): record reviewed Ada deep-pack qualification input updates.

Uses the existing reviewed mechanism of scripts/ada_deep_pack/source-reconciliation.json:
an input whose bytes differ from the incorporated main is listed in
`retained_pack_changes` with its main and current SHA-256 and a review statement,
and scripts/ada_deep_pack/inventory.json pins the current SHA-256. Nothing else
(compiler matrix, suites, packs, commands, counts, historical identity) changes,
and historical receipts are never regenerated: they remain evidence only for the
bytes they name.

  reconcile_ada_pack.py --check               exit 1 when an update is still required
  reconcile_ada_pack.py --write [--source SHA] apply exactly the reviewed updates below

An input that main itself already changed (`main_changes`) is recorded the way the
report already records such inputs: in `qualification_updates`, bound to a
committed `--source` revision whose bytes for that path are exactly current.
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
# Task106 admission probe and evidence verifier: identical original-pin bytes of
# behaviour; only the corrected identity selection (ada_broker_identity.sleet).
REVIEWED |= {'scripts/task106/admission.py', 'scripts/task106_evidence.py'}
# Task100 real-broker driver: same original-pin behaviour; identity selection only.
REVIEWED |= {'scripts/task100/real_sleet.py'}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def plan(source=None):
    inventory = json.loads(INVENTORY.read_text())
    report = json.loads(RECONCILIATION.read_text())
    main = report['incorporated_main']['sha']
    updates, main_updates = {}, {}
    for path in sorted(REVIEWED):
        current = sha((ROOT / path).read_bytes())
        if path not in inventory['qualification_sha256']:
            raise SystemExit(f'{path}: not a reviewed pack input')
        if inventory['qualification_sha256'][path] == current:
            continue
        if path in report['main_changes']:
            change = report['main_changes'][path]
            if path in report.get('qualification_updates', {}) or change['current_sha256'] != change['main_sha256']:
                raise SystemExit(f'{path}: already has a non-main reconciliation')
            if source is None:
                raise SystemExit(f'{path}: main-changed input requires --source COMMIT containing it')
            committed = sha(subprocess.check_output(['git', 'show', f'{source}:{path}'], cwd=ROOT))
            if committed != current:
                raise SystemExit(f'{path}: --source {source} does not contain the current bytes')
            main_updates[path] = dict(source_sha=source, pull_request=None,
                                      previous_sha256=change['current_sha256'], current_sha256=current,
                                      review=REVIEW)
            continue
        main_digest = sha(subprocess.check_output(['git', 'show', f'{main}:{path}'], cwd=ROOT))
        updates[path] = dict(main_sha256=main_digest, current_sha256=current, review=REVIEW)
    return inventory, report, updates, main_updates


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--write', action='store_true')
    parser.add_argument('--source', help='committed revision containing main-changed reviewed inputs')
    args = parser.parse_args()
    if args.check:
        inventory = json.loads(INVENTORY.read_text())
        pending = [path for path in sorted(REVIEWED)
                   if inventory['qualification_sha256'].get(path) != sha((ROOT / path).read_bytes())]
        for path in pending:
            print(f'{path}: pinned SHA-256 differs from current bytes')
        return 1 if pending else 0
    inventory, report, updates, main_updates = plan(args.source)
    for path, update in (updates | main_updates).items():
        print(f'{path}: {inventory["qualification_sha256"][path]} -> {update["current_sha256"]}')
    for path, update in updates.items():
        inventory['qualification_sha256'][path] = update['current_sha256']
        report['qualification_sha256'][path] = update['current_sha256']
        report['retained_pack_changes'][path] = update
    for path, update in main_updates.items():
        inventory['qualification_sha256'][path] = update['current_sha256']
        report['qualification_sha256'][path] = update['current_sha256']
        report.setdefault('qualification_updates', {})[path] = update
    INVENTORY.write_text(json.dumps(inventory, indent=2) + '\n')
    RECONCILIATION.write_text(json.dumps(report, indent=2) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())