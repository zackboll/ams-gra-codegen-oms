"""Negative controls for the wire and complete-cell acceptance gates."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent / 'cpp_oms_014'))
import ada_candidate_cells as ada
import admission_acceptance as gate
import ledger


class AdmissionAcceptance(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        binary = Path(temporary.name) / 'sleet'
        binary.write_bytes(b'test-receipt-executable')
        binary.chmod(0o755)
        self.selection = gate.broker.CORRECTED
        identity = dict(zip(('repository', 'revision', 'tree', 'lock_sha256'), gate.broker.PINS[self.selection]))
        identity.update(selection=self.selection, compiler='release: 1.95.0', executable=str(binary),
                        executable_sha256=gate.broker.digest(binary))
        self.report = dict(task='CPP-OMS-014R2', broker=identity, rows=[], schemas={
            r: dict(message_definitions=h[0], security_markings=h[1]) for r, h in gate.probe.PINS.items()})
        history = json.loads(gate.HISTORY.read_text())['rows']
        probe = gate.probe
        commands = {}
        for schema, element, topic, cases in [
            *[(f'002.{r[1]}.0', 'FileMetadata', 'file.metadata', probe.file_metadata_cases(r)[1])
              for r in ('25', '26')],
            *[(f'002.{r[1]}.0', 'DLZ', 'task098-dlz', probe.dlz_cases(r)[1]) for r in ('25', '26')],
            ('000.1.0', 'SleetBlobNotice', 'sleet-blob-topic', probe.facet_cases()[1]),
            ('002.5.0', 'DateNotice', 'datetime.loop', probe.datetime_cases()[1]),
        ]:
            for _, label, _, _, value in cases:
                commands[schema, element, label] = f'PUB {topic} ' + json.dumps({element: value})
        recovery = gate.recovery_commands()
        for old in history:
            row = {k: v for k, v in old.items() if k not in ('baseline', 'candidate')}
            if 'expected' not in old:
                row.update(old['candidate'])
            else:
                schema, element, label = (old[k] for k in ('schema', 'element', 'label'))
                command = commands[schema, element, label]
                accepted = old['expected'] == 'ACCEPT'
                messages = ['MSG probe-1 ' + command.split(' ', 2)[2]] if accepted else []
                category, path, facet = ('', '', None) if accepted else gate.rejection(element, label)
                detail = f'{category} {{ path: {json.dumps(path)}, '
                if facet:
                    detail += f'facet: "{facet}", detail: '
                response = ('+OK' if accepted else
                            '-ERR Invalid-Message schema validation failed: ' + detail + '"fixture" }' if path else
                            '-ERR Invalid-Message invalid JSON payload: unexpected end of hex escape at line 1 column 90')
                marker = recovery.get(element) or recovery[schema, element]
                row.update(command=command, response=response, observed=old['expected'],
                           observer_messages=len(messages), observer_byte_exact=accepted, observer_deliveries=messages,
                           recovered_on_original_subscription=True, recovery=dict(
                               command=marker, response='+OK', delivery='MSG probe-1 ' + marker.split(' ', 2)[2]))
            self.report['rows'].append(row)
        self.assertEqual(gate.verify(self.report, self.selection), [])

    def test_missing_or_corrupt_evidence(self):
        accepted = next(i for i, row in enumerate(self.report['rows']) if row.get('expected') == 'ACCEPT')
        rejected = next(i for i, row in enumerate(self.report['rows']) if row.get('expected') == 'REJECT')
        close = next(i for i, row in enumerate(self.report['rows']) if row['group'] == 'E-websocket-close')
        mutations = [(accepted, 'response', '-ERR Invalid-Message'), (rejected, 'response', '+OK'),
                     (rejected, 'response', '-ERR Invalid-Message schema validation failed: wrong path'),
                     (accepted, 'observer_deliveries', []), (rejected, 'observer_deliveries', ['unexpected MSG']),
                     (accepted, 'command', 'PUB wrong {}'), (rejected, 'recovery', None), (close, 'events', [])]
        for index, field, value in mutations:
            with self.subTest(index=index, field=field):
                report = copy.deepcopy(self.report)
                report['rows'][index][field] = value
                self.assertTrue(gate.verify(report, self.selection))
        self.report['rows'].pop()
        self.assertTrue(gate.verify(self.report, self.selection))


class AdaAcceptance(unittest.TestCase):
    def test_complete_matrix_is_mandatory(self):
        rows = [dict(compiler=c, release=r, cell=n, exit=0, verified_execution=True)
                for c, r, n in sorted(ada.expected_cells('101'))]
        self.assertEqual(len(rows), 24)
        self.assertEqual(ada.acceptance_errors('101', rows), [])
        for invalid in ([], rows[:12], rows[:-1], rows + [rows[0]],
                        [dict(rows[0], exit=7), *rows[1:]],
                        [dict(rows[0], verified_execution=False), *rows[1:]]):
            self.assertTrue(ada.acceptance_errors('101', invalid))


class LedgerAcceptance(unittest.TestCase):
    def record(self, directory, status='0', log='MARKER PASSED\n', **changes):
        exit_file, evidence = Path(directory) / 'c.exit', Path(directory) / 'c.log'
        if status is not None:
            exit_file.write_text(status)
        if log is not None:
            evidence.write_text(log)
        record = {field: 'x' for field in ledger.FIELDS}
        record.update(exit_file=str(exit_file), evidence=str(evidence), markers=['MARKER PASSED'])
        record.update(changes)
        return record

    def test_only_complete_recorded_success_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(ledger.evaluate(self.record(directory))[0], 'PASS')
            for kwargs in (dict(status='1'), dict(status=None), dict(status='ok'), dict(log=None),
                           dict(log='other output\n'), dict(markers=['MARKER PASSED', 'ABSENT'])):
                with tempfile.TemporaryDirectory() as fresh, self.subTest(kwargs=kwargs):
                    self.assertEqual(ledger.evaluate(self.record(fresh, **kwargs))[0], 'FAIL')
            for declared in ('BLOCKED_BY_ENVIRONMENT', 'BLOCKED_BY_BROKER_VALIDATION', 'NOT_RUN'):
                self.assertEqual(ledger.evaluate(dict(campaign='c', declared=declared))[0], declared)
            with self.assertRaises(ValueError):
                ledger.evaluate(dict(campaign='c', declared='PASS'))

    def test_failed_matrix_cell_fails_the_campaign(self):
        with tempfile.TemporaryDirectory() as directory:
            cell = Path(directory) / 'cell.exit'
            cell.write_text('0')
            self.assertEqual(ledger.evaluate(self.record(directory, cell_exits={'a': str(cell)}))[0], 'PASS')
            for content in ('1', '', 'ok'):
                cell.write_text(content)
                self.assertEqual(ledger.evaluate(self.record(directory, cell_exits={'a': str(cell)}))[0], 'FAIL')
            cell.unlink()
            self.assertEqual(ledger.evaluate(self.record(directory, cell_exits={'a': str(cell)}))[0], 'FAIL')


class LedgerInventory(unittest.TestCase):
    def complete(self):
        records = []
        for name, matrix in ledger.required_inventory().items():
            records.append(dict(campaign=name, matrix=list(matrix),
                                cell_exits={cell: f'/x/{cell}.exit' for cell in matrix}))
        return records

    def test_required_inventory_is_the_full_matrix(self):
        inventory = ledger.required_inventory()
        self.assertEqual(len(inventory['ada-task101-corrected']), 24)
        self.assertEqual(len(inventory['ada-task104-default-16']), 6)
        self.assertEqual(len(inventory['ada-task106-corrected']), 12)
        self.assertEqual(inventory['ada-task113-wss-corrected'], sorted(['14-openssl', '14-mbedtls',
                                                                       '16-openssl', '16-mbedtls']))
        for name in ('rust-ordinary-corrected', 'rust-ordinary-baseline', 'cpp-008-log-client-baseline',
                     'cpp-011-verified-wss-corrected', 'ada-task109-wss-default', 'ada-task115-wss-corrected'):
            self.assertIn(name, inventory)
        self.assertEqual(ledger.inventory_errors(self.complete()), [])

    def test_missing_duplicate_optional_or_incomplete_is_refused(self):
        mutations = {
            'missing campaign': lambda r: r.pop(),
            'duplicate campaign': lambda r: r.append(dict(r[0])),
            'optional mandatory': lambda r: r[0].update(required=False),
            'missing cell': lambda r: next(x for x in r if x['campaign'] == 'ada-task102-corrected')['matrix'].pop(),
            'extra cell': lambda r: next(x for x in r if x['campaign'] == 'ada-task102-default-14')['matrix'].append('uci27-Normal-O0'),
            'duplicated cell': lambda r: (lambda x: x['matrix'].__setitem__(0, x['matrix'][1]))(
                next(x for x in r if x['campaign'] == 'ada-task110-wss-corrected')),
            'cell without exit': lambda r: next(x for x in r if x['campaign'] == 'ada-task106-corrected')['cell_exits'].clear(),
        }
        for label, mutate in mutations.items():
            with self.subTest(label):
                records = self.complete()
                mutate(records)
                self.assertTrue(ledger.inventory_errors(records), label)

    def test_declared_blocked_is_listed_but_never_accepted(self):
        records = self.complete()
        records[0] = dict(campaign=records[0]['campaign'], declared='BLOCKED_BY_ENVIRONMENT')
        self.assertEqual(ledger.inventory_errors(records), [])
        self.assertEqual(ledger.evaluate(records[0])[0], 'BLOCKED_BY_ENVIRONMENT')


if __name__ == '__main__':
    unittest.main()