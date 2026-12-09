#!/usr/bin/env python3
"""Shared test-only Sleet broker descriptor (CPP-OMS-014 and CPP-OMS-014R2).

The production pin is unchanged: every existing selector keeps its own default
and uses this file only when AMS_GRA_QUALIFICATION_BROKER is set. A candidate is
accepted only when the caller also states its exact repository, revision and
tree (AMS_GRA_QUALIFICATION_BROKER_{REPOSITORY,REVISION,TREE}) and they equal
the reviewed identity below. The selecting harness then applies its existing
revision, tree and clean-source checks to that identity; nothing is bypassed.

This selects the Sleet SERVER only. The Rust sleet-client crate, the OMS
runtimes and the generated APIs/codecs are not selected or changed here.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys


# selection: (repository, revision, tree, Cargo.lock SHA-256)
PINS = {
    'baseline': (
        'https://github.com/open-arsenal/ams-gra-hello-world-sk-infra-sleet',
        'e38f61d8ce0d75c8508434a52f2ed77c69cf6a3b',
        '7e705f4eb5f658957bd414b4abc8207311f3c1e4',
        '744f8610779d47502092d08e2cfe3e59b72deeb36199042b990db36195f090ac',
    ),
    'candidate': (
        'https://gitlab.com/zackboll/sleet.git',
        '8c2dd454d4d560959f2a707a2e0a28f95212bc75',
        '4bdd8f050e027d9028bcdab08d10f46d6b0582cf',
        '11dd83f9d0ad37e8fe49da360051ec9a61e5387806043fe346c609599368a0a8',
    ),
    'corrected-53393423': (
        'https://gitlab.com/zackboll/sleet.git',
        '53393423af7078000b07176a24bf4b838fbe8e48',
        '20fc993bd5860c53c5cc1edd2063c6a3ac2bdd60',
        'be57e8d7934fced9cc04ebc9c34c0bdd525e18b597d44d9b012ce8d789e08437',
    ),
}
CORRECTED = 'corrected-53393423'
RUST = '1.95.0'
# Wire behaviour MEASURED for each exact broker by scripts/cpp_oms_014/admission_probe.py
# (docs/task-cpp-oms-014-sleet-bugfixes.md); a harness may depend only on these.
#   reciprocal_close: a client WebSocket Close is answered with one Close before TCP EOF.
#   rejects_client_plan_negatives: the three decoder-negative documents of the C++ client
#     plan (odd-length xs:hexBinary "000"; xs:dateTime "not-a-dateZ") are refused by the
#     broker (BROKER_REJECTED) instead of being routed to the client decoder
#     (CLIENT_DECODER_REJECTED). The raw peer re-verifies this per document on every run.
#     This is NOT a claim that the broker rejects all lexically invalid text: the probe
#     shows the candidate still admits e.g. "2023-02-29T00:00:00Z" and "+14:01" offsets.
BEHAVIOUR = {
    'baseline': dict(reciprocal_close=False, rejects_client_plan_negatives=False),
    'candidate': dict(reciprocal_close=True, rejects_client_plan_negatives=True),
    CORRECTED: dict(reciprocal_close=True, rejects_client_plan_negatives=True),
}
ENVIRONMENT = 'AMS_GRA_QUALIFICATION_BROKER'


def selected(environ=os.environ):
    """(selection, repository, revision, tree) for an explicit, exact request."""
    selection = environ.get(ENVIRONMENT, '')
    if selection not in PINS:
        raise ValueError(f'{ENVIRONMENT} must be one of {sorted(PINS)}, not {selection!r}')
    identity = PINS[selection][:3]
    for name, expected in zip(('REPOSITORY', 'REVISION', 'TREE'), identity, strict=True):
        actual = environ.get(f'{ENVIRONMENT}_{name}', '')
        if actual != expected:
            raise ValueError(f'{ENVIRONMENT}_{name}={actual!r} is not the reviewed {selection} identity')
    lock_key = f'{ENVIRONMENT}_LOCK_SHA256'
    if (selection == CORRECTED or lock_key in environ) and environ.get(lock_key) != PINS[selection][3]:
        raise ValueError(f'{lock_key} is not the reviewed {selection} fingerprint')
    return (selection, *identity)


def requested(environ=os.environ):
    """Return an exact explicit selection, or None only for an absent request."""
    if any(key == ENVIRONMENT or key.startswith(ENVIRONMENT + '_') for key in environ):
        return selected(environ)
    return None


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def verify(selection, checkout):
    def git(*args):
        return subprocess.check_output(['git', '-C', checkout, *args], text=True).strip()

    repo, revision, tree, lock = PINS[selection]
    if git('config', '--get', 'remote.origin.url') != repo:
        raise ValueError('unexpected broker origin URL')
    if git('rev-parse', 'HEAD', 'HEAD^{tree}').splitlines() != [revision, tree]:
        raise ValueError('unexpected broker revision/tree')
    if git('rev-parse', '--symbolic-full-name', 'HEAD') != 'HEAD':
        raise ValueError('broker checkout must have detached HEAD')
    if git('status', '--porcelain=v1', '--untracked-files=all'):
        raise ValueError('broker checkout is not clean')
    if digest(checkout / 'Cargo.lock') != lock:
        raise ValueError('unexpected broker lockfile fingerprint')
    return dict(selection=selection, repository=repo, revision=revision, tree=tree, lock_sha256=lock)


def build(selection, checkout, target, *, installed=False):
    checkout, target = checkout.resolve(), target.resolve()
    oms = Path(__file__).resolve().parents[1]
    if (target == oms or oms in target.parents or
            ((target == checkout or checkout in target.parents) and
             not (installed and target == checkout / 'target'))):
        raise ValueError('broker build target must be outside both source trees')
    identity = verify(selection, checkout)
    env = dict(os.environ, CARGO_TARGET_DIR=str(target))
    compiler = subprocess.check_output(['rustc', '+' + RUST, '-Vv'], cwd=checkout, env=env, text=True)
    if f'release: {RUST}' not in compiler.splitlines():
        raise ValueError('unexpected broker compiler release')
    binary = target / 'release/sleet'
    # Do not bless a previously installed executable. Cargo must materialize
    # the release binary again (it may reuse its verified dependency cache).
    binary.unlink(missing_ok=True)
    subprocess.run(['cargo', '+' + RUST, 'build', '--release', '--locked', '-p', 'sleet'],
                   cwd=checkout, env=env, stdout=sys.stderr, check=True)
    verify(selection, checkout)
    if binary.is_symlink() or not binary.is_file() or not os.access(binary, os.X_OK):
        raise ValueError('missing broker executable after Cargo build')
    return dict(identity, compiler=compiler.strip(), executable=str(binary), executable_sha256=digest(binary))


def verify_executable(identity, binary):
    """Bind a supplied binary to a build receipt, not merely a source path."""
    if (binary.is_symlink() or not binary.is_file() or not os.access(binary, os.X_OK)
            or str(binary.resolve()) != identity['executable']
            or digest(binary) != identity['executable_sha256']):
        raise ValueError('missing or substituted broker executable')


def verify_installed(selection, binary):
    """Check the checkout and the exact executable emitted by the qualification build."""
    checkout = binary.absolute().parents[2]
    if binary.absolute() != checkout / 'target/release/sleet':
        raise ValueError('unexpected installed broker path')
    source = verify(selection, checkout)
    receipt = json.loads((checkout / 'target/oms-qualification-build.json').read_text())
    if any(receipt.get(key) != value for key, value in source.items()):
        raise ValueError('broker build receipt does not match selected source')
    if f'release: {RUST}' not in receipt.get('compiler', '').splitlines():
        raise ValueError('broker build receipt does not identify Rust ' + RUST)
    verify_executable(receipt, binary)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    if sys.argv[1:] in (['shell'], ['shell-if-requested']):
        # For the existing Bash selectors: fail (and print nothing) unless the
        # request is explicit and exact, so a typo can never fall back silently.
        try:
            request = selected() if sys.argv[1] == 'shell' else requested()
            if request is None:
                return
            selection, repository, revision, tree = request
        except ValueError as error:
            raise SystemExit(f'qualification broker rejected: {error}') from None
        print(f'SLEET_REPO={shlex.quote(repository)}; SLEET_REV={revision}; SLEET_TREE={tree}; '
              'SLEET_PIN_SOURCE=scripts/qualification_broker.py')
        return
    parser.add_argument('selection', choices=PINS)
    parser.add_argument('checkout', type=Path)
    parser.add_argument('target', type=Path)
    parser.add_argument('--path-only', action='store_true', help='print provenance to stderr and executable to stdout')
    parser.add_argument('--installed', action='store_true', help='use the existing harness layout checkout/target')
    args = parser.parse_args()
    explicit = requested()
    if explicit is not None and explicit[0] != args.selection:
        parser.error('command-line selection conflicts with environment identity')
    try:
        if args.installed:
            target = args.checkout.resolve() / 'target'
            if args.target.resolve() != target:
                parser.error('--installed requires the exact checkout/target directory')
            receipt = target / 'oms-qualification-build.json'
            receipt.unlink(missing_ok=True)
        identity = build(args.selection, args.checkout, args.target, installed=args.installed)
        if args.installed:
            receipt.write_text(json.dumps(identity, indent=2) + '\n')
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode) from None
    if args.path_only:
        print(json.dumps(identity), file=sys.stderr)
        print(identity['executable'])
    else:
        print(json.dumps(identity, indent=2))


if __name__ == '__main__':
    main()