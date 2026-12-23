"""Negative controls: every incorrect evidence association fails provenance.

Each test builds a complete, internally consistent synthetic evidence tree in a
temporary directory (real git source identity of this checkout, fake ELF
binaries carrying the reviewed compiler identification), proves it is ACCEPTED,
then changes exactly one association and proves it is REJECTED. Broker
executables are verified by digest against the run manifest; the broker
checkout/receipt check itself (qualification_broker.verify_installed) is
exercised in test_qualification_broker.py and replaced here by a stub.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent / 'cpp_oms_014'))
import ledger  # noqa: E402
import provenance as pv  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
HEAD = pv.git('rev-parse', 'HEAD')
SOURCE = (HEAD, pv.git('rev-parse', 'HEAD^{tree}'))
GENERATOR, CORRECTED, BASELINE = 'a' * 64, 'b' * 64, 'c' * 64
SHAS = {'corrected': CORRECTED, 'baseline': BASELINE}


def elf(path, *tags):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'\x7fELF' + b'\0'.join(tags) + b'\0')
    path.chmod(0o755)


def cxx_tag(compiler):
    return pv.CXX[compiler][1]


def gnat_tag(compiler):
    return b'GNAT Version: ' + pv.GNAT[compiler].encode()


class Tree:
    """A synthetic launcher run directory with exact manifests."""

    def __init__(self, base):
        self.dir = Path(base) / 'run'
        (self.dir / 'ada').mkdir(parents=True)
        (self.dir / 'oms-source.txt').write_text('\n'.join(SOURCE) + '\n')
        brokers = Path(base) / 'brokers'
        brokers.mkdir()
        manifest = []
        for name, sha in (('generator', GENERATOR), ('corrected', CORRECTED), ('baseline', BASELINE)):
            manifest.append(f'{sha}  {brokers / name}')
        (self.dir / 'executables.sha256').write_text('\n'.join(manifest) + '\n')
        self.stages = []

    def stage(self, name, exit_code=0):
        start = time.time() - 30
        self.stages.append((name, exit_code, start))
        return start

    def close(self):
        lines = []
        end = time.time() + 30
        for name, code, start in self.stages:
            fmt = '%Y-%m-%dT%H:%M:%SZ'
            lines += [f'STAGE_START {name} {time.strftime(fmt, time.gmtime(start))}',
                      f'STAGE_END {name} exit={code} {time.strftime(fmt, time.gmtime(end))}']
        (self.dir / 'sequence.log').write_text('\n'.join(lines) + '\n')

    def write(self, relative, content):
        path = self.dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, (dict, list)):
            content = json.dumps(content)
        path.write_text(content if content.endswith('\n') or content == '' else content + '\n')
        return path

    def runs(self):
        return [pv.Run.load(self.dir, verify_manifest=False)]

    def broker_cell(self, directory, which):
        self.write(f'{directory}/sleet-source.txt', '\n'.join(pv.BROKERS[which]))
        self.write(f'{directory}/sleet-binary.sha256', SHAS[which])


# ------------------------------------------------------------------ builders
def build_ada(tree, task, compiler, which, matrix):
    name = f'ada-task{task}-{which}-{compiler}'
    tree.stage(name)
    version = pv.GNAT[compiler]
    campaign = f'ada/task{task}-{which}-{compiler}'
    broker = 'baseline' if which == 'default' else 'corrected'
    tree.write(f'ada/{name}.exit', '0')
    lines = []
    cells = []
    for cell in matrix:
        lines.append(f'TASK{task}_CELL_COMPLETE {version} {cell}')
        tree.write(f'{campaign}/{cell}-build.exit', '0')
        if task == '100':
            n, p, a, o = cell.split('-')
            cells.append(dict(namespace=n, profile=p, policy=a, optimization=o[1:]))
            tree.write(f'{campaign}/{cell}-local.exit', '0')
            tree.write(f'{campaign}/{cell}-local.stdout', f'TASK100_LOCAL_SUITE_COMPLETE {44 if p == "lossless" else 43}')
            if not cell.startswith('oam-portable-'):
                continue
        else:
            release, policy, opt = cell[3:5], cell.split('-')[1], cell.split('-')[2][1:]
            cells.append(dict(release=release, policy=policy, optimization=opt))
        consumer = tree.dir / campaign / cell / 'bin' / pv.CONSUMERS[task]
        elf(consumer, gnat_tag(compiler))
        tree.write(f'{campaign}/{cell}-sleet.exit', '0')
        evidence = f'{campaign}/{cell}/sleet'
        tree.broker_cell(evidence, broker)
        tree.write(f'{evidence}/consumer.command.json', [str(consumer), 'ws://127.0.0.1:1/'])
        tree.write(f'{evidence}/consumer.exit', '0')
        tree.write(f'{evidence}/server.exit', '0')
        if task == '100':
            tree.write(f'{evidence}/result.json', dict(completed=True, revision=pv.BROKERS[broker][0]))
            tree.write(f'{campaign}/{cell}-sleet.stdout', 'TASK100_REAL_PINNED_SLEET_COMPLETE')
            tree.write(f'{evidence}/consumer.stdout', 'TASK100_GENERATED_CONSUMER_COMPLETE typed_A=1 typed_B=1 rejected=1')
        else:
            tree.write(f'{evidence}/result.json', dict(completed=True, cleanup=True, consumer_exit=0, server_exit=0))
    lines.append(f'TASK{task}_QUALIFICATION_COMPLETE {version} {len(matrix)}')
    tree.write(f'ada/{name}.log', '\n'.join(lines))
    tree.write(f'{campaign}/result.json', dict(completed=True, compiler=version, cells=cells, real_sleet=True))
    tree.write(f'{campaign}/source.stdout', '\n'.join(SOURCE))
    tree.write(f'{campaign}/{"compiler" if task == "100" else "gnat-version"}.stdout', f'GNAT {version}\nCopyright')
    if task != '100':
        tree.write(f'{campaign}/generator.sha256', GENERATOR)
    if task == '102':
        for release in ('25', '26'):
            tree.write(f'{campaign}/{release}-constrained-ada.exit', '0')
            tree.write(f'{campaign}/{release}-constrained-broker/result.json', dict(broker_accepts_octets=16))


def build_replay(tree, task, matrix):
    name = f'ada-task{task}-corrected'
    tree.stage(name)
    replay = f'ada/task{task}-corrected'
    tree.write(f'ada/{name}.exit', '0')
    rows, lines = [], []
    for key in matrix:
        compiler, cell = key.split('/')
        version = pv.GNAT[compiler]
        consumer = tree.dir / f'ada/task{task}-default-{compiler}' / cell / 'bin' / pv.CONSUMERS[task]
        evidence = f'{replay}/{version}/{cell}'
        tree.broker_cell(evidence, 'corrected')
        tree.write(f'{evidence}/consumer.command.json', [str(consumer), 'ws://127.0.0.1:1/'])
        tree.write(f'{evidence}/consumer.exit', '0')
        tree.write(f'{evidence}/server.exit', '0')
        tree.write(f'{evidence}/result.json', dict(completed=True, cleanup=True))
        tree.write(f'{evidence}/decoder-peer.json', dict(url='ws://x', injected=1, errors=[], sessions=[]))
        tree.write(f'{replay}/{version}/{cell}.exit', '0')
        rows.append(dict(compiler=version, cell=cell, exit=0, verified_execution=True))
        lines.append(f'ADA_CELL task{task} {version} {cell} exit=0')
    lines.append(f'ADA_CELLS task{task} total={len(matrix)} errors=0')
    tree.write(f'ada/{name}.log', '\n'.join(lines))
    tree.write(f'{replay}/summary.json', dict(broker=dict(revision=pv.BROKERS['corrected'][0],
               tree=pv.BROKERS['corrected'][1], executable_sha256=CORRECTED), cells=rows))
    tree.write(f'{replay}/acceptance.json', dict(passed=True, errors=[]))


def build_wss(tree, task, which, cell):
    compiler, backend = cell.split('-')
    version = pv.GNAT[compiler]
    broker = 'baseline' if which == 'default' else 'corrected'
    name = f'ada-task{task}-wss-{which}-{cell}'
    tree.stage(name)
    evidence = f'ada/task{task}-wss-{which}-{cell}'
    base = evidence + ('-build' if task == '115' else '')
    tree.write(f'ada/{name}.exit', '0')
    marker = {'109': f'TASK109_QUALIFICATION_COMPLETE {version} {backend}',
              '111': f'TASK111_COMPLETE {version} {backend}', '115': 'TASK115_CASES_PASS'}.get(
        task, f'TASK{task}_QUALIFICATION_COMPLETE {version} {backend}\nTASK{task}_VERIFIED {version} {backend}')
    tree.write(f'ada/{name}.log', marker)
    tree.write(f'{base}/compiler.stdout', f'GNAT {version}')
    tree.write(f'{base}/source.stdout', '\n'.join(SOURCE))
    tree.write(f'{base}/sleet-identity.stdout', '\n'.join(pv.BROKERS[broker]))
    elf(tree.dir / base / 'build/bin/consumer', gnat_tag(compiler))
    tree.broker_cell(f'{evidence}/wss', broker)
    if task == '115':
        tree.write(f'{base}/build.json', dict(source=list(SOURCE), dirty=False, compiler=f'GNAT {version} x',
                   backend=backend, dependencies=dict(sleet=list(pv.BROKERS[broker]))))
        tree.write(f'{evidence}/result.json', dict(completed=True, sleet_binary_sha256=SHAS[broker]))
    else:
        tree.write(f'{evidence}/result.json', dict(completed=True, development=False, compiler=version, backend=backend))


def build_cpp(tree, test, which):
    name = f'cpp-{test}-{which}'
    tree.stage(name)
    revision, sleet_tree = pv.BROKERS[which]
    short = test.split('-')[0]
    lines = [f'Sleet {revision} (tree {sleet_tree}) clean; built with rustc 1.95.0'
             + (f'; binary sha256 {SHAS[which]}' if short == '008' else '')]
    if short == '008':
        lines = [f'Sleet {revision} (tree {sleet_tree}) clean; rustc 1.95.0; binary sha256 {SHAS[which]}']
        for compiler in pv.CXX:
            lines.append(f'  [{compiler}] CPP_OMS_008_CLIENT_UNIT_COMPLETE checks=141')
            elf(tree.dir / name / f'unit-{compiler}', cxx_tag(compiler))
        for schema in ('002.5.0', '002.6.0'):
            lines.append(f'  [receiver] CPP_OMS_008_RECEIVER_COMPLETE schema={schema} tests=7 checks=156')
        lines += ['passed: UCI 2.5', 'passed: UCI 2.6']
    else:
        for release in ('2.5', '2.6'):
            uci = release.replace('.', '')
            for config in pv.CPP_CONFIGS[short]:
                lines.append(f'  [{config}] {pv.CPP_COMPLETE[short]} uci={uci} tests=2 checks=200')
                lines.append(f'passed: UCI {release} {config} (checks=200)')
                elf(tree.dir / name / f'build-{uci}-{config}/real_test',
                    cxx_tag('clang++' if config.startswith('clang') else 'g++'))
    lines.append(pv.CPP_FINAL[short].format(revision))
    tree.write(f'{name}.log', '\n'.join(lines))
    tree.write(f'{name}.exit', '0')


def build_client(tree, compiler, which):
    name = f'cpp-client-{compiler}-{which}'
    tree.stage(name)
    tag = '' if which == 'corrected' else '-baseline'
    scratch = f'cpp-client-{compiler}'
    revision = pv.BROKERS[which][0]
    labels = ['cpp-oms-009', 'cpp-oms-010', 'cpp-oms-012'] + (
        ['build', 'cpp-oms-013-stage', 'cpp-oms-013'] if which == 'corrected' else [])
    tree.write(f'{name}.log', '\n'.join(f'CAMPAIGN {label}{tag} compiler={compiler} exit=0' for label in labels))
    tree.write(f'{name}.exit', '0')
    tree.write(f'{scratch}/build.exit', '0')
    tree.write(f'{scratch}/build.log', pv.CXX[compiler][0])  # also for the baseline reuse
    elf(tree.dir / scratch / 'bin/cpp-uci-client-uci25', cxx_tag(compiler))
    for label in labels:
        content = []
        for release in ('2.5', '2.6'):
            if label == 'cpp-oms-009':
                content.append(f'CPP_OMS_009 UCI {release}: real Sleet, receiver and setup cases PASS')
            if label == 'cpp-oms-010':
                content.append(f'CPP_OMS_010 UCI {release}: pinned Sleet, receiver and setup cases PASS')
            if label in ('cpp-oms-012', 'cpp-oms-013'):
                content.append(f'CPP_OMS_012 UCI {release}: verified peer, TLS negatives, rollback and shutdown PASS')
                content.append(f'CPP_OMS_014 UCI {release}: candidate Sleet {revision} WS exit 0; verified WSS A/B/C '
                               'exit 0 with one reciprocal broker Close' if which == 'corrected' else
                               f'CPP_OMS_012 UCI {release}: pinned Sleet WS exit 0; verified WSS A/B/C exit 6; x')
        if label == 'cpp-oms-013-stage':
            content.append('CPP_OMS_013_DEPLOYMENT_CONTROLS PASS')
        if label == 'build':  # the campaign's build log starts with `$CXX --version | head -1`
            content = [pv.CXX[compiler][0]]
        tree.write(f'{scratch}/{label}{tag}.log', '\n'.join(content) or 'ok')
        tree.write(f'{scratch}/{label}{tag}.exit', '0')
    for uci in ('25', '26'):
        refusal = "value '000' is not a valid xs:hexBinary" if which == 'corrected' else 'accepted'
        tree.write(f'{scratch}/evidence-009{tag}/{uci}/sleet.log', refusal)


def build_c011(tree, which):
    name = f'cpp-011-verified-wss-{which}'
    tree.stage(name)
    revision, sleet_tree = pv.BROKERS[which]
    scratch = tree.dir / f'cpp-011-{which}' / 'cpp-oms-011.abc123'
    built = scratch / 'sleet-target/release/sleet'
    lines = [f'CPP-OMS-011 evidence: {scratch}', f'Sleet {revision} tree {sleet_tree}', f'{SHAS[which]}  {built}',
             '/usr/bin/g++-14', 'g++-14 (Debian 14.2.0-19) 14.2.0', '/usr/bin/clang++-19', pv.CXX['clang++'][0]]
    for _ in range(2):
        lines += ['CPP_OMS_003_OWP_UNIT_COMPLETE tests=6 checks=101', 'CPP_OMS_003_MOCK_COMPLETE tests=30 checks=364',
                  'CPP_OMS_003_SHUTDOWN_COMPLETE tests=12 checks=217', 'CPP_OMS_003_OAM_COMPLETE tests=1 checks=13',
                  'CPP_OMS_003_REAL_LOG_COMPLETE uci=25 tests=2 checks=9', 'CPP_OMS_011_SLEET_WSS_COMPLETE 002.5.0 x',
                  'CPP_OMS_003_REAL_LOG_COMPLETE uci=26 tests=2 checks=9', 'CPP_OMS_011_SLEET_WSS_COMPLETE 002.6.0 x']
    lines += ['CPP_OMS_011_WSS_MATRIX_COMPLETE'] * 4
    lines.append('CPP-OMS-011 qualification complete for the configurations listed above')
    tree.write(f'{name}.log', '\n'.join(lines))
    tree.write(f'{name}.exit', '0')
    for directory, compiler in (('g++-14', 'g++'), ('clang++-19', 'clang++')):
        elf(scratch / directory / 'log-25', cxx_tag(compiler))
    for sanitizer in ('asan-ubsan', 'tsan'):
        tree.write(f'cpp-011-{which}/cpp-oms-011.abc123/{sanitizer}/matrix.jsonl', 'CPP_OMS_011_WSS_MATRIX_COMPLETE')


def build_rust(tree, which):
    name = f'rust-ordinary-{which}'
    tree.stage(name)
    exact, suffix = pv.rust_markers(which)
    lines = list(exact) + [f'test standalone_runtime_joins ... {m}' for m in suffix]
    lines += [f'  /home/u/.rustup/toolchains/{pv.RUST}/bin/rustc --edition', 'QUALIFICATION_STAGE end label=cargo elapsed_seconds=1 exit=0',
              'QUALIFICATION_STAGE end label=py005 elapsed_seconds=1 exit=0', pv.PY_STAGE_MARKERS['py005']]
    for stage, marker in pv.PY_STAGE_MARKERS.items():
        if stage != 'py005':
            for py in ('/v/3.11/python', '/v/3.13/python'):
                lines += [f'QUALIFICATION_STAGE end label={stage}-{py} elapsed_seconds=1 exit=0', marker]
    for runner in ('registered', 'owned'):
        for version in pv.PYTHON:
            for policy in ('normal', 'optimized'):
                lines.append(f'QUALIFICATION_STAGE end label={runner}-{version}-{policy} elapsed_seconds=1 exit=0')
                lines += [f'PY-OMS-020/021/022 {suite}: {n} passed' for suite, n in pv.PY_SUITES.items()] * 2
                receipt = dict(identity=dict(sha=SOURCE[0], tree=SOURCE[1], python=version, optimization=policy,
                               python_version=pv.PYTHON[version] + ' (main)', sleet_revision=pv.BROKERS[which][0],
                               sleet_tree=pv.BROKERS[which][1], sleet_binary_sha256=SHAS[which],
                               **({'sleet_selection': pv.qb.CORRECTED} if which == 'corrected' else {})),
                               execution=dict(status='success', tests_run=9, tests_passed=9, failures=0, errors=0,
                                              skipped=0), test_ids=[f't{i}' for i in range(9)])
                if runner == 'owned':
                    tree.write(f'{which}-rust-tmp/ci004-python-sleet/{version}-{policy}/result.json', receipt)
    if which == 'corrected':
        lines.append('CLIENT_DECODER_REJECTED independent MSG and same-subscription recovery: PASSED')
    lines.append('QUALIFICATION_TOTAL elapsed_seconds=99 exit=0')
    tree.write(f'{name}.log', '\n'.join(lines))
    tree.write(f'{name}.exit', '0')


# ------------------------------------------------------------------ tests
class Base(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tree = Tree(temporary.name)

    def verify(self, campaign, matrix=()):
        self.tree.close()
        return pv.verify(campaign, list(matrix), self.tree.runs(), HEAD)[0]

    def assertAccepted(self, campaign, matrix=()):
        errors = self.verify(campaign, matrix)
        self.assertEqual(errors, [], campaign)

    def assertRejected(self, campaign, matrix=(), contains=''):
        errors = self.verify(campaign, matrix)
        self.assertTrue(errors, f'{campaign}: incorrect association was accepted')
        if contains:
            self.assertTrue(any(contains in e for e in errors), errors)

    def edit(self, relative, function):
        path = self.tree.dir / relative
        path.write_text(function(path.read_text()))


class AdaOriginal(Base):
    MATRIX = ledger.required_inventory()['ada-task101-default-14']

    def setUp(self):
        super().setUp()
        build_ada(self.tree, '101', '14', 'default', self.MATRIX)
        self.campaign = 'ada/task101-default-14'

    def test_complete_evidence_is_accepted(self):
        self.assertAccepted('ada-task101-default-14', self.MATRIX)

    def test_wrong_oms_source_revision(self):
        self.tree.write(f'{self.campaign}/source.stdout', f'{"0" * 40}\n{SOURCE[1]}')
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'OMS source')

    def test_wrong_oms_tree(self):
        self.tree.write('oms-source.txt', f'{SOURCE[0]}\n{"0" * 40}')
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'OMS tree')

    def test_wrong_broker_revision_in_one_cell(self):
        self.tree.broker_cell(f'{self.campaign}/{self.MATRIX[3]}/sleet', 'corrected')
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'did not execute broker')

    def test_substituted_broker_executable(self):
        self.tree.write(f'{self.campaign}/{self.MATRIX[0]}/sleet/sleet-binary.sha256', 'd' * 64)
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'different baseline broker executable')

    def test_wrong_compiler_identity(self):
        self.tree.write(f'{self.campaign}/gnat-version.stdout', 'GNAT 16.1.0')
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'compiler is not GNAT 14.2.0')

    def test_cell_executable_built_by_other_compiler(self):
        elf(self.tree.dir / self.campaign / self.MATRIX[2] / 'bin/dlz_consumer', gnat_tag('16'))
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'was not built by GNAT 14.2.0')

    def test_missing_completion_marker(self):
        self.edit('ada/ada-task101-default-14.log', lambda t: t.replace('TASK101_QUALIFICATION_COMPLETE', 'X'))
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'QUALIFICATION_COMPLETE')

    def test_wrong_execution_count(self):
        self.edit('ada/ada-task101-default-14.log', lambda t: t.replace(f' {len(self.MATRIX)}\n', ' 11\n'))
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'QUALIFICATION_COMPLETE')

    def test_duplicated_cell_completion(self):
        self.edit('ada/ada-task101-default-14.log', lambda t: t + f'TASK101_CELL_COMPLETE 14.2.0 {self.MATRIX[0]}\n')
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'cell completion count')

    def test_two_cells_share_one_evidence_directory(self):
        a, b = (self.tree.dir / self.campaign / cell for cell in self.MATRIX[:2])
        shutil.rmtree(b / 'sleet')
        (b / 'sleet').symlink_to(a / 'sleet')
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'shared between cells')

    def test_cell_evidence_executed_another_cells_consumer(self):
        other = self.tree.dir / self.campaign / self.MATRIX[1] / 'bin/dlz_consumer'
        self.tree.write(f'{self.campaign}/{self.MATRIX[0]}/sleet/consumer.command.json', [str(other)])
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'its own consumer')

    def test_stale_evidence_from_before_the_stage(self):
        path = self.tree.dir / self.campaign / self.MATRIX[4] / 'sleet/result.json'
        old = time.time() - 86400
        os.utime(path, (old, old))
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'outside its launcher stage window')

    def test_stage_not_recorded_by_the_launcher(self):
        self.tree.stages = [s for s in self.tree.stages if s[0] != 'ada-task101-default-14']
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'recorded 0 times')

    def test_stage_recorded_twice(self):
        self.tree.stage('ada-task101-default-14')
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'recorded 2 times')

    def test_exit_file_disagrees_with_launcher(self):
        self.tree.stages = [(n, 1 if n == 'ada-task101-default-14' else c, s) for n, c, s in self.tree.stages]
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'is not the stage exit')

    def test_generator_not_from_manifest(self):
        self.tree.write(f'{self.campaign}/generator.sha256', 'e' * 64)
        self.assertRejected('ada-task101-default-14', self.MATRIX, 'manifest generator')

    def test_unrelated_head_change_in_input_path(self):
        with mock.patch.object(pv, 'changed', return_value=['scripts/task101/sleet.py']):
            self.assertRejected('ada-task101-default-14', self.MATRIX, 'differs from the reviewed head in input')

    def test_later_documentation_change_is_allowed(self):
        with mock.patch.object(pv, 'changed', return_value=['docs/task-cpp-oms-014r2-corrected-sleet.md',
                                                            'scripts/cpp_oms_014/ledger.py']):
            self.assertAccepted('ada-task101-default-14', self.MATRIX)


class AdaReplay(Base):
    MATRIX = ledger.required_inventory()['ada-task104-corrected']

    def setUp(self):
        super().setUp()
        for compiler in pv.GNAT:
            build_ada(self.tree, '104', compiler, 'default', ledger.required_inventory()[f'ada-task104-default-{compiler}'])
        build_replay(self.tree, '104', self.MATRIX)

    def test_complete_replay_is_accepted(self):
        self.assertAccepted('ada-task104-corrected', self.MATRIX)

    def test_replay_of_other_compilers_consumer(self):
        key = next(k for k in self.MATRIX if k.startswith('16/'))
        cell = key.split('/')[1]
        wrong = self.tree.dir / 'ada/task104-default-14' / cell / 'bin/survivability_consumer'
        self.tree.write(f'ada/task104-corrected/16.1.0/{cell}/consumer.command.json', [str(wrong)])
        self.assertRejected('ada-task104-corrected', self.MATRIX, "campaign's own consumer")

    def test_replay_against_original_broker(self):
        cell = self.MATRIX[0].split('/')[1]
        self.tree.broker_cell(f'ada/task104-corrected/14.2.0/{cell}', 'baseline')
        self.assertRejected('ada-task104-corrected', self.MATRIX, 'did not execute broker')

    def test_decoder_peer_never_injected(self):
        cell = self.MATRIX[1].split('/')[1]
        self.tree.write(f'ada/task104-corrected/14.2.0/{cell}/decoder-peer.json', dict(injected=0, errors=[]))
        self.assertRejected('ada-task104-corrected', self.MATRIX, 'decoder peer')

    def test_replay_summary_missing_cell(self):
        summary = self.tree.dir / 'ada/task104-corrected/summary.json'
        data = json.loads(summary.read_text())
        data['cells'].pop()
        summary.write_text(json.dumps(data))
        self.assertRejected('ada-task104-corrected', self.MATRIX, 'exactly the verified matrix')

    def test_original_campaign_absent(self):
        self.tree.stages = [s for s in self.tree.stages if s[0] != 'ada-task104-default-16']
        self.assertRejected('ada-task104-corrected', self.MATRIX, 'not uniquely recorded')


class Task100(Base):
    MATRIX = ledger.required_inventory()['ada-task100-corrected-16']

    def setUp(self):
        super().setUp()
        build_ada(self.tree, '100', '16', 'corrected', self.MATRIX)

    def test_complete_task100_is_accepted(self):
        self.assertAccepted('ada-task100-corrected-16', self.MATRIX)

    def test_task100_real_broker_cell_used_original_pin(self):
        self.tree.broker_cell('ada/task100-corrected-16/oam-portable-Check-O2/sleet', 'baseline')
        self.assertRejected('ada-task100-corrected-16', self.MATRIX, 'did not execute broker')

    def test_task100_without_real_broker(self):
        path = self.tree.dir / 'ada/task100-corrected-16/result.json'
        path.write_text(json.dumps(dict(json.loads(path.read_text()), real_sleet=False)))
        self.assertRejected('ada-task100-corrected-16', self.MATRIX, 'completed GNAT')

    def test_task100_local_suite_count(self):
        self.tree.write('ada/task100-corrected-16/qualified-lossless-Normal-O0-local.stdout',
                        'TASK100_LOCAL_SUITE_COMPLETE 43')
        self.assertRejected('ada-task100-corrected-16', self.MATRIX, 'local suite')


class Wss(Base):
    def setUp(self):
        super().setUp()
        self.matrix = ledger.required_inventory()['ada-task112-wss-corrected']
        for cell in self.matrix:
            build_wss(self.tree, '112', 'corrected', cell)

    def test_complete_wss_is_accepted(self):
        self.assertAccepted('ada-task112-wss-corrected', self.matrix)

    def test_cell_evidence_from_other_backend(self):
        self.tree.write('ada/task112-wss-corrected-14-mbedtls/result.json',
                        dict(completed=True, development=False, compiler='14.2.0', backend='openssl'))
        self.assertRejected('ada-task112-wss-corrected', self.matrix, 'acceptance run')

    def test_dependency_set_names_original_broker(self):
        self.tree.write('ada/task112-wss-corrected-16-openssl/sleet-identity.stdout', '\n'.join(pv.BROKERS['baseline']))
        self.assertRejected('ada-task112-wss-corrected', self.matrix, 'dependency set')

    def test_development_run_is_not_acceptance(self):
        self.tree.write('ada/task112-wss-corrected-16-mbedtls/result.json',
                        dict(completed=True, development=True, compiler='16.1.0', backend='mbedtls'))
        self.assertRejected('ada-task112-wss-corrected', self.matrix, 'acceptance run')

    def test_missing_verifier_marker(self):
        self.tree.write('ada/ada-task112-wss-corrected-14-openssl.log', 'TASK112_QUALIFICATION_COMPLETE 14.2.0 openssl')
        self.assertRejected('ada-task112-wss-corrected', self.matrix, 'VERIFIED')

    def test_task115_executed_other_broker_binary(self):
        build_wss(self.tree, '115', 'corrected', '16-openssl')
        self.tree.write('ada/task115-wss-corrected-16-openssl/result.json', dict(completed=True, sleet_binary_sha256=BASELINE))
        errors = self.verify('ada-task115-wss-corrected', ['16-openssl'])
        self.assertTrue(any('manifest broker' in e for e in errors), errors)


class Cpp(Base):
    def test_script_lane_accepted_and_rejections(self):
        build_cpp(self.tree, '004-position-report', 'corrected')
        self.assertAccepted('cpp-004-position-report-corrected')
        for mutate, reason in (
                (lambda t: t.replace('53393423', 'e38f61d8'), 'broker identity'),
                (lambda t: t.replace('passed: UCI 2.6 clang-tsan (checks=200)\n', ''), 'not exactly'),
                (lambda t: t + 'SKIPPED (not claimed as a pass): clang++ not installed\n', 'skipped'),
                (lambda t: t.replace('checks=200\n', 'checks=201\n', 1), 'occurs 0 times')):
            with self.subTest(reason):
                original = (self.tree.dir / 'cpp-004-position-report-corrected.log').read_text()
                self.edit('cpp-004-position-report-corrected.log', mutate)
                self.assertRejected('cpp-004-position-report-corrected', contains=reason)
                (self.tree.dir / 'cpp-004-position-report-corrected.log').write_text(original)

    def test_script_binary_from_wrong_compiler(self):
        build_cpp(self.tree, '003-real-log-sleet', 'baseline')
        elf(self.tree.dir / 'cpp-003-real-log-sleet-baseline/build-26-clang-strict/real_test', cxx_tag('g++'))
        self.assertRejected('cpp-003-real-log-sleet-baseline', contains='clang++ 19.1.7')

    def test_008_substituted_broker(self):
        build_cpp(self.tree, '008-log-client', 'corrected')
        self.assertAccepted('cpp-008-log-client-corrected')
        self.edit('cpp-008-log-client-corrected.log', lambda t: t.replace(CORRECTED, 'f' * 64))
        self.assertRejected('cpp-008-log-client-corrected', contains='manifest broker')

    def test_client_broker_log_from_other_broker(self):
        build_client(self.tree, 'clang++', 'baseline')
        self.assertAccepted('cpp-client-clang++-baseline')
        self.tree.write('cpp-client-clang++/evidence-009-baseline/26/sleet.log', "value '000' is not a valid xs:hexBinary")
        self.assertRejected('cpp-client-clang++-baseline', contains='was not produced by the baseline broker')

    def test_client_campaign_exit_missing(self):
        build_client(self.tree, 'g++', 'corrected')
        self.assertAccepted('cpp-client-g++-corrected')
        (self.tree.dir / 'cpp-client-g++/cpp-oms-013.exit').unlink()
        self.assertRejected('cpp-client-g++-corrected', contains='cpp-oms-013.exit')

    def test_client_built_by_other_compiler(self):
        build_client(self.tree, 'g++', 'corrected')
        self.tree.write('cpp-client-g++/build.log', pv.CXX['clang++'][0])
        self.assertRejected('cpp-client-g++-corrected', contains='did not use')

    def test_c011_baseline_and_rejections(self):
        build_c011(self.tree, 'baseline')
        self.assertAccepted('cpp-011-verified-wss-baseline')
        for mutate, reason in ((lambda t: t + 'TSan unavailable (not qualified)\n', 'TSan unavailable'),
                               (lambda t: t.replace('CPP_OMS_011_WSS_MATRIX_COMPLETE\n', '', 1), 'offline matrix'),
                               (lambda t: t.replace(pv.BROKERS['baseline'][0], pv.BROKERS['corrected'][0]), 'did not build')):
            with self.subTest(reason):
                original = (self.tree.dir / 'cpp-011-verified-wss-baseline.log').read_text()
                self.edit('cpp-011-verified-wss-baseline.log', mutate)
                self.assertRejected('cpp-011-verified-wss-baseline', contains=reason)
                (self.tree.dir / 'cpp-011-verified-wss-baseline.log').write_text(original)


class Rust(Base):
    def setUp(self):
        super().setUp()
        build_rust(self.tree, 'corrected')

    def test_complete_runner_is_accepted(self):
        self.assertAccepted('rust-ordinary-corrected')

    def test_python_receipt_from_other_interpreter(self):
        path = self.tree.dir / 'corrected-rust-tmp/ci004-python-sleet/3.13-optimized/result.json'
        data = json.loads(path.read_text())
        data['identity']['python_version'] = '3.13.5 (main)'
        path.write_text(json.dumps(data))
        self.assertRejected('rust-ordinary-corrected', contains='CPython 3.13.16')

    def test_python_receipt_from_original_broker(self):
        path = self.tree.dir / 'corrected-rust-tmp/ci004-python-sleet/3.11-normal/result.json'
        data = json.loads(path.read_text())
        data['identity'].update(sleet_revision=pv.BROKERS['baseline'][0], sleet_binary_sha256=BASELINE)
        path.write_text(json.dumps(data))
        self.assertRejected('rust-ordinary-corrected', contains='did not execute the corrected broker')

    def test_python_receipt_from_other_source(self):
        path = self.tree.dir / 'corrected-rust-tmp/ci004-python-sleet/3.11-optimized/result.json'
        data = json.loads(path.read_text())
        data['identity']['sha'] = '1' * 40
        path.write_text(json.dumps(data))
        self.assertRejected('rust-ordinary-corrected', contains='not the run source')

    def test_skipped_python_test(self):
        path = self.tree.dir / 'corrected-rust-tmp/ci004-python-sleet/3.13-normal/result.json'
        data = json.loads(path.read_text())
        data['execution'].update(skipped=1, tests_passed=8)
        path.write_text(json.dumps(data))
        self.assertRejected('rust-ordinary-corrected', contains='complete successful execution')

    def test_unexpected_rust_toolchain(self):
        self.edit('rust-ordinary-corrected.log', lambda t: t + '/x/.rustup/toolchains/1.80.0-x86_64-unknown-linux-gnu/bin/rustc\n')
        self.assertRejected('rust-ordinary-corrected', contains='unexpected Rust toolchains')

    def test_python_stage_executed_twice(self):
        self.edit('rust-ordinary-corrected.log',
                  lambda t: t + 'QUALIFICATION_STAGE end label=owned-3.11-normal elapsed_seconds=1 exit=0\n')
        self.assertRejected('rust-ordinary-corrected', contains='owned-3.11-normal executed 2 times')

    def test_python_suite_count_changed(self):
        self.edit('rust-ordinary-corrected.log', lambda t: t.replace('test_wss.py: 5 passed', 'test_wss.py: 4 passed'))
        self.assertRejected('rust-ordinary-corrected', contains='test_wss.py: 5 passed')

    def test_python_runner_stage_missing_its_suites(self):
        self.edit('rust-ordinary-corrected.log', lambda t: t.replace('PY-OMS-020/021/022 test_cli.py: 13 passed\n', '', 2))
        self.assertRejected('rust-ordinary-corrected', contains='expected 16')

    def test_baseline_marker_in_corrected_run(self):
        self.edit('rust-ordinary-corrected.log',
                  lambda t: t + f'real pinned Sleet ({pv.BROKERS["baseline"][0]}): PASSED\n')
        self.assertRejected('rust-ordinary-corrected', contains='records the baseline broker')


class Gate(Base):
    def setUp(self):
        super().setUp()
        self.tree.stage('gate-corrected')
        executable = self.tree.dir / 'gate-corrected/sleet'
        elf(executable, b'x')
        identity = dict(zip(('repository', 'revision', 'tree', 'lock_sha256'), pv.qb.PINS[pv.qb.CORRECTED]),
                        selection=pv.qb.CORRECTED, compiler='rustc 1.95.0\nrelease: 1.95.0', executable=str(executable),
                        executable_sha256=pv.digest(executable))
        self.tree.write('gate-corrected/admission.json', dict(broker=identity, oms_commit=SOURCE[0], oms_tree=SOURCE[1], rows=[1]))
        self.tree.write('gate-corrected/acceptance.json', dict(passed=True, errors=[]))
        self.tree.write('gate-corrected.log', f'CPP-OMS-014R2 {pv.qb.CORRECTED}: 400 admission and 8 Close expectations verified')
        self.tree.write('gate-corrected.exit', '0')
        self.campaign = f'admission-400+8 {ledger.CORRECTED}'

    def verify_gate(self, acceptance=lambda report, selection: []):
        self.tree.close()
        return pv.verify(self.campaign, [], self.tree.runs(), HEAD, acceptance)[0]

    def test_gate_accepted(self):
        self.assertEqual(self.verify_gate(), [])

    def test_gate_recorded_uncommitted_or_other_source(self):
        path = self.tree.dir / 'gate-corrected/admission.json'
        data = json.loads(path.read_text())
        data['oms_commit'] = 'dc89a8677d8240e1bb103e093a7379dd4ae1f537'
        path.write_text(json.dumps(data))
        self.assertTrue(any('not the run source' in e for e in self.verify_gate()))

    def test_gate_report_recomputation_fails(self):
        self.assertTrue(any('independent 400+8' in e for e in self.verify_gate(lambda r, s: ['row 7 differs'])))

    def test_gate_executable_substituted_after_probe(self):
        (self.tree.dir / 'gate-corrected/sleet').write_bytes(b'\x7fELFother')
        self.assertTrue(any('substituted' in e for e in self.verify_gate()))

    def test_gate_probed_other_broker(self):
        path = self.tree.dir / 'gate-corrected/admission.json'
        data = json.loads(path.read_text())
        data['broker']['revision'] = pv.BROKERS['baseline'][0]
        path.write_text(json.dumps(data))
        self.assertTrue(any('not corrected-53393423' in e for e in self.verify_gate()))


class LedgerIntegration(Base):
    def test_record_must_name_the_located_evidence(self):
        build_cpp(self.tree, '005-amti-settings', 'baseline')
        self.tree.close()
        decoy_exit, decoy_log = self.tree.write('decoy.exit', '0'), self.tree.write('decoy.log', 'MARKER')
        record = {field: 'x' for field in ledger.FIELDS}
        record.update(campaign='cpp-005-amti-settings-baseline', exit_file=str(decoy_exit),
                      evidence=str(decoy_log), markers=['MARKER'])
        result, _, reasons = ledger.evaluate(record, self.tree.runs(), HEAD)
        self.assertEqual(result, 'FAIL')
        self.assertTrue(any('not the evidence provenance located' in r for r in reasons), reasons)
        record.update(exit_file=str(self.tree.dir / 'cpp-005-amti-settings-baseline.exit'),
                      evidence=str(self.tree.dir / 'cpp-005-amti-settings-baseline.log'), markers=[])
        self.assertEqual(ledger.evaluate(record, self.tree.runs(), HEAD)[0], 'PASS')

    def test_every_required_campaign_has_a_provenance_rule(self):
        self.tree.close()
        for name, matrix in ledger.required_inventory().items():
            with self.subTest(name):
                errors = pv.verify(name, matrix, self.tree.runs(), HEAD)[0]
                self.assertFalse(any('no reviewed provenance rule' in e for e in errors), errors)
                self.assertTrue(errors, 'empty evidence was accepted')

    def test_manifest_detects_replaced_executable(self):
        self.tree.close()
        brokers = self.tree.dir.parent / 'brokers'
        for name in ('generator', 'corrected', 'baseline'):
            (brokers / name).write_bytes(name.encode())
        rows = [f'{pv.digest(brokers / n)}  {brokers / n}' for n in ('generator', 'corrected', 'baseline')]
        (self.tree.dir / 'executables.sha256').write_text('\n'.join(rows) + '\n')
        (brokers / 'baseline').write_bytes(b'replaced')
        run = pv.Run.load(self.tree.dir, verify_manifest=False)
        with mock.patch.object(pv.qb, 'verify_installed', return_value=dict(executable_sha256=run.executables['corrected']['sha256'])), \
                mock.patch.object(pv.qb, 'verify', return_value={}):
            errors = run.manifest_errors()
        self.assertEqual(len(errors), 1)
        self.assertIn('baseline executable changed', errors[0])


if __name__ == '__main__':
    unittest.main()