#!/usr/bin/env python3
"""Prepare the standalone runtime/codec qualification package (not generator output)."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "tests/fixtures/qualification-cargo/Cargo.lock"


def initialize(directory):
    """Install the matching manifest and lock; the caller supplies the Rust targets."""
    (directory / "src").mkdir(parents=True, exist_ok=True)
    dependencies = "".join(
        f"{name} = {{ path = {json.dumps(str(ROOT / 'crates' / crate), ensure_ascii=False)} }}\n"
        for name, crate in (
            ("ams-gra-oms-runtime-api", "runtime-api-rust"),
            ("ams-gra-oms-runtime-rust", "runtime-rust"),
        )
    )
    (directory / "Cargo.toml").write_text(
        '[package]\nname = "oms-qualification-consumer"\nversion = "0.1.0"\n'
        'edition = "2024"\nrust-version = "1.95"\npublish = false\n'
        '[workspace]\n[dependencies]\nserde_json = "1"\n' + dependencies,
        encoding="utf-8",
    )
    shutil.copyfile(LOCK, directory / "Cargo.lock")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("init").add_argument("directory", type=Path)
    commands.add_parser("fetch").add_argument("--toolchain", help="Rustup toolchain override")
    args = parser.parse_args()
    if args.action == "init":
        initialize(args.directory)
        return 0

    # Fetch the real consumer graph before source generation, independent of the
    # workspace lock and without compiling anything or relying on a prior cache.
    with tempfile.TemporaryDirectory(prefix="oms-qualification-cargo-") as scratch:
        directory = Path(scratch)
        initialize(directory)
        (directory / "src/main.rs").write_text("fn main() {}\n", encoding="utf-8")
        cargo = ["cargo"] + ([f"+{args.toolchain}"] if args.toolchain else [])
        result = subprocess.run([*cargo, "fetch", "--locked", "--manifest-path", directory / "Cargo.toml"])
        if result.returncode:
            parser.exit(result.returncode, "Standalone qualification dependency preparation failed.\n")
    print("STANDALONE QUALIFICATION DEPENDENCIES: FETCHED", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())