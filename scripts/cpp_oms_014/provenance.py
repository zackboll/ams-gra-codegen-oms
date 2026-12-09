#!/usr/bin/env python3
"""CPP-OMS-014R2 independent evidence provenance (test-only).

ledger.py marks a campaign PASS only when this module also accepts its evidence.
Nothing here comes from the records file or from a runner's own summary. The
run directories are named on the ledger command line. Each campaign's launcher
stage, evidence locations, broker, toolchain, markers, counts and cells come
from this reviewed module and ledger.required_inventory(). Required:

1. Exact OMS source. The run's oms-source.txt and every source the campaign
   records itself name one commit and its exact tree. That commit is an
   ancestor of the reviewed head and differs from it only in LATER paths that
   are not an executed input of that campaign.
2. Exact broker. Revision and tree match in every per-cell record, and the
   executable SHA-256 is bound to the run manifest. The corrected broker is
   bound to its installed build receipt, the baseline to its clean checkout.
3. Expected GNAT / GCC / Clang / CPython / rustc. Read from the recorded tool
   output and from the built executables themselves.
4. The reviewed completion markers.
5. The actual execution counts.
6. One distinct evidence directory per matrix cell, whose consumer is that
   cell's own executable. For a replay, the executable comes from the verified
   original campaign for the same compiler.
7. Fresh evidence. Exactly one launcher stage per campaign stage, its exit
   equal to the exit file, and every checked file written inside that stage's
   window. Copied, stale or substituted evidence fails.
"""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import qualification_broker as qb  # noqa: E402

BROKERS = {'corrected': tuple(qb.PINS[qb.CORRECTED][1:3]), 'baseline': tuple(qb.PINS['baseline'][1:3])}
SELECTIONS = {'corrected': qb.CORRECTED, 'baseline': 'baseline'}
GNAT = {'14': '14.2.0', '16': '16.1.0'}
CXX = {'g++': ('g++ (Debian 14.2.0-19) 14.2.0', b'GCC: (Debian 14.2.0-19) 14.2.0'),
       'clang++': ('Debian clang version 19.1.7 (3+b1)', b'Debian clang version 19.1.7')}
PYTHON = {'3.11': '3.11.17', '3.13': '3.13.16'}
RUST = '1.95.0-x86_64-unknown-linux-gnu'
# The ordinary runner's documented Task049-077 stages use the repository default.
RUSTUP = {RUST, 'stable-x86_64-unknown-linux-gnu'}
SLACK = 2.0
CONSUMERS = {'100': 'generated_consumer', '101': 'dlz_consumer', '102': 'log_consumer', '103': 'rdma_consumer',
             '104': 'survivability_consumer', '105': 'survivability_consumer', '106': 'multimessage_consumer'}
# Paths that may differ between the source a campaign executed and the reviewed
# head: {path or prefix/: campaign-name prefixes for which it IS an executed input}.
# Those campaigns must have executed the head's bytes. Any other difference fails.
LATER = {
    'docs/': (),
    'scripts/cpp_oms_014/ledger.py': (),
    'scripts/cpp_oms_014/provenance.py': (),
    'scripts/cpp_oms_014/reconcile_ada_pack.py': (),
    'scripts/test_cpp_oms_014r2_acceptance.py': (),
    'scripts/test_cpp_oms_014r2_provenance.py': (),
    'scripts/test_ada_decoder_peer.py': (),
    'scripts/ada_deep_pack/inventory.json': (),
    'scripts/ada_deep_pack/source-reconciliation.json': (),
    'scripts/task100/real_sleet.py': ('ada-task100-',),
}
CPP_CONFIGS = {'003': ('gcc-strict', 'clang-strict', 'gcc-asan-ubsan'),
               '004': ('gcc-strict', 'clang-strict', 'gcc-asan-ubsan', 'gcc-tsan', 'clang-asan-ubsan', 'clang-tsan'),
               '005': ('gcc-strict', 'clang-strict', 'gcc-asan-ubsan', 'gcc-tsan', 'clang-asan-ubsan', 'clang-tsan')}
CPP_COMPLETE = {'003': 'CPP_OMS_003_REAL_LOG_COMPLETE', '004': 'CPP_OMS_004_REAL_POSITION_REPORT_COMPLETE',
                '005': 'CPP_OMS_005_REAL_AMTI_SETTINGS_COMPLETE'}
CPP_FINAL = {'003': 'CPP-OMS-003 real Log through pinned Sleet {}: PASS (UCI 2.5 and 2.6)',
             '004': 'CPP-OMS-004 Float64 codec and authentic PositionReport through pinned Sleet {}: '
                    'PASS for everything listed above',
             '005': 'CPP-OMS-005 bounded-ASCII codec and authentic AMTI_SettingsCommand through pinned Sleet {}: '
                    'PASS for everything listed above',
             '008': 'CPP-OMS-008 standalone C++ UCI Log receiver through pinned Sleet {}: PASS (2.5 2.6)'}
PY_SUITES = {'test_cli.py': 13, 'test_session.py': 10, 'test_real_sleet.py': 4, 'test_wss.py': 5,
             'test_multimessage.py': 12, 'test_real_sleet_with_log.py': 4, 'test_survivability_cli.py': 6,
             'test_survivability.py': 11, 'test_real_sleet_with_survivability.py': 4,
             'test_wss_survivability.py': 2, 'test_installed_cli.py': 8, 'test_installed_real_sleet.py': 6}
PY_STAGE_MARKERS = {'py005': 'PY005 PINNED SLEET RECEIPT AND TYPED DELIVERY: PASSED',
                    'py006': 'PY006 PINNED SLEET HEADER RECEIPT AND TYPED DELIVERY: PASSED',
                    'py007': 'PY007 PINNED SLEET INHERITED RECORD: PASSED',
                    'py008': 'PY008 PINNED SLEET FLOAT64: PASSED', 'py009': 'PY009 PINNED SLEET DATETIME: PASSED',
                    'py010': 'PY010 PINNED SLEET VISIBLE ASCII: PASSED'}


def digest(path):
    with Path(path).open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args], text=True, stderr=subprocess.DEVNULL).strip()


def elf(path):
    try:
        with Path(path).open('rb') as stream:
            return os.access(path, os.X_OK) and stream.read(4) == b'\x7fELF'
    except OSError:
        return False


def changed(revision, head):
    """Paths that differ between an executed source and the reviewed head."""
    return git('diff', '--name-only', revision, head).splitlines()


def later_allowed(campaign, path):
    for key, inputs in LATER.items():
        if path == key or (key.endswith('/') and path.startswith(key)):
            return not any(campaign.startswith(prefix) for prefix in inputs)
    return False


def stamp(text):
    return datetime.strptime(text, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc).timestamp()


class Run:
    """One launcher run directory: sequence.log, oms-source.txt, executables.sha256."""

    def __init__(self, directory, source, stages, executables, errors=()):
        self.dir, self.source, self.stages = Path(directory), tuple(source), stages
        self.executables, self.errors = executables, list(errors)

    @classmethod
    def load(cls, directory, verify_manifest=True):
        directory = Path(directory).resolve()
        errors, stages, executables = [], {}, {}
        source = tuple((directory / 'oms-source.txt').read_text().split())
        for line in (directory / 'sequence.log').read_text().splitlines():
            start = re.fullmatch(r'STAGE_START (\S+) (\S+)', line)
            end = re.fullmatch(r'STAGE_END (\S+) exit=(\d+) (\S+)', line)
            if start:
                stages.setdefault(start[1], []).append(dict(start=stamp(start[2])))
            elif end:
                entries = stages.get(end[1]) or [{}]
                if 'end' in entries[-1]:
                    entries.append({})
                entries[-1].update(exit=int(end[2]), end=stamp(end[3]))
                stages[end[1]] = entries
        rows = [line.split(None, 1) for line in (directory / 'executables.sha256').read_text().splitlines()]
        if len(rows) != 3:
            errors.append(f'{directory}: executables.sha256 must name generator, corrected and baseline')
        for name, (sha, path) in zip(('generator', 'corrected', 'baseline'), rows):
            executables[name] = dict(sha256=sha, path=Path(path.strip()))
        run = cls(directory, source, stages, executables, errors)
        if verify_manifest and not errors:
            run.errors += run.manifest_errors()
        return run

    def manifest_errors(self):
        errors = []
        for name, entry in self.executables.items():
            if not entry['path'].is_file() or digest(entry['path']) != entry['sha256']:
                errors.append(f'{self.dir}: {name} executable changed or missing since the run manifest')
        try:
            receipt = qb.verify_installed(qb.CORRECTED, self.executables['corrected']['path'])
            if receipt['executable_sha256'] != self.executables['corrected']['sha256']:
                errors.append(f'{self.dir}: corrected executable is not the installed build receipt')
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
            errors.append(f'{self.dir}: corrected broker receipt: {error}')
        try:
            qb.verify('baseline', self.executables['baseline']['path'].parents[2])
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            errors.append(f'{self.dir}: baseline broker checkout: {error}')
        return errors


class Check:
    def __init__(self, campaign, head):
        self.campaign, self.head, self.errors, self.located = campaign, head, [], set()

    def fail(self, message):
        self.errors.append(f'{self.campaign}: {message}')

    def require(self, condition, message):
        if not condition:
            self.fail(message)
        return bool(condition)

    def text(self, path):
        try:
            return Path(path).read_text(errors='replace')
        except OSError:
            self.fail(f'missing evidence {path}')
            return ''

    def json(self, path):
        try:
            return json.loads(Path(path).read_text())
        except (OSError, ValueError):
            self.fail(f'missing or unreadable evidence {path}')
            return {}

    def exit_zero(self, path):
        self.require(self.text(path).strip() == '0', f'{path} does not record exit 0')

    def stage(self, runs, name):
        found = [(run, entry) for run in runs for entry in run.stages.get(name, [])]
        if not self.require(len(found) == 1, f'launcher stage {name} recorded {len(found)} times'):
            return None, None
        run, entry = found[0]
        if not self.require('start' in entry and 'end' in entry, f'launcher stage {name} is incomplete'):
            return None, None
        for error in run.errors:
            self.fail(error)
        self.source(run.source, f'{run.dir}/oms-source.txt')
        return run, entry

    def stage_exit(self, entry, path):
        self.located.add(Path(path).resolve())
        recorded = self.text(path).strip()
        self.require(recorded == str(entry['exit']) and entry['exit'] == 0,
                     f'{path} ({recorded or "absent"}) is not the stage exit {entry["exit"]} or is nonzero')

    def source(self, recorded, origin):
        if not self.require(len(recorded) == 2, f'{origin} must record one OMS revision and tree'):
            return
        revision, tree = recorded
        try:
            actual_tree = git('rev-parse', '--verify', revision + '^{tree}')
            subprocess.run(['git', '-C', str(ROOT), 'merge-base', '--is-ancestor', revision, self.head],
                           check=True, stderr=subprocess.DEVNULL)
            paths = changed(revision, self.head)
        except subprocess.CalledProcessError:
            self.fail(f'{origin}: OMS source {revision} is unknown or not an ancestor of the reviewed head')
            return
        self.require(actual_tree == tree, f'{origin}: OMS tree {tree} is not the tree of {revision}')
        for path in paths:
            self.require(later_allowed(self.campaign, path),
                         f'{origin}: executed source {revision[:12]} differs from the reviewed head in input {path}')

    def same_source(self, recorded, run, origin):
        self.require(tuple(recorded) == run.source, f'{origin} records OMS source {list(recorded)}, '
                     f'not the run source {list(run.source)}')

    def fresh(self, entry, *paths):
        for path in paths:
            try:
                moment = Path(path).stat().st_mtime
            except OSError:
                self.fail(f'missing evidence {path}')
                continue
            self.require(entry['start'] - SLACK <= moment <= entry['end'] + SLACK,
                         f'{path} was written outside its launcher stage window (stale or substituted)')

    def count(self, lines, line, expected, label=None):
        actual = lines.count(line)
        self.require(actual == expected, f'{label or repr(line)} occurs {actual} times, expected {expected}')

    def at_least(self, text, marker, expected):
        actual = text.count(marker)
        self.require(actual >= expected, f'{marker!r} occurs {actual} times, expected at least {expected}')

    def binary(self, path, compiler):
        try:
            data = Path(path).read_bytes()
        except OSError:
            self.fail(f'missing executable {path}')
            return
        if compiler in GNAT:
            wanted = b'GNAT Version: ' + GNAT[compiler].encode()
            others = [b'GNAT Version: ' + v.encode() for c, v in GNAT.items() if c != compiler]
            self.require(wanted in data and not any(o in data for o in others),
                         f'{path} was not built by GNAT {GNAT[compiler]}')
        elif compiler == 'g++':
            self.require(CXX['g++'][1] in data and CXX['clang++'][1] not in data, f'{path} was not built by g++ 14.2.0')
        else:
            self.require(CXX['clang++'][1] in data, f'{path} was not built by clang++ 19.1.7')

    def broker_cell(self, directory, which, run):
        """Per-execution broker record: exact revision/tree and the manifest executable."""
        self.require(self.text(directory / 'sleet-source.txt').split() == list(BROKERS[which]),
                     f'{directory} did not execute broker {BROKERS[which][0]}')
        self.require(self.text(directory / 'sleet-binary.sha256').strip() == run.executables[which]['sha256'],
                     f'{directory} executed a different {which} broker executable')


def rust_markers(which):
    revision = BROKERS[which][0]
    exact = ['RUST-OMS-012 INDEPENDENT CARGO CONSUMER: PASSED', 'RUST-OMS-010 INDEPENDENT CARGO CONSUMER: PASSED',
             'REAL SLEET: PASSED', 'REAL SLEET GENERATED CODEC: PASSED', 'SLEET NON-OAM PROBE: RECORDED',
             'REAL SLEET GENERATED HEXBINARY CODEC: PASSED', 'REAL SLEET GENERATED CONSTRAINED BINARY CODEC: PASSED',
             'TASK071 REAL SLEET POLICY: PASSED', 'TASK077 REAL SLEET CLIENT POLICY: PASSED',
             'REAL UCI POSITIONREPORT THROUGH REAL SLEET: PASSED',
             'REAL UCI SUBSYSTEMSTREAM THROUGH REAL SLEET: PASSED', f'real pinned Sleet ({revision}): PASSED']
    for release in ('25', '26'):
        exact += [f'EXTERNAL FILEMETADATA {release}: PASSED', f'EXTERNAL DLZ {release}: PASSED',
                  f'EXTERNAL RDMA {release}: PASSED']
    suffix = []
    for version in ('002.5.0', '002.6.0'):
        exact += [f'RUST-OMS-012 {version} {m}: PASSED' for m in
                  ('MODEL CODEC', 'TYPED PUBLISH AND INDEPENDENT RECEIVE', 'PINNED SLEET',
                   'SUBSCRIPTION REMOVAL AND CLEANUP', 'CLIENT_DECODER_REJECTED independent MSG')]
        exact += [f'EXTERNAL ORDERSMETADATA {version}: PASSED']
        exact += [f'RUST-OMS-010 {version} {m}: PASSED' for m in
                  ('MODEL CODEC', 'PINNED SLEET', 'SUBSCRIPTION REMOVAL AND CLEANUP')]
        exact += [f'RUST-OMS-006 {version} {m}: PASSED' for m in ('MODEL CODEC BITS AND TIME', 'SLEET AND RECOVERY')]
        exact += [f'RUST-OMS-{t} {version} {m}: PASSED' for t in ('001', '002') for m in ('GOLDEN', 'SLEET AND RECOVERY')]
        exact += [f'RUST-OMS-003 {version} SINGLE CONNECTION AND ISOLATION: PASSED']
        exact += [f'RUST-OMS-004 {version} {m}: PASSED' for m in ('MODEL AND CODEC', 'SINGLE CONNECTION AND ISOLATION')]
        exact += [f'RUST-OMS-007 {version} standalone four-message typed/external/OWP/error/unsubscribe/process '
                  'cleanup: PASSED', f'RUST-OMS-008 {version} bounded reconnection and terminal controls: PASSED',
                  f'RUST-OMS-009 {version} verified WSS interoperability, TLS negatives, recovery and cleanup: PASSED']
        suffix.append(f'RUST_WORKER_REAL_SLEET_JOIN {version} iterations=2000: PASSED')
    return exact, suffix


def verify_rust(check, runs, which):
    name = f'rust-ordinary-{which}'
    run, entry = check.stage(runs, name)
    if run is None:
        return
    log, status = run.dir / f'{name}.log', run.dir / f'{name}.exit'
    check.located.add(log.resolve())
    check.stage_exit(entry, status)
    text = check.text(log)
    lines = text.splitlines()
    exact, suffix = rust_markers(which)
    for marker in exact:
        check.require(marker in lines, f'missing marker {marker!r}')
    for marker in suffix:
        check.require(any(line.endswith(marker) for line in lines), f'missing marker {marker!r}')
    other = 'baseline' if which == 'corrected' else 'corrected'
    check.require(f'real pinned Sleet ({BROKERS[other][0]}): PASSED' not in lines, f'records the {other} broker')
    check.require(re.findall(r'^QUALIFICATION_TOTAL elapsed_seconds=\d+ exit=(\d+)$', text, re.M) == ['0'],
                  'runner total is not exactly one exit=0')
    ends = re.findall(r'^QUALIFICATION_STAGE end label=(\S+) elapsed_seconds=\d+ exit=(\d+)$', text, re.M)
    check.require(ends and all(status == '0' for _, status in ends), 'a runner stage exited nonzero')
    labels = Counter(label for label, _ in ends)
    for runner in ('registered', 'owned'):
        for version in PYTHON:
            for policy in ('normal', 'optimized'):
                check.require(labels[f'{runner}-{version}-{policy}'] == 1,
                              f'Python {runner}-{version}-{policy} executed {labels[f"{runner}-{version}-{policy}"]} times')
    check.require(labels['py005'] == 1, 'py005 did not execute exactly once')
    for stage, marker in PY_STAGE_MARKERS.items():
        executions = 1 if stage == 'py005' else 2
        if stage != 'py005':
            interpreters = [label for label in labels if label.startswith(stage + '-')]
            check.require(len(interpreters) == 2 and all(labels[i] == 1 for i in interpreters),
                          f'{stage} did not execute once per interpreter')
        check.at_least(text, marker, executions)
    check.require(labels['cargo'] >= 1, 'no cargo stage executed')
    # qualification_stage tees each runner line to the log twice (stdout and fd 3):
    # exactly 2 lines x 8 registered/owned stages per suite.
    for suite, tests in PY_SUITES.items():
        marker = f'PY-OMS-020/021/022 {suite}: {tests} passed'
        check.require(text.count(marker) == 16, f'{marker!r} occurs {text.count(marker)} times, expected 16')
    if which == 'corrected':
        check.at_least(text, 'CLIENT_DECODER_REJECTED independent MSG and same-subscription recovery: PASSED', 1)
    toolchains = set(re.findall(r'/\.rustup/toolchains/([^/\s]+)/bin/(?:rustc|cargo)\b', text))
    check.require(RUST in toolchains and toolchains <= RUSTUP, f'unexpected Rust toolchains {sorted(toolchains)}')
    for version, release in PYTHON.items():
        for policy in ('normal', 'optimized'):
            path = run.dir / f'{which}-rust-tmp/ci004-python-sleet/{version}-{policy}/result.json'
            check.located.add(path.resolve())
            receipt = check.json(path)
            identity, execution = receipt.get('identity', {}), receipt.get('execution', {})
            check.same_source((identity.get('sha'), identity.get('tree')), run, path)
            check.require(str(identity.get('python_version', '')).startswith(release + ' ')
                          and identity.get('python') == version and identity.get('optimization') == policy,
                          f'{path} is not CPython {release} {policy}')
            check.require((identity.get('sleet_revision'), identity.get('sleet_tree')) == BROKERS[which]
                          and identity.get('sleet_binary_sha256') == run.executables[which]['sha256']
                          and (identity.get('sleet_selection') == qb.CORRECTED) == (which == 'corrected'),
                          f'{path} did not execute the {which} broker')
            tests = len(receipt.get('test_ids', []))
            check.require(execution.get('status') == 'success' and tests > 0
                          and execution.get('tests_run') == execution.get('tests_passed') == tests
                          and not any(execution.get(k) for k in ('failures', 'errors', 'skipped')),
                          f'{path} does not record a complete successful execution')
            check.fresh(entry, path)
    check.fresh(entry, log, status)


def verify_cpp_script(check, runs, script, which):
    name, test = f'cpp-{script}-{which}', script[:3]
    run, entry = check.stage(runs, name)
    if run is None:
        return
    log, status, scratch = run.dir / f'{name}.log', run.dir / f'{name}.exit', run.dir / name
    check.located.add(log.resolve())
    check.stage_exit(entry, status)
    revision, tree = BROKERS[which]
    lines = check.text(log).splitlines()
    identity = [line for line in lines if line.startswith('Sleet ')]
    check.require(len(identity) == 1 and identity[0].startswith(f'Sleet {revision} (tree {tree}) clean'),
                  f'did not record the {which} broker identity')
    check.require(CPP_FINAL[test].format(revision) in lines, 'missing final PASS line')
    check.require(not any(line.strip().startswith('SKIPPED') for line in lines), 'a configuration was skipped')
    if test == '008':
        match = re.search(rf'binary sha256 ([0-9a-f]{{64}})$', identity[0]) if identity else None
        check.require(match and match[1] == run.executables[which]['sha256'], 'did not execute the manifest broker')
        for compiler in CXX:
            check.require(sum(bool(re.fullmatch(rf'  \[{re.escape(compiler)}\] CPP_OMS_008_CLIENT_UNIT_COMPLETE '
                                                r'checks=[1-9]\d*', line)) for line in lines) == 1,
                          f'{compiler} unit suite did not complete exactly once')
            check.binary(scratch / f'unit-{compiler}', compiler)
            check.fresh(entry, scratch / f'unit-{compiler}')
        for schema in ('002.5.0', '002.6.0'):
            check.require(sum(bool(re.fullmatch(rf'  \[receiver\] CPP_OMS_008_RECEIVER_COMPLETE schema={schema} '
                                                r'tests=7 checks=[1-9]\d*', line)) for line in lines) == 1,
                          f'receiver {schema} did not complete exactly once')
        check.require([line for line in lines if line.startswith('passed: ')] == ['passed: UCI 2.5', 'passed: UCI 2.6'],
                      'did not pass exactly UCI 2.5 and 2.6')
    else:
        passed = {}
        for line in lines:
            match = re.fullmatch(r'passed: UCI (2\.[56]) (\S+) \(checks=([1-9]\d*)\)', line)
            if match:
                passed[match[1], match[2]] = passed.get((match[1], match[2]), []) + [match[3]]
        expected = {(release, config) for release in ('2.5', '2.6') for config in CPP_CONFIGS[test]}
        check.require(set(passed) == expected and all(len(v) == 1 for v in passed.values()),
                      f'passed configurations {sorted(passed)} are not exactly {sorted(expected)}')
        for (release, config), (checks, *_) in sorted(passed.items()):
            uci = release.replace('.', '')
            check.count(lines, f'  [{config}] {CPP_COMPLETE[test]} uci={uci} tests=2 checks={checks}', 1)
            binaries = sorted(p for p in (scratch / f'build-{uci}-{config}').glob('real_*') if elf(p))
            if check.require(len(binaries) == 1, f'build-{uci}-{config} has {len(binaries)} test executables'):
                check.binary(binaries[0], 'clang++' if config.startswith('clang') else 'g++')
                check.fresh(entry, binaries[0])
    check.fresh(entry, log, status)


def verify_client(check, runs, compiler, which):
    name = f'cpp-client-{compiler}-{which}'
    run, entry = check.stage(runs, name)
    if run is None:
        return
    log, status, scratch = run.dir / f'{name}.log', run.dir / f'{name}.exit', run.dir / f'cpp-client-{compiler}'
    check.located.add(log.resolve())
    check.stage_exit(entry, status)
    revision = BROKERS[which][0]
    tag = '' if which == 'corrected' else '-baseline'
    labels = ['cpp-oms-009', 'cpp-oms-010', 'cpp-oms-012']
    if which == 'corrected':
        labels = ['build', *labels, 'cpp-oms-013-stage', 'cpp-oms-013']
    lines = check.text(log).splitlines()
    for label in labels:
        check.count(lines, f'CAMPAIGN {label}{tag} compiler={compiler} exit=0', 1)
        check.exit_zero(scratch / f'{label}{tag}.exit')
        check.fresh(entry, scratch / f'{label}{tag}.exit', scratch / f'{label}{tag}.log')
    check.exit_zero(scratch / 'build.exit')
    build = check.text(scratch / 'build.log').splitlines()
    check.require(build[:1] == [CXX[compiler][0]], f'client build did not use {CXX[compiler][0]}')
    check.binary(scratch / 'bin/cpp-uci-client-uci25', compiler)
    for release in ('2.5', '2.6'):
        markers = {'cpp-oms-009': [f'CPP_OMS_009 UCI {release}: real Sleet, receiver and setup cases PASS'],
                   'cpp-oms-010': [f'CPP_OMS_010 UCI {release}: pinned Sleet, receiver and setup cases PASS'],
                   'cpp-oms-012': [f'CPP_OMS_012 UCI {release}: verified peer, TLS negatives, rollback and shutdown PASS']}
        close = (f'CPP_OMS_014 UCI {release}: candidate Sleet {revision} WS exit 0; verified WSS A/B/C exit 0'
                 if which == 'corrected' else f'CPP_OMS_012 UCI {release}: pinned Sleet WS exit 0; verified WSS A/B/C exit 6')
        for label in labels:
            text = check.text(scratch / f'{label}{tag}.log').splitlines() if label.startswith('cpp-oms-01') or \
                label == 'cpp-oms-009' else []
            for marker in markers.get(label, []) + (markers['cpp-oms-012'] if label == 'cpp-oms-013' else []):
                check.require(marker in text, f'{label}{tag} lacks {marker!r}')
            if label in ('cpp-oms-012', 'cpp-oms-013'):
                check.require(any(line.startswith(close) for line in text), f'{label}{tag} lacks {close!r}')
        # Broker-observed behaviour, independent of the client: only the corrected
        # broker refuses the client's odd-length Log Data "000".
        broker_log = scratch / f'evidence-009{tag}/{release.replace(".", "")}/sleet.log'
        refused = "value '000' is not a valid xs:hexBinary" in check.text(broker_log)
        check.require(refused == (which == 'corrected'), f'{broker_log} was not produced by the {which} broker')
        check.fresh(entry, broker_log)
    if which == 'corrected':
        stage_log = check.text(scratch / 'cpp-oms-013-stage.log').splitlines()
        check.require('CPP_OMS_013_DEPLOYMENT_CONTROLS PASS' in stage_log
                      and not any(line.startswith(('NOT RUN', 'SKIPPED')) for line in stage_log),
                      'deployment controls incomplete')
    check.fresh(entry, log, status)


def verify_c011(check, runs, which):
    name = f'cpp-011-verified-wss-{which}'
    run, entry = check.stage(runs, name)
    if run is None:
        return
    log, status = run.dir / f'{name}.log', run.dir / f'{name}.exit'
    check.located.add(log.resolve())
    check.stage_exit(entry, status)
    scratches = sorted((run.dir / f'cpp-011-{which}').glob('cpp-oms-011.*'))
    if not check.require(len(scratches) == 1, f'{len(scratches)} CPP-OMS-011 scratch directories'):
        return
    scratch = scratches[0]
    revision, tree = BROKERS[which]
    lines = check.text(log).splitlines()
    check.require(f'CPP-OMS-011 evidence: {scratch}' in lines, 'scratch is not this stage\'s evidence')
    check.require([line for line in lines if line.startswith('Sleet ')] == [f'Sleet {revision} tree {tree}'],
                  f'did not build broker {revision}')
    built = scratch / 'sleet-target/release/sleet'
    shas = [line.split()[0] for line in lines if line.endswith(f'  {built}')]
    check.require(len(shas) == 1 and (not built.exists() or digest(built) == shas[0]), 'broker executable record')
    for marker in ('CPP_OMS_003_OWP_UNIT_COMPLETE tests=6 checks=101', 'CPP_OMS_003_MOCK_COMPLETE tests=30 checks=364',
                   'CPP_OMS_003_SHUTDOWN_COMPLETE tests=12 checks=217', 'CPP_OMS_003_OAM_COMPLETE tests=1 checks=13'):
        check.count(lines, marker, 2)
    check.count(lines, 'CPP_OMS_011_WSS_MATRIX_COMPLETE', 4, 'offline matrix (2 compilers + ASan/UBSan + TSan)')
    for uci, version in (('25', '002.5.0'), ('26', '002.6.0')):
        check.require(sum(bool(re.fullmatch(rf'CPP_OMS_003_REAL_LOG_COMPLETE uci={uci} tests=2 checks=[1-9]\d*', line))
                          for line in lines) == 2, f'plain UCI {uci} did not complete once per compiler')
        check.require(sum(line.startswith(f'CPP_OMS_011_SLEET_WSS_COMPLETE {version} ') for line in lines) == 2,
                      f'WSS {version} did not complete once per compiler')
    for forbidden in ('TSan unavailable (not qualified)', 'OFFLINE: pinned Sleet and real UCI were NOT run'):
        check.require(forbidden not in lines, forbidden)
    check.require('CPP-OMS-011 qualification complete for the configurations listed above' in lines, 'incomplete')
    # The script prints `command -v` and the first `--version` line of each compiler.
    check.require({'/usr/bin/g++-14', 'g++-14 (Debian 14.2.0-19) 14.2.0', '/usr/bin/clang++-19',
                   CXX['clang++'][0]} <= set(lines), 'compiler identities g++-14 14.2.0 / clang++-19 19.1.7 not recorded')
    for directory, compiler in (('g++-14', 'g++'), ('clang++-19', 'clang++')):
        check.binary(scratch / directory / 'log-25', compiler)
        check.fresh(entry, scratch / directory / 'log-25')
    for sanitizer in ('asan-ubsan', 'tsan'):
        check.require('CPP_OMS_011_WSS_MATRIX_COMPLETE' in check.text(scratch / sanitizer / 'matrix.jsonl').splitlines(),
                      f'{sanitizer} matrix incomplete')
    check.fresh(entry, log, status)


def verify_ada_campaign(check, runs, task, compiler, which, matrix):
    """Task100-106 original campaigns; Task100 also on the corrected broker."""
    name = f'ada-task{task}-{which}-{compiler}'
    run, entry = check.stage(runs, name)
    if run is None:
        return
    version = GNAT[compiler]
    log, status = run.dir / 'ada' / f'{name}.log', run.dir / 'ada' / f'{name}.exit'
    campaign = run.dir / 'ada' / f'task{task}-{which}-{compiler}'
    check.located.add(log.resolve())
    check.stage_exit(entry, status)
    result = check.json(campaign / 'result.json')
    if task == '100':
        recorded = [f"{c['namespace']}-{c['profile']}-{c['policy']}-O{c['optimization']}" for c in result.get('cells', [])]
    else:
        recorded = [f"uci{c['release']}-{c['policy']}-O{c['optimization']}" for c in result.get('cells', [])]
    check.require(result.get('completed') is True and result.get('compiler') == version
                  and (task != '100' or result.get('real_sleet') is True), f'{campaign} is not a completed GNAT {version} run')
    check.require(sorted(recorded) == sorted(matrix) and len(recorded) == len(set(recorded)),
                  f'recorded cells {sorted(recorded)} are not exactly the required matrix')
    check.same_source(check.text(campaign / 'source.stdout').split(), run, campaign / 'source.stdout')
    gnat = check.text(campaign / ('compiler.stdout' if task == '100' else 'gnat-version.stdout')).splitlines()
    check.require(gnat[:1] == [f'GNAT {version}'], f'{campaign} compiler is not GNAT {version}')
    if task != '100':
        check.require(check.text(campaign / 'generator.sha256').strip() == run.executables['generator']['sha256'],
                      'did not use the run manifest generator')
    lines = check.text(log).splitlines()
    check.count(lines, f'TASK{task}_QUALIFICATION_COMPLETE {version} {len(matrix)}', 1)
    check.require(sum(line.startswith(f'TASK{task}_CELL_COMPLETE ') for line in lines) == len(matrix),
                  'cell completion count differs from the matrix')
    directories, executables = set(), set()
    for cell in matrix:
        check.count(lines, f'TASK{task}_CELL_COMPLETE {version} {cell}', 1)
        build = campaign / cell
        check.exit_zero(campaign / f'{cell}-build.exit')
        if task == '100':
            check.exit_zero(campaign / f'{cell}-local.exit')
            check.require(f'TASK100_LOCAL_SUITE_COMPLETE {44 if "lossless" in cell else 43}'
                          in check.text(campaign / f'{cell}-local.stdout').splitlines(), f'{cell} local suite incomplete')
            if not cell.startswith('oam-portable-'):
                continue
        evidence = build / 'sleet'
        check.exit_zero(campaign / f'{cell}-sleet.exit')
        check.broker_cell(evidence, 'baseline' if which == 'default' else 'corrected', run)
        command = check.json(evidence / 'consumer.command.json')
        argv = command if isinstance(command, list) else []
        consumer = (build / 'bin' / CONSUMERS[task]).resolve()
        check.require(argv and Path(argv[0]).resolve() == consumer, f'{cell} did not execute its own consumer')
        for role in ('consumer', 'server'):
            check.exit_zero(evidence / f'{role}.exit')
        cell_result = check.json(evidence / 'result.json')
        check.require(cell_result.get('completed') is True and (
            cell_result.get('revision') == BROKERS['baseline' if which == 'default' else 'corrected'][0]
            if task == '100' else cell_result.get('cleanup') is True and cell_result.get('consumer_exit') == 0
            and cell_result.get('server_exit') == 0), f'{cell} real broker execution incomplete')
        if task == '100':
            check.require('TASK100_REAL_PINNED_SLEET_COMPLETE' in check.text(campaign / f'{cell}-sleet.stdout')
                          and 'TASK100_GENERATED_CONSUMER_COMPLETE typed_A=1 typed_B=1 rejected=1'
                          in check.text(evidence / 'consumer.stdout'), f'{cell} real broker markers missing')
        directories.add(evidence.resolve())
        executables.add(consumer)
        check.binary(consumer, compiler)
        check.fresh(entry, evidence / 'result.json', campaign / f'{cell}-sleet.exit')
    real = 6 if task == '100' else len(matrix)
    check.require(len(directories) == len(executables) == real, 'cell evidence or consumers are shared between cells')
    if task == '102':
        for release in ('25', '26'):
            check.exit_zero(campaign / f'{release}-constrained-ada.exit')
            check.require(check.json(campaign / f'{release}-constrained-broker/result.json').get('broker_accepts_octets')
                          == 16, f'constrained hexBinary control {release} absent')
    check.fresh(entry, log, status, campaign / 'result.json')


def verify_ada_replay(check, runs, task, matrix):
    name = f'ada-task{task}-corrected'
    run, entry = check.stage(runs, name)
    if run is None:
        return
    log, status = run.dir / 'ada' / f'{name}.log', run.dir / 'ada' / f'{name}.exit'
    replay = run.dir / 'ada' / f'task{task}-corrected'
    check.located.add(log.resolve())
    check.stage_exit(entry, status)
    summary = check.json(replay / 'summary.json')
    broker = summary.get('broker', {})
    check.require((broker.get('revision'), broker.get('tree')) == BROKERS['corrected']
                  and broker.get('executable_sha256') == run.executables['corrected']['sha256'],
                  'replay summary does not name the corrected manifest broker')
    check.require(check.json(replay / 'acceptance.json') == dict(passed=True, errors=[]), 'replay acceptance failed')
    by_version = {v: c for c, v in GNAT.items()}
    rows = summary.get('cells', [])
    keys = [f"{by_version.get(r.get('compiler'))}/{r.get('cell')}" for r in rows]
    check.require(sorted(keys) == sorted(matrix) and len(keys) == len(set(keys))
                  and all(r.get('exit') == 0 and r.get('verified_execution') is True for r in rows),
                  'replay summary is not exactly the verified matrix')
    lines = check.text(log).splitlines()
    check.count(lines, f'ADA_CELLS task{task} total={len(matrix)} errors=0', 1)
    originals = {}
    for compiler in GNAT:
        found = [r for r in runs for _ in r.stages.get(f'ada-task{task}-default-{compiler}', [])]
        if check.require(len(found) == 1, f'original GNAT {GNAT[compiler]} campaign is not uniquely recorded'):
            originals[compiler] = found[0].dir / 'ada' / f'task{task}-default-{compiler}'
    directories = set()
    for key in matrix:
        compiler, cell = key.split('/')
        version = GNAT[compiler]
        evidence = replay / version / cell
        check.count(lines, f'ADA_CELL task{task} {version} {cell} exit=0', 1)
        check.exit_zero(replay / version / f'{cell}.exit')
        check.broker_cell(evidence, 'corrected', run)
        command = check.json(evidence / 'consumer.command.json')
        argv = command if isinstance(command, list) else []
        consumer = (originals.get(compiler, Path('/nonexistent')) / cell / 'bin' / CONSUMERS[task]).resolve()
        check.require(argv and Path(argv[0]).resolve() == consumer,
                      f'{key} did not replay the verified GNAT {version} campaign\'s own consumer')
        for role in ('consumer', 'server'):
            check.exit_zero(evidence / f'{role}.exit')
        result = check.json(evidence / 'result.json')
        check.require(result.get('completed') is True and result.get('cleanup') is True, f'{key} incomplete')
        peer = check.json(evidence / 'decoder-peer.json')
        injected = peer.get('injected')
        check.require(peer.get('errors') == [] and (len(injected) if isinstance(injected, list) else injected or 0) >= 1,
                      f'{key} independent decoder peer did not inject or reported errors')
        check.binary(consumer, compiler)
        directories.add(evidence.resolve())
        check.fresh(entry, evidence / 'result.json', replay / version / f'{cell}.exit')
    check.require(len(directories) == len(matrix), 'replay cell evidence is shared between cells')
    check.fresh(entry, log, status, replay / 'summary.json')


def verify_wss(check, runs, task, which, matrix):
    revision, tree = BROKERS[which]
    for cell in matrix:
        compiler, backend = cell.split('-')
        version = GNAT[compiler]
        name = f'ada-task{task}-wss-{which}-{cell}'
        run, entry = check.stage(runs, name)
        if run is None:
            continue
        log, status = run.dir / 'ada' / f'{name}.log', run.dir / 'ada' / f'{name}.exit'
        evidence = run.dir / 'ada' / f'task{task}-wss-{which}-{cell}'
        base = Path(f'{evidence}-build') if task == '115' else evidence
        check.located.add(log.resolve())
        check.stage_exit(entry, status)
        check.require(check.text(base / 'compiler.stdout').splitlines()[:1] == [f'GNAT {version}'],
                      f'{cell} compiler is not GNAT {version}')
        check.same_source(check.text(base / 'source.stdout').split(), run, base / 'source.stdout')
        check.require(check.text(base / 'sleet-identity.stdout').split()[:2] == [revision, tree],
                      f'{cell} dependency set did not name broker {revision}')
        result = check.json(evidence / 'result.json')
        if task == '115':
            build = check.json(base / 'build.json')
            check.require(build.get('source') == list(run.source) and build.get('dirty') is False
                          and str(build.get('compiler', '')).startswith(f'GNAT {version}') and build.get('backend') == backend
                          and build.get('dependencies', {}).get('sleet', [])[:2] == [revision, tree],
                          f'{cell} build record identity mismatch')
            check.require(result.get('completed') is True
                          and result.get('sleet_binary_sha256') == run.executables[which]['sha256'],
                          f'{cell} did not complete against the {which} manifest broker')
        else:
            check.require(result.get('completed') is True and result.get('development') is False
                          and result.get('compiler') == version and result.get('backend') == backend,
                          f'{cell} result is not a completed GNAT {version}/{backend} acceptance run')
        markers = {'109': [f'TASK109_QUALIFICATION_COMPLETE {version} {backend}'],
                   '110': [f'TASK110_QUALIFICATION_COMPLETE {version} {backend}'],
                   '111': [f'TASK111_COMPLETE {version} {backend}'], '115': ['TASK115_CASES_PASS']}.get(
            task, [f'TASK{task}_QUALIFICATION_COMPLETE {version} {backend}', f'TASK{task}_VERIFIED {version} {backend}'])
        lines = check.text(log).splitlines()
        for marker in markers:
            check.count(lines, marker, 1)
        for path in evidence.rglob('sleet-source.txt'):
            check.require(check.text(path).split() == [revision, tree], f'{path} names another broker')
        for path in evidence.rglob('sleet-binary.sha256'):
            check.require(check.text(path).strip() == run.executables[which]['sha256'], f'{path} names another executable')
        built = [p for p in base.glob('**/bin/*') if len(p.relative_to(base).parts) <= 5 and elf(p)]
        if check.require(built, f'{cell} has no built Ada executable'):
            for path in built:
                check.binary(path, compiler)
        check.fresh(entry, log, status, evidence / 'result.json', base / 'compiler.stdout')


def verify_gate(check, runs, which, acceptance=None):
    selection = SELECTIONS[which]
    name = f'gate-{which}'
    run, entry = check.stage(runs, name)
    if run is None:
        return
    log, status, evidence = run.dir / f'{name}.log', run.dir / f'{name}.exit', run.dir / name
    check.located.add(log.resolve())
    check.stage_exit(entry, status)
    report = check.json(evidence / 'admission.json')
    broker = report.get('broker', {})
    check.require(broker.get('selection') == selection and tuple(
        broker.get(k) for k in ('repository', 'revision', 'tree', 'lock_sha256')) == tuple(qb.PINS[selection]),
        f'gate probed {broker.get("revision")}, not {selection}')
    check.require(f'release: {qb.RUST}' in str(broker.get('compiler', '')).splitlines(), 'broker not built by Rust 1.95.0')
    executable = Path(broker.get('executable', '/nonexistent'))
    check.require(executable.is_file() and digest(executable) == broker.get('executable_sha256'),
                  'probed executable missing or substituted')
    check.same_source((report.get('oms_commit'), report.get('oms_tree')), run, evidence / 'admission.json')
    check.require(check.json(evidence / 'acceptance.json') == dict(passed=True, errors=[]), 'gate acceptance failed')
    if acceptance is None:
        from admission_acceptance import verify as acceptance
    errors = acceptance(report, selection) if report else ['no report']
    check.require(not errors, f'independent 400+8 recomputation: {errors[:3]}')
    check.require(f'CPP-OMS-014R2 {selection}: 400 admission and 8 Close expectations verified'
                  in check.text(log).splitlines(), 'gate completion marker missing')
    check.fresh(entry, log, status, evidence / 'admission.json', evidence / 'acceptance.json', executable)


def verify(campaign, matrix, runs, head='HEAD', acceptance=None):
    """(errors, located evidence paths) for one required inventory campaign."""
    check = Check(campaign, head)
    try:
        if campaign.startswith('admission-400+8 '):
            verify_gate(check, runs, 'corrected' if campaign.endswith(qb.CORRECTED) else 'baseline', acceptance)
        elif match := re.fullmatch(r'rust-ordinary-(corrected|baseline)', campaign):
            verify_rust(check, runs, match[1])
        elif match := re.fullmatch(r'cpp-((?:003|004|005|008)-[a-z0-9-]+)-(corrected|baseline)', campaign):
            verify_cpp_script(check, runs, match[1], match[2])
        elif match := re.fullmatch(r'cpp-client-(g\+\+|clang\+\+)-(corrected|baseline)', campaign):
            verify_client(check, runs, match[1], match[2])
        elif match := re.fullmatch(r'cpp-011-verified-wss-(corrected|baseline)', campaign):
            verify_c011(check, runs, match[1])
        elif match := re.fullmatch(r'ada-task(10[0-6])-(default|corrected)-(14|16)', campaign):
            verify_ada_campaign(check, runs, match[1], match[3], match[2], matrix)
        elif match := re.fullmatch(r'ada-task(10[1-6])-corrected', campaign):
            verify_ada_replay(check, runs, match[1], matrix)
        elif match := re.fullmatch(r'ada-task(109|11[0-5])-wss-(default|corrected)', campaign):
            verify_wss(check, runs, match[1], 'baseline' if match[2] == 'default' else 'corrected', matrix)
        else:
            check.fail('no reviewed provenance rule for this campaign')
    except Exception as error:  # noqa: BLE001 - any unverifiable evidence is a failure, never a pass
        check.fail(f'unverifiable evidence: {type(error).__name__}: {error}')
    return check.errors, check.located