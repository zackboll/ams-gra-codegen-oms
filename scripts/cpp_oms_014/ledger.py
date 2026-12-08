#!/usr/bin/env python3
"""CPP-OMS-014R2 compact ledger and fail-closed acceptance over recorded campaigns.

Input is a JSON list of campaign records written outside the repository. Each
record names its required status file; the result is derived from that file,
never from a summary string. A campaign is PASS only when its recorded exit is 0
and every listed marker is present in its log. Anything else is FAIL, or the
explicitly recorded BLOCKED_BY_ENVIRONMENT / BLOCKED_BY_BROKER_VALIDATION /
NOT_RUN. The acceptance exit is nonzero unless every required campaign is PASS.
"""
import argparse
import json
from pathlib import Path
import sys

RESULTS = ('PASS', 'FAIL', 'BLOCKED_BY_ENVIRONMENT', 'BLOCKED_BY_BROKER_VALIDATION', 'NOT_RUN')
FIELDS = ('language', 'campaign', 'broker', 'uci', 'toolchain', 'client_dependency', 'tests',
          'expected_layer', 'observed_layer', 'evidence')


def evaluate(record):
    """(result, exit, reasons) for one record; missing evidence never passes."""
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
    return ('PASS' if not reasons else 'FAIL'), status, reasons


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('records', type=Path)
    parser.add_argument('--json', type=Path, required=True)
    parser.add_argument('--markdown', type=Path, required=True)
    args = parser.parse_args()
    records = json.loads(args.records.read_text())
    if not records:
        parser.error('empty campaign inventory')
    rows, failing = [], []
    for record in records:
        missing = [field for field in FIELDS if field not in record]
        if missing:
            parser.error(f"{record.get('campaign')}: missing fields {missing}")
        result, status, reasons = evaluate(record)
        row = {field: record[field] for field in FIELDS}
        row.update(result=result, exit=status, reasons=reasons, required=record.get('required', True))
        rows.append(row)
        if row['required'] and result != 'PASS':
            failing.append(row)
    args.json.write_text(json.dumps(dict(task='CPP-OMS-014R2', allowed_results=RESULTS, rows=rows), indent=1) + '\n')
    lines = ['| Language | Campaign | Broker | UCI | Toolchain | Tests | Expected / observed layer | Result | Exit |',
             '| --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    for row in rows:
        lines.append(f"| {row['language']} | {row['campaign']} | {row['broker']} | {row['uci']} | {row['toolchain']} | "
                     f"{row['tests']} | {row['expected_layer']} / {row['observed_layer']} | {row['result']} | "
                     f"{'n/a' if row['exit'] is None else row['exit']} |")
    args.markdown.write_text('\n'.join(lines) + '\n')
    counts = {result: sum(row['result'] == result for row in rows) for result in RESULTS}
    print('CPP-OMS-014R2 LEDGER', json.dumps(counts))
    for row in failing:
        print(f"UNRESOLVED {row['language']} {row['campaign']} {row['broker']}: {row['result']} {row['reasons']}",
              file=sys.stderr)
    return 1 if failing else 0


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    raise SystemExit(main())