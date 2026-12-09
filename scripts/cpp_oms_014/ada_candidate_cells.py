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

Every cell's real outcome is recorded. Acceptance requires both compiler
campaigns; this replay never produces or replaces a Task10x evidence receipt.

Usage (AMS_GRA_QUALIFICATION_BROKER* set; run with the pack's websockets venv):
  ada_candidate_cells.py --task 101 --campaign DEFAULT_GNAT14 --campaign DEFAULT_GNAT16 --sleet CHECKOUT \
      --uci25 ROOT --uci26 ROOT --out NEW_EVIDENCE_DIR
"""
import argparse
import importlib.util
import json
import os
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
COMPILERS = ('14.2.0', '16.1.0')
POLICIES = ('Normal', 'Check', 'Ignore')


def expected_cells(task):
    return {(compiler, release, f'uci{release}-{policy}-O{optimization}')
            for compiler in COMPILERS for release in TASKS[task][1]
            for policy in POLICIES for optimization in ('0', '2')}


def acceptance_errors(task, rows):
    expected = expected_cells(task)
    seen, errors = set(), []
    for row in rows:
        key = tuple(row.get(k) for k in ('compiler', 'release', 'cell'))
        if key in seen or key not in expected:
            errors.append(f'unexpected or duplicate cell {key}')
        seen.add(key)
        if row.get('exit') != 0 or row.get('verified_execution') is not True:
            errors.append(f'incomplete cell {key}: {row.get("error", row.get("exit"))}')
    errors.extend(f'missing required cell {key}' for key in sorted(expected - seen))
    return errors


def verify_cell(directory, binary, broker):
    result = json.loads((directory / 'result.json').read_text())
    wire = json.loads((directory / 'wire.json').read_text())
    command = json.loads((directory / 'consumer.command.json').read_text())
    if (result.get('completed') is not True or result.get('cleanup') is not True
            or any(result.get(key) != 0 for key in ('consumer_exit', 'server_exit'))
            or any((directory / f'{role}.exit').read_text().strip() != '0' for role in ('consumer', 'server'))
            or not wire or not command or Path(command[0]).resolve() != binary
            or not (directory / 'consumer.stdout').stat().st_size
            or (directory / 'sleet-source.txt').read_text().splitlines() != [broker['revision'], broker['tree']]
            or (directory / 'sleet-binary.sha256').read_text().strip() != broker['executable_sha256']):
        raise ValueError('missing or inconsistent consumer, wire, broker or cleanup evidence')
    return wire[-1]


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
    for name in ('sleet', 'uci25', 'uci26', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--campaign', action='append', type=Path, required=True)
    parser.add_argument('--cell', nargs=2, metavar=('RELEASE', 'NAME'), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if sys.flags.optimize:
        parser.error('Ada replay drivers require active Python assertions')
    out, sleet = args.out.resolve(), args.sleet.resolve()
    roots = {'25': args.uci25.resolve(), '26': args.uci26.resolve()}
    consumer, releases, _ = TASKS[args.task]
    if ROOT == out or ROOT in out.parents:
        raise SystemExit('write evidence outside the repository')
    selection = qualification_broker.selected()[0]
    broker = qualification_broker.verify_installed(selection, sleet / 'target/release/sleet')
    if args.cell:
        release, name = args.cell
        if len(args.campaign) != 1 or not any((release, name) == key[1:] for key in expected_cells(args.task)):
            parser.error('invalid child cell')
        cell(args.task, sleet, args.campaign[0].resolve() / name / 'bin' / consumer, roots[release], release, out / name)
        return
    out.mkdir(parents=True, exist_ok=False)
    rows, errors, campaigns = [], [], {}
    for directory in args.campaign:
        try:
            receipt = json.loads((directory / 'result.json').read_text())
            compiler = receipt['compiler']
            cells = [(str(c['release']), f"uci{c['release']}-{c['policy']}-O{c['optimization']}")
                     for c in receipt['cells']]
            expected = {key[1:] for key in expected_cells(args.task) if key[0] == compiler}
            if (compiler not in COMPILERS or compiler in campaigns or receipt.get('completed') is not True
                    or len(cells) != len(expected) or set(cells) != expected):
                raise ValueError('wrong compiler, duplicate, or incomplete baseline cell inventory')
            campaigns[compiler] = directory.resolve()
        except (KeyError, OSError, ValueError) as error:
            errors.append(f'{directory}: {error}')
    for compiler, release, name in sorted(expected_cells(args.task)):
        campaign = campaigns.get(compiler)
        if campaign is None:
            continue
        evidence = out / compiler
        evidence.mkdir(exist_ok=True)
        binary = campaign / name / 'bin' / consumer
        row = dict(task=args.task, compiler=compiler, release=release, cell=name, exit=None, verified_execution=False)
        rows.append(row)
        if not binary.is_file() or not os.access(binary, os.X_OK):
            row['error'] = f'missing executable consumer {binary}'
            continue
        log = evidence / (name + '.log')
        try:
            with log.open('w') as stream:
                status = subprocess.run([sys.executable, __file__, '--task', args.task, '--campaign', campaign,
                                         '--sleet', sleet, '--uci25', roots['25'], '--uci26', roots['26'],
                                         '--out', evidence, '--cell', release, name],
                                        stdout=stream, stderr=subprocess.STDOUT).returncode
            row['exit'] = status
            (evidence / (name + '.exit')).write_text(str(status) + '\n')
            if status == 0:
                row['last_wire_exchange'] = verify_cell(evidence / name, binary, broker)
                row['verified_execution'] = True
        except (OSError, ValueError, KeyError) as error:
            row['error'] = str(error)
        print(f'ADA_CELL task{args.task} {compiler} {name} exit={row["exit"]}', flush=True)
    errors += acceptance_errors(args.task, rows)
    (out / 'summary.json').write_text(json.dumps(dict(broker=broker, cells=rows), indent=1) + '\n')
    (out / 'acceptance.json').write_text(json.dumps(dict(passed=not errors, errors=errors), indent=1) + '\n')
    print(f'ADA_CELLS task{args.task} total={len(rows)} errors={len(errors)}')
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        status = next((row['exit'] for row in rows if row['exit']), 1)
        raise SystemExit(status if status > 0 else 128 - status)


if __name__ == '__main__':
    try:
        main()
    except Exception:  # the real failure, not a silent non-zero status
        traceback.print_exc()
        sys.exit(1)