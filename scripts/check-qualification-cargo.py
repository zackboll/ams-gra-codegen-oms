#!/usr/bin/env python3
"""Exercise the actual qualification preparation contract in an empty Cargo home."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

from qualification_cargo import LOCK, ROOT, initialize


MARKER = "STANDALONE OFFLINE CONSUMER: PASSED"
FETCHED = "STANDALONE QUALIFICATION DEPENDENCIES: FETCHED"


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def smoke(scratch):
    env = dict(os.environ, CARGO_HOME=str(scratch / "cargo-home"),
               CARGO_TARGET_DIR=str(scratch / "target"), CARGO_NET_OFFLINE="false")
    project = scratch / "standalone"
    initialize(project)
    source = project / "src/main.rs"
    source.write_text('''use ams_gra_oms_runtime_rust::SleetRuntime;
fn main() {
    // Called via a locked, offline Cargo run; linking and executing are required.
    assert!(std::mem::size_of::<SleetRuntime<()>>() > 0);
    assert_eq!(serde_json::json!({"ready": true})["ready"], true);
    println!("STANDALONE OFFLINE CONSUMER: PASSED");
}
''', encoding="utf-8")
    argv = ["cargo", "+1.95.0", "run", "--locked", "--offline", "--manifest-path", project / "Cargo.toml"]
    fetch = [sys.executable, ROOT / "scripts/qualification_cargo.py", "fetch", "--toolchain", "1.95.0"]

    def run(command, environment=env):
        result = subprocess.run(command, cwd=ROOT, env=environment, text=True, capture_output=True)
        print(result.stderr, file=sys.stderr, end="", flush=True)
        print(result.stdout, end="", flush=True)
        return result

    # Deterministic control: Cargo cannot prepare the package offline in an
    # empty home, even when supplied with the right manifest and lockfile.
    missing = run(fetch, dict(env, CARGO_NET_OFFLINE="true"))
    require(missing.returncode != 0 and "offline" in missing.stderr
            and "Standalone qualification dependency preparation failed." in missing.stderr
            and FETCHED not in missing.stdout, "missing dependencies were not reported as a failure")
    before = run(argv)
    require(before.returncode != 0 and "offline" in before.stderr
            and MARKER not in before.stdout, "unprepared consumer did not fail offline")

    prepared = run(fetch)
    require(prepared.returncode == 0 and FETCHED in prepared.stdout.splitlines(), "preparation failed")
    after = run(argv)
    require(after.returncode == 0 and MARKER in after.stdout.splitlines(), "offline consumer did not execute")
    require((project / "Cargo.lock").read_bytes() == LOCK.read_bytes(), "standalone lock changed")

    source.write_text('fn main() { panic!("planted consumer failure"); }\n', encoding="utf-8")
    failed = run(argv)
    require(failed.returncode != 0 and "planted consumer failure" in failed.stderr
            and MARKER not in failed.stdout, "consumer failure did not propagate")
    print("QUALIFICATION CARGO PREPARATION SMOKE: PASSED", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="oms-qualification-cargo-smoke-") as directory:
        smoke(Path(directory))