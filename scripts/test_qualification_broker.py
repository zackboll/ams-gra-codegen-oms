"""CPP-OMS-014: the candidate broker selector is explicit, exact and never the default."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import qualification_broker as broker  # noqa: E402

BASELINE = broker.PINS['baseline']
CANDIDATE = broker.PINS['candidate']
SELECTORS = ['scripts/run-real-sleet-test.sh', 'scripts/check-cpp-oms-003-real-log-sleet.sh',
             'scripts/check-cpp-oms-004-position-report.sh', 'scripts/check-cpp-oms-005-amti-settings.sh',
             'scripts/check-cpp-oms-008-log-client.sh', 'scripts/check-cpp-oms-011-verified-wss.sh',
             'examples/cpp-uci-client/tests/check_log_rdma.py', 'examples/python-uci-client/tests/support.py']


def request(selection='candidate', **changes):
    values = dict(zip(('REPOSITORY', 'REVISION', 'TREE'), broker.PINS.get(selection, CANDIDATE)[:3]))
    values.update(changes)
    return {broker.ENVIRONMENT: selection, **{f'{broker.ENVIRONMENT}_{k}': v for k, v in values.items()}}


class QualificationBroker(unittest.TestCase):
    def test_reviewed_identities(self):
        self.assertEqual(BASELINE[:3], ('https://github.com/open-arsenal/ams-gra-hello-world-sk-infra-sleet',
                                        'e38f61d8ce0d75c8508434a52f2ed77c69cf6a3b',
                                        '7e705f4eb5f658957bd414b4abc8207311f3c1e4'))
        self.assertEqual(CANDIDATE[:3], ('https://gitlab.com/zackboll/sleet.git',
                                         '8c2dd454d4d560959f2a707a2e0a28f95212bc75',
                                         '4bdd8f050e027d9028bcdab08d10f46d6b0582cf'))
        self.assertEqual(set(broker.BEHAVIOUR), set(broker.PINS))
        self.assertEqual(broker.BEHAVIOUR['baseline'], dict(reciprocal_close=False, rejects_client_plan_negatives=False))

    def test_exact_request_is_accepted(self):
        self.assertEqual(broker.selected(request()), ('candidate', *CANDIDATE[:3]))
        self.assertEqual(broker.selected(request('baseline')), ('baseline', *BASELINE[:3]))

    def test_corrected_profile_and_partial_environment(self):
        corrected = broker.PINS[broker.CORRECTED]
        good = request(broker.CORRECTED, LOCK_SHA256=corrected[3])
        self.assertEqual(broker.requested(good), (broker.CORRECTED, *corrected[:3]))
        self.assertIsNone(broker.requested({}))
        for key in good:
            for values in ({k: v for k, v in good.items() if k != key}, dict(good, **{key: ''})):
                with self.subTest(key=key, values=values), self.assertRaises(ValueError):
                    broker.requested(values)
        for key, value in zip(('REPOSITORY', 'REVISION', 'TREE', 'LOCK_SHA256'), BASELINE, strict=True):
            with self.subTest(mixed=key), self.assertRaises(ValueError):
                broker.requested(dict(good, **{f'{broker.ENVIRONMENT}_{key}': value}))

    def test_incorrect_or_incomplete_identities_are_rejected(self):
        rejected = [
            {}, {broker.ENVIRONMENT: 'candidate'}, request('bugfixes'), request(''), request('Candidate'),
            request(REPOSITORY=BASELINE[0]), request(REVISION=BASELINE[1]), request(TREE=BASELINE[2]),
            request(REVISION='bugfixes'), request(REVISION=CANDIDATE[1][:12]), request(REVISION=CANDIDATE[1] + ' '),
            request(REPOSITORY='https://gitlab.com/zackboll/sleet'), request(TREE=''),
            request('baseline', REVISION=CANDIDATE[1]), request('baseline', TREE=CANDIDATE[2]),
        ]
        for environ in rejected:
            with self.subTest(environ=environ), self.assertRaises(ValueError):
                broker.selected(environ)

    def test_shell_selector_fails_closed_and_prints_nothing(self):
        clean = {k: v for k, v in os.environ.items() if not k.startswith(broker.ENVIRONMENT)}
        command = [sys.executable, str(ROOT / 'scripts/qualification_broker.py'), 'shell']
        accepted = subprocess.run(command, env=dict(clean, **request()), capture_output=True, text=True)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertEqual(accepted.stdout, f"SLEET_REPO={CANDIDATE[0]}; SLEET_REV={CANDIDATE[1]}; "
                         f"SLEET_TREE={CANDIDATE[2]}; SLEET_PIN_SOURCE=scripts/qualification_broker.py\n")
        for environ in (request(TREE=BASELINE[2]), request(REVISION='bugfixes'), request('other'), {}):
            with self.subTest(environ=environ):
                result = subprocess.run(command, env=dict(clean, **environ), capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, '')
                self.assertIn('qualification broker rejected', result.stderr)

    def test_existing_selectors_keep_the_original_pin_as_their_default(self):
        for name in SELECTORS:
            with self.subTest(selector=name):
                text = (ROOT / name).read_text()
                self.assertIn(BASELINE[1], text)
                self.assertIn(BASELINE[2], text)
                # The candidate identity lives only in the shared descriptor.
                self.assertNotIn(CANDIDATE[1], text)
                self.assertNotIn(CANDIDATE[2], text)
                self.assertIn(broker.ENVIRONMENT, text)
        for path in sorted((ROOT / 'python/oms-lacal-runtime/tests').glob('test_*_sleet.py')):
            text = path.read_text()
            self.assertNotIn(CANDIDATE[1], text, path.name)
            self.assertEqual(text.count('sleet_identity(['), text.count(BASELINE[1]), path.name)
        lock = (ROOT / 'Cargo.lock').read_text()
        self.assertIn(f'git+{BASELINE[0]}?rev={BASELINE[1]}#{BASELINE[1]}', lock)
        self.assertNotIn(CANDIDATE[1], lock)
        self.assertNotIn('gitlab.com/zackboll/sleet', lock)

    def test_bash_selector_default_and_rejection(self):
        clean = {k: v for k, v in os.environ.items() if not k.startswith(broker.ENVIRONMENT)}
        head = (ROOT / 'scripts/run-real-sleet-test.sh').read_text().split('ROOT="$(cd', 1)[0]
        probe = head.replace('${BASH_SOURCE[0]}', str(ROOT / 'scripts/run-real-sleet-test.sh')) + \
            '\nprintf "%s %s %s\\n" "$SLEET_REPO" "$SLEET_REV" "$SLEET_TREE"\n'
        default = subprocess.run(['bash', '-c', probe], env=clean, capture_output=True, text=True)
        self.assertEqual(default.stdout.split(), list(BASELINE[:3]), default.stderr)
        chosen = subprocess.run(['bash', '-c', probe], env=dict(clean, **request()), capture_output=True, text=True)
        self.assertEqual(chosen.stdout.split(), list(CANDIDATE[:3]), chosen.stderr)
        wrong = subprocess.run(['bash', '-c', probe], env=dict(clean, **request(TREE=BASELINE[2])),
                               capture_output=True, text=True)
        self.assertNotEqual(wrong.returncode, 0)
        self.assertEqual(wrong.stdout, '')

    def test_source_verification_rejects_wrong_dirty_and_moving_checkouts(self):
        def git(directory, *args):
            subprocess.run(['git', '-C', str(directory), *args], check=True, capture_output=True,
                           env=dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.invalid',
                                    GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@example.invalid'))
        with tempfile.TemporaryDirectory() as temporary:
            checkout = Path(temporary) / 'sleet'
            checkout.mkdir()
            git(checkout, 'init', '--quiet')
            (checkout / 'Cargo.lock').write_text('# not the reviewed lockfile\n')
            git(checkout, 'add', 'Cargo.lock')
            git(checkout, 'commit', '--quiet', '-m', 'unreviewed')
            git(checkout, 'remote', 'add', 'origin', 'https://example.invalid/sleet.git')
            with self.assertRaisesRegex(ValueError, 'origin URL'):
                broker.verify('candidate', checkout)
            git(checkout, 'remote', 'set-url', 'origin', CANDIDATE[0])
            with self.assertRaisesRegex(ValueError, 'revision/tree'):
                broker.verify('candidate', checkout)
            with self.assertRaisesRegex(ValueError, 'outside both source trees'):
                broker.build('candidate', checkout, checkout / 'target')
            with self.assertRaisesRegex(ValueError, 'outside both source trees'):
                broker.build('candidate', checkout, ROOT / 'target/cpp-oms-014')

            actual = subprocess.check_output(['git', '-C', checkout, 'rev-parse', 'HEAD', 'HEAD^{tree}'], text=True).splitlines()
            pin = (CANDIDATE[0], *actual, broker.digest(checkout / 'Cargo.lock'))
            with patch.dict(broker.PINS, {broker.CORRECTED: pin}):
                with self.assertRaisesRegex(ValueError, 'detached'):
                    broker.verify(broker.CORRECTED, checkout)
                git(checkout, 'checkout', '--quiet', '--detach', 'HEAD')
                self.assertEqual(broker.verify(broker.CORRECTED, checkout)['revision'], actual[0])
                (checkout / 'untracked').touch()
                with self.assertRaisesRegex(ValueError, 'not clean'):
                    broker.verify(broker.CORRECTED, checkout)
                (checkout / 'untracked').unlink()
                for index, pattern in ((2, 'revision/tree'), (3, 'lockfile fingerprint')):
                    wrong = tuple('wrong' if i == index else value for i, value in enumerate(pin))
                    with patch.dict(broker.PINS, {broker.CORRECTED: wrong}), self.assertRaisesRegex(ValueError, pattern):
                        broker.verify(broker.CORRECTED, checkout)

    def test_missing_and_substituted_binary(self):
        with tempfile.TemporaryDirectory() as temporary:
            binary = Path(temporary) / 'sleet'
            binary.write_bytes(b'build output')
            binary.chmod(0o755)
            receipt = dict(executable=str(binary), executable_sha256=broker.digest(binary))
            broker.verify_executable(receipt, binary)
            binary.write_bytes(b'substitute')
            with self.assertRaisesRegex(ValueError, 'substituted'):
                broker.verify_executable(receipt, binary)
            binary.unlink()
            with self.assertRaisesRegex(ValueError, 'missing'):
                broker.verify_executable(receipt, binary)


if __name__ == '__main__':
    unittest.main()