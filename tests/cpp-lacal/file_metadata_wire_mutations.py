#!/usr/bin/env python3
"""CPP-OMS-007R2 negative controls for the independent FileMetadata wire witness.

Each control weakens ONE thing (generated codec output, observer subscription,
raw negative publication, or recovery publication), must COMPILE, and must
then fail against the real broker with at least one failed assertion inside
file_metadata_wire.hpp -- i.e. detected by the independent observer itself,
not only by the typed subscriber. The unmodified test must pass first.

Usage: file_metadata_wire_mutations.py GENERATED REPO SCRATCH OWP_O RUNTIME_O VERSION COMPILER
(CPP_OMS_007_SLEET_URL must name a running corrected broker.)
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys

generated, repo, scratch, owp, runtime = map(Path, sys.argv[1:6])
version, compiler = sys.argv[6], sys.argv[7]
test = repo / "tests/cpp-lacal/real_file_metadata_sleet.cpp"
SUB = '"SUB " + wire::sid + " FileMetadata file.metadata"'
ADDED = 'CHECK_EQ(sockets(), initial_sockets + 3);'
mutations = [
    # Generated publisher emits lowercase hexadecimal (valid hexBinary; Sleet routes it).
    ("hash-encoding", "service_codec.hpp", 'static const char digits[] = "0123456789ABCDEF";',
     'static const char digits[] = "0123456789abcdef";'),
    # Generated publisher drops the present optional hash (still schema-valid).
    ("optional-field", "service_codec.hpp", "if (value.sha_2_hash) {", "if (false && value.sha_2_hash) {"),
    # Observer registers under a different SID than the one it asserts.
    ("wrong-sid", "test", SUB, SUB.replace("wire::sid", "wire::sentinel_sid")),
    # Observer subscription withdrawn: no observer delivery at all.
    ("missing-delivery", "test", ADDED, ADDED + ' observer.command("UNSUB " + wire::sid);'),
    # A second observer SID: every publication is delivered twice to the witness.
    ("duplicate-delivery", "test", ADDED,
     ADDED + ' observer.command("SUB " + wire::sentinel_sid + " FileMetadata file.metadata");'),
    # The "rejected" raw publication carries a VALID hash, so Sleet routes it.
    ("rejected-delivered", "test", "body.replace(body.find(zero), zero.size(), test.token);", ""),
    # The recovery publication is never sent, yet the witness expects it.
    ("missing-recovery", "test", 'valid(1, include_hash, "-recovery-" + test.name);',
     'observe(1, include_hash, "-recovery-" + test.name);'),
]
FAST = ("constexpr milliseconds kWait{10000};", "constexpr milliseconds kWait{2000};")
flags = ["-std=c++17", "-Wall", "-Wextra", "-Werror", "-O1", "-g", "-pthread", f"-DUCI_FILE_METADATA_VERSION={version}"]
source = test.read_text()
codec = (generated / "service_codec.hpp").read_text()


def run(name, test_text, codec_text):
    out = scratch / name
    gen = out / "gen"
    gen.mkdir(parents=True, exist_ok=True)
    for header in generated.glob("*.hpp"):
        shutil.copyfile(header, gen / header.name)
    (gen / "service_codec.hpp").write_text(codec_text)
    cpp = out / "real_file_metadata_sleet.cpp"
    cpp.write_text(test_text)
    binary = out / "sleet"
    subprocess.run([compiler, *flags, "-I", str(gen), "-I", str(repo / "tests/cpp-codec"),
                    "-I", str(repo / "tests/cpp-lacal"), "-I", str(repo / "cpp/oms-lacal-runtime/include"),
                    str(cpp), str(owp), str(runtime), "-o", str(binary)], check=True)
    result = subprocess.run(["timeout", "600", str(binary), "real_file_metadata_with_hash"],
                            capture_output=True, text=True, env=os.environ)
    (out / "stdout").write_text(result.stdout)
    (out / "stderr").write_text(result.stderr)
    witness = [line for line in result.stderr.splitlines() if "file_metadata_wire.hpp:" in line and "failed" in line]
    return result.returncode, witness


status, witness = run("unmodified", source, codec)
assert status == 0 and not witness, f"unmodified witness test failed (exit {status})"
print("control: unmodified test passes")
for name, target, before, after in mutations:
    text = codec if target == "service_codec.hpp" else source
    assert text.count(before) == 1, (name, text.count(before))
    mutated = text.replace(before, after)
    test_text = mutated if target == "test" else source
    status, witness = run(name, test_text.replace(*FAST), mutated if target != "test" else codec)
    assert status not in (0, 124), f"undetected or hung mutation: {name} (exit {status})"
    assert witness, f"mutation {name} failed, but not in the independent observer's assertions"
    print(f"detected: {name} ({len(witness)} observer assertion failures; first: {witness[0]})")
print(f"CPP_OMS_007_WIRE_MUTATIONS uci={version} detected={len(mutations)}/{len(mutations)}")