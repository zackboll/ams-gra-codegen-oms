#!/usr/bin/env python3
"""CPP-OMS-014R2 compact ledger and fail-closed acceptance over recorded campaigns.

Input is a JSON list of campaign records written outside the repository. Each
record names its required status file; the result is derived from that file,
never from a summary string. A campaign is PASS only when its recorded exit is 0,
every listed marker is present in its log, AND scripts/cpp_oms_014/provenance.py
independently accepts its evidence from the --run directories (exact OMS source,
exact broker, toolchain, reviewed markers and counts, distinct per-cell evidence,
freshness). A record whose files are not the ones provenance located fails.
Anything else is FAIL, or the explicitly recorded BLOCKED_BY_ENVIRONMENT /
BLOCKED_BY_BROKER_VALIDATION / NOT_RUN. The acceptance exit is nonzero unless
every required campaign is PASS.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import provenance  # noqa: E402

RESULTS = ('PASS', 'FAIL', 'BLOCKED_BY_ENVIRONMENT', 'BLOCKED_BY_BROKER_VALIDATION', 'NOT_RUN')
FIELDS = ('language', 'campaign', 'broker', 'uci', 'toolchain', 'client_dependency', 'tests',
          'expected_layer', 'observed_layer', 'evidence')

# The mandatory CPP-OMS-014R2 inventory. A records file that omits any of these
# campaigns, duplicates one, marks one not required, or submits an incomplete
# execution matrix is refused before any result is evaluated.
CORRECTED, BASELINE = 'corrected-53393423', 'baseline e38f61d8'
ADA_TASKS = tuple(range(101, 107))
TASK100_CELLS = tuple(f'{n}-{p}-{a}-O{o}' for n in ('oam', 'qualified') for p in ('portable', 'lossless')
                      for a in ('Normal', 'Check', 'Ignore') for o in ('0', '2'))
ADA_COMPILERS = ('14', '16')
ADA_POLICIES = ('Normal', 'Check', 'Ignore')
ADA_RELEASES = {101: ('25', '26'), 102: ('25', '26'), 103: ('25', '26'), 104: ('25',), 105: ('26',), 106: ('25',)}
WSS_TASKS = tuple(range(109, 116))
WSS_CELLS = tuple(f'{compiler}-{backend}' for compiler in ADA_COMPILERS for backend in ('openssl', 'mbedtls'))


def required_inventory():
    """{campaign: required matrix (sorted cell names, or [] when not a matrix)}."""
    inventory = {f'admission-400+8 {CORRECTED}': [], f'admission-400+8 {BASELINE}': [],
                 'rust-ordinary-corrected': [], 'rust-ordinary-baseline': [],
                 'cpp-011-verified-wss-corrected': [], 'cpp-011-verified-wss-baseline': []}
    # Task100 (deep-pack lane ada-websocket-real-sleet): 24 cells per GNAT
    # campaign; its six oam-portable cells execute the real broker.
    for broker in ('default', 'corrected'):
        for compiler in ADA_COMPILERS:
            inventory[f'ada-task100-{broker}-{compiler}'] = sorted(TASK100_CELLS)
    for suffix in ('corrected', 'baseline'):
        for name in ('003-real-log-sleet', '004-position-report', '005-amti-settings', '008-log-client'):
            inventory[f'cpp-{name}-{suffix}'] = []
        for compiler in ('g++', 'clang++'):
            inventory[f'cpp-client-{compiler}-{suffix}'] = []
    for task in ADA_TASKS:
        cells = [f'uci{r}-{p}-O{o}' for r in ADA_RELEASES[task] for p in ADA_POLICIES for o in ('0', '2')]
        for compiler in ADA_COMPILERS:
            inventory[f'ada-task{task}-default-{compiler}'] = sorted(cells)
        inventory[f'ada-task{task}-corrected'] = sorted(f'{c}/{cell}' for c in ADA_COMPILERS for cell in cells)
    for task in WSS_TASKS:
        for broker in ('default', 'corrected'):
            inventory[f'ada-task{task}-wss-{broker}'] = sorted(WSS_CELLS)
    return inventory


def inventory_errors(records, required=None):
    """Every mandatory campaign exactly once, required, with its complete matrix."""
    required = required_inventory() if required is None else required
    errors, seen = [], {}
    for record in records:
        name = record.get('campaign')
        if name in seen:
            errors.append(f'duplicate campaign {name}')
        seen[name] = record
    for name, matrix in required.items():
        record = seen.get(name)
        if record is None:
            errors.append(f'missing required campaign {name}')
            continue
        if record.get('required', True) is not True:
            errors.append(f'mandatory campaign {name} marked not required')
        if record.get('declared'):
            continue  # an explicit non-passing result is still evaluated (and fails acceptance)
        cells = sorted(record.get('matrix', []))
        if cells != matrix:
            missing = sorted(set(matrix) - set(cells))
            extra = sorted(set(cells) - set(matrix))
            errors.append(f'incomplete execution matrix {name}: missing {missing} unexpected {extra}'
                          + (' duplicated' if len(cells) != len(set(cells)) else ''))
        for cell in matrix:
            exit_file = record.get('cell_exits', {}).get(cell)
            if exit_file is None:
                errors.append(f'{name}: no recorded exit for cell {cell}')
    return errors


def evaluate(record, runs=None, head='HEAD'):
    """(result, exit, reasons) for one record; missing or unproven evidence never passes."""
    declared = record.get('declared')
    if declared is not None:
        if declared not in RESULTS[2:]:
            raise ValueError(f"{record['campaign']}: only non-passing results may be declared")
        return declared, None, [record.get('reason', 'declared')]
    reasons = []
    exit_file, log = Path(record['exit_file']), Path(record['evidence'])
    try:
        status = int(exit_file.read_text().strip())
    except (OSError, ValueError):
        return 'FAIL', None, [f'missing or unreadable exit file {exit_file}']
    text = log.read_text(errors='replace') if log.is_file() else None
    if text is None:
        reasons.append(f'missing evidence {log}')
    else:
        reasons += [f'missing marker {marker!r}' for marker in record.get('markers', []) if marker not in text]
    if status != 0:
        reasons.append(f'exit {status}')
    for cell, cell_exit in sorted(record.get('cell_exits', {}).items()):
        try:
            cell_status = int(Path(cell_exit).read_text().strip())
        except (OSError, ValueError):
            reasons.append(f'cell {cell}: missing or unreadable exit file {cell_exit}')
            continue
        if cell_status != 0:
            reasons.append(f'cell {cell}: exit {cell_status}')
    if runs is not None:
        errors, located = provenance.verify(record['campaign'], record.get('matrix', []), runs, head)
        reasons += errors
        for path in (exit_file, log):
            if located and path.resolve() not in located:
                reasons.append(f'record names {path}, which is not the evidence provenance located')
    return ('PASS' if not reasons else 'FAIL'), status, reasons


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('records', type=Path)
    parser.add_argument('--json', type=Path, required=True)
    parser.add_argument('--markdown', type=Path, required=True)
    parser.add_argument('--run', type=Path, action='append', required=True,
                        help='launcher run directory (sequence.log, oms-source.txt, executables.sha256)')
    parser.add_argument('--head', default='HEAD', help='reviewed OMS head the evidence must qualify')
    args = parser.parse_args()
    runs = [provenance.Run.load(directory) for directory in args.run]
    records = json.loads(args.records.read_text())
    if not records:
        parser.error('empty campaign inventory')
    structural = inventory_errors(records)
    rows, failing = [], []
    for record in records:
        missing = [field for field in FIELDS if field not in record]
        if missing:
            parser.error(f"{record.get('campaign')}: missing fields {missing}")
        result, status, reasons = evaluate(record, runs, args.head)
        row = {field: record[field] for field in FIELDS}
        row.update(result=result, exit=status, reasons=reasons, required=record.get('required', True),
                   matrix_cells=len(record.get('matrix', [])))
        rows.append(row)
        if row['required'] and result != 'PASS':
            failing.append(row)
    head = provenance.git('rev-parse', args.head)
    args.json.write_text(json.dumps(dict(task='CPP-OMS-014R2', allowed_results=RESULTS, reviewed_head=head,
                                         runs=[dict(directory=str(r.dir), oms_source=list(r.source)) for r in runs],
                                         inventory_errors=structural, rows=rows), indent=1) + '\n')
    lines = ['| Language | Campaign | Broker | UCI | Toolchain | Tests | Expected / observed layer | Result | Exit |',
             '| --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    for row in rows:
        lines.append(f"| {row['language']} | {row['campaign']} | {row['broker']} | {row['uci']} | {row['toolchain']} | "
                     f"{row['tests']} | {row['expected_layer']} / {row['observed_layer']} | {row['result']} | "
                     f"{'n/a' if row['exit'] is None else row['exit']} |")
    args.markdown.write_text('\n'.join(lines) + '\n')
    counts = {result: sum(row['result'] == result for row in rows) for result in RESULTS}
    print('CPP-OMS-014R2 LEDGER', json.dumps(counts))
    for error in structural:
        print('INVENTORY ' + error, file=sys.stderr)
    for row in failing:
        print(f"UNRESOLVED {row['language']} {row['campaign']} {row['broker']}: {row['result']} {row['reasons']}",
              file=sys.stderr)
    return 1 if failing or structural else 0


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    raise SystemExit(main())