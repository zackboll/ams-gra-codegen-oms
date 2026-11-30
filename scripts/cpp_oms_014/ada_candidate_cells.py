#!/usr/bin/env python3
"""CPP-OMS-014 (test-only): replay completed Ada Task101-106 cells on one explicit broker.

The Task101-106 drivers and their evidence verifiers are hash-pinned qualification
inputs of the Ada deep pack and are NOT modified. A normal campaign
(scripts/taskNNN/qualify.py) is first run on the unchanged default pin; it builds
every generated Ada consumer and is itself the original-broker control. This
script then re-executes each cell's unchanged `sleet.py` driver, with the same
already-built consumer, schema and expectations, against the explicitly and
exactly identified broker. Only the driver's required [revision, tree] is
replaced, by the reviewed identity from scripts/qualification_broker.py; its
revision, tree and clean-checkout assertions still execute.

Every cell's real outcome is recorded. A cell that fails here is not qualified,
and nothing here produces or alters a Task10x evidence receipt.

Usage (AMS_GRA_QUALIFICATION_BROKER* set; run with the pack's websockets venv):
  ada_candidate_cells.py --task 101 --campaign DEFAULT_PIN_CAMPAIGN --sleet CHECKOUT \
      --uci25 ROOT --uci26 ROOT --out NEW_EVIDENCE_DIR
"""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import traceback

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import qualification_broker  # noqa: E402

# task: (consumer executable, releases, module of scripts/taskNNN that holds REV/TREE)
TASKS = {
    '101': ('dlz_consumer', ('25', '26'), 'sleet'),
    '102': ('log_consumer', ('25', '26'), 'sleet'),
    '103': ('rdma_consumer', ('25', '26'), 'sleet'),
    '104': ('survivability_consumer', ('25',), 'sleet'),
    '105': ('survivability_consumer', ('26',), 'sleet'),
    '106': ('multimessage_consumer', ('25',), 'admission'),
}


def cell(task, checkout, consumer, schema, release, directory):
    """One unchanged driver execution in this (fresh) interpreter."""
    _, _, revision, tree = qualification_broker.selected()
    folder = ROOT / 'scripts' / f'task{task}'
    sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location(f'task{task}_sleet', folder / 'sleet.py')
    driver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)
    holder = driver if TASKS[task][2] == 'sleet' else getattr(driver, TASKS[task][2])
    if not {'REV', 'TREE'} <= set(vars(holder)):
        raise SystemExit('driver has no explicit broker identity to replace')
    holder.REV, holder.TREE = revision, tree
    if task == '106':  # its driver reports completion by return value
        if not driver.execute(directory, checkout, schema, consumer):
            raise SystemExit('Task106 driver reported an incomplete cell')
    else:
        driver.execute(checkout, consumer, schema, release, directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--task', choices=TASKS, required=True)
    for name in ('campaign', 'sleet', 'uci25', 'uci26', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--cell', nargs=2, metavar=('RELEASE', 'NAME'), help=argparse.SUPPRESS)
    args = parser.parse_args()
    out, campaign, sleet = args.out.resolve(), args.campaign.resolve(), args.sleet.resolve()
    roots = {'25': args.uci25.resolve(), '26': args.uci26.resolve()}
    consumer, releases, _ = TASKS[args.task]
    if args.cell:
        release, name = args.cell
        cell(args.task, sleet, campaign / name / 'bin' / consumer, roots[release], release, out / name)
        return
    if ROOT == out or ROOT in out.parents:
        raise SystemExit('write evidence outside the repository')
    selection, repository, revision, tree = qualification_broker.selected()
    qualification_broker.verify(selection, sleet)
    if not (campaign / 'result.json').is_file() or not json.loads((campaign / 'result.json').read_text()).get('completed'):
        raise SystemExit('the default-pin campaign did not complete; nothing to replay')
    out.mkdir(parents=True)
    rows = []
    for release in releases:
        for directory in sorted(campaign.glob(f'uci{release}-*-O[0-9]')):
            binary = directory / 'bin' / consumer
            if not binary.is_file():
                raise SystemExit(f'missing built consumer {binary}')
            log = out / (directory.name + '.log')
            with log.open('w') as stream:
                status = subprocess.run([sys.executable, __file__, '--task', args.task, '--campaign', campaign,
                                         '--sleet', sleet, '--uci25', roots['25'], '--uci26', roots['26'],
                                         '--out', out, '--cell', release, directory.name],
                                        stdout=stream, stderr=subprocess.STDOUT).returncode
            (out / (directory.name + '.exit')).write_text(str(status) + '\n')
            wire = out / directory.name / 'wire.json'
            last = json.loads(wire.read_text())[-1] if wire.is_file() and json.loads(wire.read_text()) else None
            rows.append(dict(task=args.task, release=release, cell=directory.name, exit=status, last_wire_exchange=last))
            print(f'ADA_CELL task{args.task} {directory.name} exit={status}', flush=True)
    (out / 'summary.json').write_text(json.dumps(dict(
        broker=dict(selection=selection, repository=repository, revision=revision, tree=tree,
                    executable_sha256=qualification_broker.digest(sleet / 'target/release/sleet')),
        default_pin_campaign=str(campaign), cells=rows), indent=1) + '\n')
    print(f'ADA_CELLS task{args.task} total={len(rows)} passed={sum(row["exit"] == 0 for row in rows)}')


if __name__ == '__main__':
    try:
        main()
    except Exception:  # the real failure, not a silent non-zero status
        traceback.print_exc()
        sys.exit(1)