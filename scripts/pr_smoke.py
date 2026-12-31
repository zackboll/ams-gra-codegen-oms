#!/usr/bin/env python3
"""Small, conservative PR diff router and backend smoke executor (stdlib only)."""
import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
BACKENDS = ("python", "rust", "ada", "cpp")
# ADA-OMS-CODEC-001: embedded in generated C++ codecs and compiled by the Ada
# cpp17-charconv-v1 runtime, so a change needs both smoke suites.
SHARED_FLOAT_CORE = "ada/oms-json-support/cpp17/ams_gra_oms_charconv.hpp"

# CPP-OMS-001R1: strict C++17 flags for the generated-consumer smoke. Sanitizers
# and clang++ stay in the full cpp_codec suite, not in PR smoke.
CPP_STRICT = ("-std=c++17", "-Wall", "-Wextra", "-Wpedantic", "-Werror", "-Wconversion",
              "-Wsign-conversion", "-Wshadow", "-Wold-style-cast", "-Wcast-align",
              "-Wnon-virtual-dtor", "-Woverloaded-virtual", "-Wnull-dereference",
              "-Wdouble-promotion", "-Wformat=2")
# Exact registered tests: golden/determinism, codec-is-a-separate-artifact with
# unchanged no-codec output, and explicit rejection of unsupported constructs.
CPP_SMOKE_TESTS = ("generated_codec_matches_the_golden_and_is_deterministic",
                   "codec_is_a_separate_artifact_and_leaves_the_model_and_api_unchanged",
                   "unsupported_constructs_are_rejected_before_any_output")
# CPP-OMS-002R1: offline regression for the authentic-Log value kinds. Each
# existing synthetic fixture is generated through the production CLI and
# tests/cpp-codec/shapes_consumer.cpp is compiled with CPP_STRICT and run; its
# deterministic summary (positive round trips plus negative rejections) must
# match exactly. No UCI schema is fetched.
CPP_SHAPES = (
    ("service-generate/codec-hexbinary", "HEX", 23, 8),          # hexBinary + hexBinary Choice
    ("service-generate/codec-ada-repeated-temporal", "TEMPORAL", 15, 6),  # dateTime/duration
    ("service-generate/codec-ada-choice", "CHOICE", 36, 13),     # Choice, nested Choice
)


# CPP-OMS-003: offline regression for the handwritten C++17 LA-CAL runtime
# (cpp/oms-lacal-runtime). The synthetic runtime-test service is generated
# through the production CLI with its codec; each suite is compiled with
# CPP_STRICT against Boost.Beast headers and run against the test-only
# loopback mock peer, and must print exactly its summary. No Sleet, no UCI,
# no sanitizers or clang++ (those stay in scripts/check-cpp-oms-003-*.sh).
CPP_RUNTIME_SOURCES = ("cpp/oms-lacal-runtime/src/owp.cpp", "cpp/oms-lacal-runtime/src/runtime.cpp")
CPP_RUNTIME_SUITES = (
    # (binary, test source, needs the generated runtime-test headers, exact summary)
    ("lacal-owp-unit", "tests/cpp-lacal/owp_unit_test.cpp", False,
     "CPP_OMS_003_OWP_UNIT_COMPLETE tests=6 checks=101"),
    ("lacal-mock", "tests/cpp-lacal/runtime_mock_test.cpp", True,
     "CPP_OMS_003_MOCK_COMPLETE tests=30 checks=364"),
    # CPP-OMS-003R1: close/timeout/loss while a large async write is pending
    # (paused loopback peer), plus the delivery/event byte bounds.
    ("lacal-shutdown", "tests/cpp-lacal/runtime_shutdown_test.cpp", True,
     "CPP_OMS_003_SHUTDOWN_COMPLETE tests=12 checks=217"),
)
CPP_WSS_SMOKE_MARKER = "CPP_OMS_011_WSS_SMOKE_COMPLETE"


# CPP-OMS-004: offline Float64 numerical regression. The synthetic Float64
# fixture is generated through the production CLI; the unchanged Task 096
# exact-rational oracle regenerates its frozen corpus (hashes checked) and the
# focused subset (every non-exhaustive conversion row, every 128th encoding);
# tests/cpp-codec/float64_consumer.cpp is compiled with CPP_STRICT and must
# report exactly its edge, decode and encode summaries, and the oracle must
# accept every encoder token. No UCI, no Sleet; clang++, sanitizers and the
# full corpus stay in cpp_codec.rs and scripts/check-cpp-oms-004-*.sh.
CPP_FLOAT64_FIXTURE = "cpp-codec/float64/float64"
CPP_FLOAT64_ORACLE = "tests/cpp-codec/float64_oracle.py"
CPP_FLOAT32_FIXTURE = "cpp-codec/float32/float32"
CPP_FLOAT32_MARKER = ("CPP_OMS_010_FLOAT32 edges=22 documents=3 rejections=36 "
                      "encode_rejections=1 recovery=13 concurrent_iterations=64")
CPP_CHOICE_OCCURRENCE_FIXTURE = "cpp-codec/choice-occurrence/choice-occurrence"
CPP_TIME_ZULU_FIXTURE = "cpp-codec/time-zulu/time-zulu"
CPP_TIME_ZULU_MARKER = "CPP_OMS_013_TIME values=9 placements=3 rejections=30 recovery=30 concurrent=64"
CPP_POLYMORPHIC_FIXTURE = "cpp-codec/polymorphic/polymorphic"
CPP_POLYMORPHIC_MARKER = "CPP_OMS_014_POLYMORPHIC documents=4 rejections=43 recovery=43 concurrent=64"
# CPP-OMS-016: the synthetic Unicode 3.1 fixture. The oracle derives verdicts
# from the XSD facets and the frozen Nd ranges; the consumer also walks every
# Unicode scalar value and the frozen Task 066 corpus. No UCI, no download.
CPP_UNICODE31_FIXTURE = "cpp-codec/unicode31/unicode31"
CPP_UNICODE31_ORACLE = "tests/cpp-codec/unicode31_oracle.py"
CPP_UNICODE31_ORACLE_MARKER = "CPP_OMS_016_ORACLE cases=43768 accepted=6418"
CPP_UNICODE31_MARKER = ("CPP_OMS_016_UNICODE31 documents=5 rejections=72 scalars=3336192 "
                        "corpus=560 concurrent=64\nCPP_OMS_016_REFERENCE cases=43768 accepted=6418")
CPP_CHOICE_OCCURRENCE_MARKER = "CPP_OMS_012_CHOICE documents=6 rejections=24 recovery=24 concurrent_iterations=64"
CPP_FLOAT64_MARKERS = {
    # The focused subset's SHA-256 is pinned too: a changed oracle or subset fails.
    "focused": ("CPP_OMS_004_FOCUSED conversions=6693 encodings=161 "
                "sha256-conversions=ae2c40fb1d3e01634f97470f0367f4f90461912770a99328c43b80ccea799c8a"),
    "selftest": "CPP_OMS_004_ORACLE_SELFTEST cases=18 failures=0",
    "edge": "CPP_OMS_004_FLOAT64 checks=305 rejections=103",
    "decode": "CPP_OMS_004_DECODE rows=6693 finite=6688 overflow=5 mismatches=0",
    "encode": "CPP_OMS_004_ENCODE rows=161 roundtrip_mismatches=0",
    "check-encoding": "CPP_OMS_004_ORACLE_ENCODING rows=161 mismatches=0",
}


# CPP-OMS-005: offline bounded-ASCII regression. The synthetic fixture (every
# constrained String a pinned Task 058 row, incl. the zero-length EmptyType
# shape) is generated through the production CLI with its codec;
# tests/cpp-codec/bounded_ascii_consumer.cpp is compiled with CPP_STRICT and
# must report exactly its summary. No UCI, no Sleet; clang++, sanitizers and the
# negative controls stay in cpp_codec.rs and scripts/check-cpp-oms-005-*.sh.
CPP_BOUNDED_ASCII_FIXTURE = "cpp-codec/bounded-ascii/bounded-ascii"
CPP_BOUNDED_ASCII_MARKER = "CPP_OMS_005_BOUNDED_ASCII checks=289 rejections=148"


# CPP-OMS-006: offline structured-ASCII regression. The shared Task 059 fixture
# (IMO number, overlapping-prefix PRF code, file name, octal and model code in
# required, optional, bounded, unbounded and Choice positions) is generated
# through the production CLI with its codec; tests/cpp-codec/structured_ascii_consumer.cpp
# is compiled with CPP_STRICT and must report exactly its summary. No UCI, no
# Sleet; clang++, sanitizers, the 27-row consumer and the negative controls stay
# in cpp_codec.rs and scripts/check-cpp-oms-006-*.
CPP_STRUCTURED_ASCII_FIXTURE = "service-generate/codec-structured-ascii"
CPP_STRUCTURED_ASCII_MARKER = "CPP_OMS_006_STRUCTURED_ASCII checks=323 rejections=166"
CPP_HEX_FIXTURE = "cpp-codec/constrained-hex/constrained-hex"
CPP_HEX_MARKER = "CPP_OMS_007_HEX checks=272 rejections=67"


# CPP-OMS-008: offline unit test of the standalone C++ UCI Log receiver
# (examples/cpp-uci-client): CLI validation before any connection, explicit
# verified-WSS options and plaintext refusal, the bounded queue, runtime-outcome/exit
# mapping. Compiled with CPP_STRICT against the runtime's public headers and
# sources; no UCI schema, generated UCI type, network or Sleet (those stay in
# scripts/check-cpp-oms-008-log-client.sh).
CPP_CLIENT_UNIT_SOURCE = "examples/cpp-uci-client/tests/unit_test.cpp"
CPP_CLIENT_UNIT_MARKER = "CPP_OMS_008_CLIENT_UNIT_COMPLETE checks=141"


def cpp_shape_marker(shape, checks, rejections):
    return f"CPP_OMS_002_SHAPES_COMPLETE shape={shape} checks={checks} rejections={rejections}"


def classify(paths):
    """Unknown/unsafe paths select every lightweight suite, never Deep CI."""
    selected = set()
    workflows = False
    paths = list(paths)
    if not paths:
        return set(BACKENDS), True
    for path in paths:
        if (not isinstance(path, str) or not path or "\\" in path
                or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in path)
                or PurePosixPath(path).is_absolute()
                or any(p in ("", ".", "..") for p in path.split("/"))):
            return set(BACKENDS), True
        if path.startswith(".github/workflows/") and path.endswith((".yml", ".yaml")):
            workflows = True
        elif path.endswith((".md", ".rst", ".txt")) and (
                path.startswith("docs/") or path.startswith(("README.", "CONTRIBUTING.", "CHANGELOG."))):
            continue
        elif path in ("LICENSE", "NOTICE"):
            continue
        elif PurePosixPath(path).name in ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml"):
            selected.update(BACKENDS)
        elif path.startswith(("crates/backend-python/", "python/", "tests/fixtures/python-",
                              "tests/python-", "crates/cli/tests/python_",
                              "scripts/check-py", "scripts/test-py", "scripts/measure-py",
                              "examples/python-uci-client/")):
            selected.add("python")
        elif path.startswith(("crates/backend-rust/", "crates/runtime-rust/",
                              "crates/runtime-api-rust/", "crates/runtime-rust-facade-tests/",
                              "tests/rust-", "tests/fixtures/rust-")):
            selected.add("rust")
        elif path == SHARED_FLOAT_CORE:
            selected.update(("ada", "cpp"))
        elif (path.startswith(("crates/backend-ada/", "ada/", "qualification/ada/",
                               "tests/ada-", "tests/fixtures/ada-", "examples/ada-uci-client/", "scripts/task115/",
                               "tests/fixtures/service-generate/codec-ada-",
                               "crates/cli/tests/ada_", "scripts/task102/", "scripts/task103/",
                               "scripts/task104/", "scripts/task105/", "scripts/task106/", "scripts/task109/",
                               "scripts/task110/", "scripts/task111/", "scripts/task112/", "scripts/task113/", "scripts/task114/", "scripts/task116/", "tests/fixtures/task110/", "tests/fixtures/task102/",
                               "tests/fixtures/task103/", "tests/fixtures/task104/",
                               "tests/fixtures/task105/", "tests/fixtures/task106/"))
              or path in ("scripts/task102_evidence.py", "scripts/task103_evidence.py",
                          "scripts/task104_evidence.py", "scripts/task105_evidence.py",
                          "scripts/task106_evidence.py")
              or (path.startswith(("scripts/test_task102", "scripts/test_task103")) and path.endswith(".py"))
              or (path.startswith(("scripts/test_task104", "scripts/test_task105", "scripts/test_task106"))
                  and "/" not in path.removeprefix("scripts/") and path.endswith(".py"))):
            selected.add("ada")
        elif (path.startswith(("crates/backend-cpp/", "tests/cpp-codec/", "tests/fixtures/cpp-codec/",
                               "cpp/oms-lacal-runtime/", "tests/cpp-lacal/", "examples/cpp-uci-client/"))
              or path in ("crates/cli/tests/cpp_codec.rs", "scripts/check-cpp-oms-001.sh",
                          "scripts/check-cpp-oms-008-log-client.sh",
                          "scripts/check-cpp-oms-001-parity.sh",
                          "scripts/check-cpp-oms-002-real-log.sh",
                          "scripts/check-cpp-oms-003-runtime.sh",
                          "scripts/check-cpp-oms-003-real-log-sleet.sh",
                          "scripts/check-cpp-oms-011-verified-wss.sh",
                          "scripts/check-cpp-oms-004-position-report.sh",
                          "scripts/check-cpp-oms-005-amti-settings.sh",
                          "scripts/check-cpp-oms-010-float32.py",
                          "scripts/check-cpp-oms-012-choice-occurrence.py",
                          "scripts/check-cpp-oms-013-time-zulu.py",
                          "scripts/check-cpp-oms-014-polymorphic.py",
                          "scripts/check-cpp-oms-015-uninhabited.py",
                          "scripts/check-cpp-oms-016-unicode31.py",
                          "scripts/check-cpp-oms-016-coverage.py",
                          "scripts/check-cpp-oms-006-file-metadata.sh",
                          "scripts/check-cpp-oms-006-codec-sweep.py")):
            selected.add("cpp")
        else:
            selected.update(BACKENDS)
    return selected, workflows


def route(base, head):
    try:
        # --no-renames deliberately reports BOTH sides of every rename as D+A.
        # NUL delimiting handles spaces/newlines; no path is evaluated by a shell.
        for revision in (base, head):
            if not re.fullmatch(r"[0-9a-f]{40}", revision):
                raise ValueError("expected full Git object IDs")
        data = subprocess.check_output(
            ["git", "diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", base, head, "--"],
            cwd=ROOT)
        if data and not data.endswith(b"\0"):
            raise ValueError("unterminated diff")
        return classify(data[:-1].decode("utf-8", errors="strict").split("\0") if data else [])
    except (OSError, subprocess.CalledProcessError, UnicodeError, ValueError) as error:
        print(f"Diff unavailable/unclassifiable: {error}; running all smoke suites", flush=True)
        return set(BACKENDS), True


def checked(command, *, cwd=ROOT, marker=None, tests=False, env=None):
    print("+ " + shlex.join(map(str, command)), flush=True)
    result = subprocess.run(command, cwd=cwd, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    print(result.stdout, end="", flush=True)
    if result.returncode:
        raise subprocess.CalledProcessError(result.returncode, command)
    if marker and marker not in result.stdout:
        raise RuntimeError(f"Missing execution marker: {marker}")
    if tests:
        counts = re.findall(r"test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored", result.stdout)
        if not counts or sum(int(row[0]) for row in counts) == 0 or any(
                int(failed) or int(ignored) for _, failed, ignored in counts):
            raise RuntimeError("Smoke tests missing, ignored, or not executed")
        if re.search(r"\bskip(?:ped|ping)?\b", result.stdout, re.I):
            raise RuntimeError("Unexpected smoke test skip")
    return result.stdout


def generate(language, scratch, fixture):
    contract = {"python-codec/oam": "python-codec/service",
                "cpp-codec/oam": "cpp-codec/service",
                CPP_FLOAT64_FIXTURE: "cpp-codec/float64/service",
                CPP_FLOAT32_FIXTURE: "cpp-codec/float32/service",
                CPP_CHOICE_OCCURRENCE_FIXTURE: "cpp-codec/choice-occurrence/service",
                CPP_TIME_ZULU_FIXTURE: "cpp-codec/time-zulu/service",
                CPP_POLYMORPHIC_FIXTURE: "cpp-codec/polymorphic/service",
                CPP_UNICODE31_FIXTURE: "cpp-codec/unicode31/service",
                CPP_BOUNDED_ASCII_FIXTURE: "cpp-codec/bounded-ascii/service",
                CPP_HEX_FIXTURE: "cpp-codec/constrained-hex/service"}.get(fixture, fixture)
    checked([ROOT / "target/debug/ams-gra-codegen-oms", "service-generate",
             "--schema", ROOT / f"tests/fixtures/{fixture}.xsd",
             "--contract", ROOT / f"tests/fixtures/{contract}.yaml",
             "--language", language, "--world", "closed-schema", "--with-codec",
             "--output", scratch])


def cpp_smoke(scratch):
    """Generate through the production CLI, compile the real consumer, execute it.

    A missing compiler (FileNotFoundError), compile error, failed consumer or
    consumer that did not actually run its checks all raise, failing the job.
    """
    checked(["g++", "--version"], marker="g++")
    # Exact registered tests; the marker proves all three ran (none skipped).
    checked(["cargo", "test", "--locked", "-p", "ams-gra-codegen-oms", "--test", "cpp_codec",
             "--", "--exact", *CPP_SMOKE_TESTS, "--nocapture"],
            marker="test result: ok. 3 passed; 0 failed", tests=True)
    generate("cpp", scratch, "cpp-codec/oam")
    for name in ("oam.hpp", "service_api.hpp", "service_codec.hpp"):
        if not (scratch / name).is_file():
            raise RuntimeError(f"C++ smoke: production CLI did not generate {name}")
    consumer = scratch / "consumer"
    checked(["g++", *CPP_STRICT, "-I", scratch, ROOT / "tests/cpp-codec/consumer.cpp",
             "-o", consumer])
    output = checked([consumer])
    match = re.search(r"^(\d+) checks, 0 failures$", output, re.M)
    if not match or int(match.group(1)) < 100:
        raise RuntimeError("C++ smoke: consumer did not report its positive and negative checks")
    for fixture, shape, checks, rejections in CPP_SHAPES:
        out = scratch.parent / f"cpp-shape-{shape.lower()}"
        generate("cpp", out, fixture)
        for name in ("oam.hpp", "service_api.hpp", "service_codec.hpp"):
            if not (out / name).is_file():
                raise RuntimeError(f"C++ smoke: production CLI did not generate {name} for {fixture}")
        binary = out / f"shapes-{shape}"
        checked(["g++", *CPP_STRICT, f"-DSHAPE_{shape}", "-I", out,
                 ROOT / "tests/cpp-codec/shapes_consumer.cpp", "-o", binary])
        marker = cpp_shape_marker(shape, checks, rejections)
        if marker not in checked([binary]).splitlines():
            raise RuntimeError(f"C++ smoke: shapes consumer {shape} did not report exactly: {marker}")
    print("CPP OMS-002 SHAPES PASSED", flush=True)
    cpp_runtime_smoke(scratch.parent / "cpp-lacal")
    cpp_float64_smoke(scratch.parent / "cpp-float64")
    cpp_bounded_ascii_smoke(scratch.parent / "cpp-bounded-ascii")
    cpp_structured_ascii_smoke(scratch.parent / "cpp-structured-ascii")
    cpp_hex_smoke(scratch.parent / "cpp-constrained-hex")
    cpp_float32_smoke(scratch.parent / "cpp-float32")
    cpp_choice_occurrence_smoke(scratch.parent / "cpp-choice-occurrence")
    cpp_time_zulu_smoke(scratch.parent / "cpp-time-zulu")
    cpp_polymorphic_smoke(scratch.parent / "cpp-polymorphic")
    cpp_unicode31_smoke(scratch.parent / "cpp-unicode31")
    print("CPP SMOKE PASSED", flush=True)


def cpp_runtime_smoke(out):
    """CPP-OMS-003: generate runtime-test, strict-compile and run the runtime suites."""
    out.mkdir(parents=True, exist_ok=True)
    generated = out / "runtime-test"
    generate("cpp", generated, "service-generate/runtime-test")
    for name in ("service_api.hpp", "service_codec.hpp"):  # model header: test.hpp
        if not (generated / name).is_file():
            raise RuntimeError(f"C++ smoke: production CLI did not generate {name} for runtime-test")
    for binary_name, source, needs_generated, marker in CPP_RUNTIME_SUITES:
        binary = out / binary_name
        sources = [ROOT / source, ROOT / CPP_RUNTIME_SOURCES[0]]
        if needs_generated:
            sources.append(ROOT / CPP_RUNTIME_SOURCES[1])
        include = ["-I", ROOT / "cpp/oms-lacal-runtime/include"]
        if needs_generated:
            include += ["-I", generated]
        checked(["g++", *CPP_STRICT, "-pthread", *include, *sources, "-o", binary])
        if marker not in checked([binary]).splitlines():
            raise RuntimeError(f"C++ smoke: {binary_name} did not report exactly: {marker}")
    print("CPP OMS-003 RUNTIME PASSED", flush=True)
    # CPP-OMS-008: the standalone client's release-agnostic logic, same runtime build.
    binary = out / "cpp-uci-client-unit"
    checked(["g++", *CPP_STRICT, "-pthread", "-I", ROOT / "cpp/oms-lacal-runtime/include",
             "-I", ROOT / "examples/cpp-uci-client/src", ROOT / CPP_CLIENT_UNIT_SOURCE,
             *(ROOT / source for source in CPP_RUNTIME_SOURCES), "-o", binary])
    if CPP_CLIENT_UNIT_MARKER not in checked([binary]).splitlines():
        raise RuntimeError(f"C++ smoke: cpp-uci-client-unit did not report exactly: {CPP_CLIENT_UNIT_MARKER}")
    print("CPP OMS-008 CLIENT UNIT PASSED", flush=True)
    # CPP-OMS-011: compile the native TLS variant, then require a verified
    # loopback session and a wrong-SAN rejection, without UCI or Sleet.
    binary = out / "lacal-tls-probe"
    checked(["g++", *CPP_STRICT, "-O1", "-pthread", "-DAMS_GRA_LACAL_ENABLE_TLS=1",
             "-I", ROOT / "cpp/oms-lacal-runtime/include", ROOT / "tests/cpp-lacal/runtime_tls_probe.cpp",
             *(ROOT / source for source in CPP_RUNTIME_SOURCES), "-Wl,--wrap=getaddrinfo", "-lssl", "-lcrypto", "-o", binary])
    output = checked([sys.executable, ROOT / "tests/cpp-lacal/verified_wss.py", "offline", binary, out / "wss", "--smoke"])
    if CPP_WSS_SMOKE_MARKER not in output.splitlines():
        raise RuntimeError(f"C++ smoke: WSS probe did not report exactly: {CPP_WSS_SMOKE_MARKER}")


def cpp_float64_smoke(out):
    """CPP-OMS-004: generated Float64 codec against the exact oracle (focused corpus)."""
    out.mkdir(parents=True, exist_ok=True)
    generated = out / "float64"
    generate("cpp", generated, CPP_FLOAT64_FIXTURE)
    for name in ("oam.hpp", "service_api.hpp", "service_codec.hpp"):
        if not (generated / name).is_file():
            raise RuntimeError(f"C++ smoke: production CLI did not generate {name} for the Float64 fixture")
    oracle = [sys.executable, "-I", ROOT / CPP_FLOAT64_ORACLE]

    def exactly(output, key):
        if CPP_FLOAT64_MARKERS[key] not in output.splitlines():
            raise RuntimeError(f"C++ smoke: Float64 {key} did not report exactly: {CPP_FLOAT64_MARKERS[key]}")

    corpus = out / "corpus"
    exactly(checked([*oracle, "corpus", corpus, "--focused"]), "focused")
    exactly(checked([*oracle, "selftest"]), "selftest")
    binary = out / "float64-consumer"
    checked(["g++", *CPP_STRICT, "-O2", "-I", generated, ROOT / "tests/cpp-codec/float64_consumer.cpp",
             "-o", binary])
    exactly(checked([binary]), "edge")
    exactly(checked([binary, "decode", corpus / "focused-conversions.tsv"]), "decode")
    tokens = out / "tokens.tsv"
    exactly(checked([binary, "encode", corpus / "focused-encoding.tsv", tokens]), "encode")
    exactly(checked([*oracle, "check-encoding", tokens]), "check-encoding")
    print("CPP OMS-004 FLOAT64 PASSED", flush=True)


def cpp_bounded_ascii_smoke(out):
    """CPP-OMS-005: generated bounded-ASCII codec against hand-written JSON."""
    out.mkdir(parents=True, exist_ok=True)
    generated = out / "bounded-ascii"
    generate("cpp", generated, CPP_BOUNDED_ASCII_FIXTURE)
    for name in ("oam.hpp", "service_api.hpp", "service_codec.hpp"):
        if not (generated / name).is_file():
            raise RuntimeError(f"C++ smoke: production CLI did not generate {name} for the bounded-ASCII fixture")
    binary = out / "bounded-ascii-consumer"
    checked(["g++", *CPP_STRICT, "-I", generated, ROOT / "tests/cpp-codec/bounded_ascii_consumer.cpp",
             "-o", binary])
    if CPP_BOUNDED_ASCII_MARKER not in checked([binary]).splitlines():
        raise RuntimeError(f"C++ smoke: bounded-ASCII consumer did not report exactly: {CPP_BOUNDED_ASCII_MARKER}")
    print("CPP OMS-005 BOUNDED ASCII PASSED", flush=True)


def cpp_structured_ascii_smoke(out):
    """CPP-OMS-006: generated structured-ASCII codec against hand-written JSON."""
    out.mkdir(parents=True, exist_ok=True)
    generated = out / "structured-ascii"
    generate("cpp", generated, CPP_STRUCTURED_ASCII_FIXTURE)
    for name in ("oam.hpp", "service_api.hpp", "service_codec.hpp"):
        if not (generated / name).is_file():
            raise RuntimeError(f"C++ smoke: production CLI did not generate {name} for the structured-ASCII fixture")
    binary = out / "structured-ascii-consumer"
    checked(["g++", *CPP_STRICT, "-I", generated, ROOT / "tests/cpp-codec/structured_ascii_consumer.cpp",
             "-o", binary])
    if CPP_STRUCTURED_ASCII_MARKER not in checked([binary]).splitlines():
        raise RuntimeError(f"C++ smoke: structured-ASCII consumer did not report exactly: {CPP_STRUCTURED_ASCII_MARKER}")
    print("CPP OMS-006 STRUCTURED ASCII PASSED", flush=True)


def cpp_hex_smoke(out):
    """Check the generated constrained hexBinary codec without UCI or Sleet."""
    out.mkdir(parents=True, exist_ok=True)
    generated = out / "generated"
    generate("cpp", generated, CPP_HEX_FIXTURE)
    for name in ("oam.hpp", "service_api.hpp", "service_codec.hpp"):
        if not (generated / name).is_file():
            raise RuntimeError(f"C++ smoke: production CLI did not generate {name} for constrained hexBinary")
    binary = out / "constrained-hex-consumer"
    checked(["g++", *CPP_STRICT, "-I", generated, ROOT / "tests/cpp-codec/constrained_hex_consumer.cpp",
             "-o", binary])
    if checked([binary]).strip() != CPP_HEX_MARKER:
        raise RuntimeError(f"C++ smoke: constrained-hex consumer did not report exactly: {CPP_HEX_MARKER}")
    print("CPP CONSTRAINED HEX PASSED", flush=True)


def cpp_float32_smoke(out):
    """Bounded synthetic binary32 regression; the full oracle stays offline."""
    out.mkdir(parents=True, exist_ok=True)
    generated = out / "generated"
    generate("cpp", generated, CPP_FLOAT32_FIXTURE)
    binary = out / "float32-consumer"
    checked(["g++", *CPP_STRICT, "-pthread", "-I", generated,
             ROOT / "tests/cpp-codec/float32_consumer.cpp", "-o", binary])
    if checked([binary]).strip() != CPP_FLOAT32_MARKER:
        raise RuntimeError("C++ smoke: missing exact Float32 edge summary")
    print("CPP OMS-010 FLOAT32 PASSED", flush=True)


def cpp_choice_occurrence_smoke(out):
    """Bounded, offline C++ Choice alternative occurrence regression."""
    out.mkdir(parents=True, exist_ok=True)
    generated = out / "generated"
    generate("cpp", generated, CPP_CHOICE_OCCURRENCE_FIXTURE)
    binary = out / "choice-occurrence-consumer"
    checked(["g++", *CPP_STRICT, "-pthread", "-I", generated,
             ROOT / "tests/cpp-codec/choice_occurrence_consumer.cpp", "-o", binary])
    if checked([binary]).strip() != CPP_CHOICE_OCCURRENCE_MARKER:
        raise RuntimeError(f"C++ smoke: Choice occurrence consumer did not report exactly: {CPP_CHOICE_OCCURRENCE_MARKER}")
    print("CPP OMS-012 CHOICE OCCURRENCE PASSED", flush=True)


def cpp_time_zulu_smoke(out):
    """Bounded named Time codec regression: no pinned schema or broker."""
    out.mkdir(parents=True, exist_ok=True)
    generated = out / "generated"
    generate("cpp", generated, CPP_TIME_ZULU_FIXTURE)
    binary = out / "time-zulu-consumer"
    checked(["g++", *CPP_STRICT, "-pthread", "-I", generated,
             ROOT / "tests/cpp-codec/time_zulu_consumer.cpp", "-o", binary])
    if checked([binary]).strip() != CPP_TIME_ZULU_MARKER:
        raise RuntimeError(f"C++ smoke: Time consumer did not report exactly: {CPP_TIME_ZULU_MARKER}")
    print("CPP OMS-013 TIME PASSED", flush=True)


def cpp_polymorphic_smoke(out):
    """Bounded `$type` codec regression: no pinned schema or broker."""
    out.mkdir(parents=True, exist_ok=True)
    generated = out / "generated"
    generate("cpp", generated, CPP_POLYMORPHIC_FIXTURE)
    binary = out / "polymorphic-consumer"
    checked(["g++", *CPP_STRICT, "-pthread", "-I", generated,
             ROOT / "tests/cpp-codec/polymorphic_consumer.cpp", "-o", binary])
    if checked([binary]).strip() != CPP_POLYMORPHIC_MARKER:
        raise RuntimeError(f"C++ smoke: polymorphic consumer did not report exactly: {CPP_POLYMORPHIC_MARKER}")
    print("CPP OMS-014 POLYMORPHIC PASSED", flush=True)


def cpp_unicode31_smoke(out):
    """Bounded Unicode 3.1 String codec regression: no pinned schema or broker."""
    out.mkdir(parents=True, exist_ok=True)
    generated = out / "generated"
    generate("cpp", generated, CPP_UNICODE31_FIXTURE)
    reference = out / "reference.tsv"
    oracle = checked([sys.executable, "-I", ROOT / CPP_UNICODE31_ORACLE, reference])
    if oracle.strip() != CPP_UNICODE31_ORACLE_MARKER:
        raise RuntimeError(f"C++ smoke: Unicode oracle did not report exactly: {CPP_UNICODE31_ORACLE_MARKER}")
    binary = out / "unicode31-consumer"
    checked(["g++", *CPP_STRICT, "-O1", "-pthread", "-I", generated,
             ROOT / "tests/cpp-codec/unicode31_consumer.cpp", "-o", binary])
    fixtures = ROOT / "tests/fixtures/string"
    ran = checked([binary, fixtures / "task066-unicode31-nd.tsv", fixtures / "task066-corpus.tsv", reference])
    if ran.strip() != CPP_UNICODE31_MARKER:
        raise RuntimeError(f"C++ smoke: Unicode consumer did not report exactly: {CPP_UNICODE31_MARKER}")
    print("CPP OMS-016 UNICODE31 PASSED", flush=True)


def smoke(backend):
    started = time.monotonic()
    print(f"SMOKE START {backend}", flush=True)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    if backend == "python":
        checked([sys.executable, "-c", "import sys; assert sys.version_info[:2] == (3, 11); print(sys.version)"])
        env["PYTHON"] = sys.executable
        checked(["cargo", "test", "--locked", "-p", "ams-gra-oms-backend-python",
                 "--test", "models", "--test", "codecs", "--", "--nocapture"], tests=True, env=env)
    else:
        # Focused deterministic renderer tests; no full backend/corpus campaign.
        for name in ("track_matches_golden_and_is_deterministic", "schema_set_matches_dependency_order_golden"):
            checked(["cargo", "test", "--locked", "-p", f"ams-gra-oms-backend-{backend}",
                     "--lib", f"tests::{name}", "--", "--exact", "--nocapture"], tests=True)
    checked(["cargo", "build", "--locked", "-p", "ams-gra-codegen-oms", "--bin", "ams-gra-codegen-oms"])
    with tempfile.TemporaryDirectory(prefix=f"pr-smoke-{backend}-") as directory:
        scratch = Path(directory) / "consumer"
        if backend == "python":
            # Public production CLI generates both the model and JSON codec.
            generate("python", scratch, "python-codec/oam")
            checked([sys.executable, ROOT / "crates/backend-python/tests/codec_runtime.py",
                     scratch, "flat", "https://www.vdl.afrl.af.mil/programs/oam",
                     ROOT / "tests/fixtures/python-codec"], marker="Ran 9 tests", env=env)
        elif backend == "cpp":
            cpp_smoke(scratch)
        elif backend == "rust":
            checked([ROOT / "target/debug/ams-gra-codegen-oms", "generate", "--schema",
                     ROOT / "crates/xsd-frontend/tests/fixtures/track.xsd", "--language", "rust",
                     "--world", "closed-schema", "--output", scratch])
            shutil.copy2(ROOT / "tests/pr-smoke/rust_consumer.rs", scratch / "main.rs")
            checked(["rustc", "--edition=2024", "main.rs", "-o", "consumer"], cwd=scratch)
            checked([scratch / "consumer"], cwd=scratch, marker="RUST SMOKE PASSED")
        else:
            checked([sys.executable, "-m", "unittest", "discover", "-s", "scripts/task109",
                     "-p", "test_qualification.py", "-v"], env=env, marker="Ran 5 tests")
            checked([sys.executable, "-m", "unittest", "discover", "-s", "scripts/task110",
                     "-p", "test_qualification.py", "-v"], env=env, marker="OK")
            checked([sys.executable, "-m", "unittest", "discover", "-s", "scripts/task111",
                     "-p", "test_qualification.py", "-v"], env=env, marker="OK")
            generate("ada", scratch, "service-generate/codec-ada-minimal")
            shutil.copy2(ROOT / "tests/pr-smoke/ada_consumer.adb", scratch)
            shutil.copytree(ROOT / "ada/oms-json-support", Path(directory) / "support")
            (scratch / "alire.toml").write_text(
                'name = "pr_smoke_consumer"\nversion = "0.1.0-dev"\n'
                'description = "PR generated codec smoke"\nlicenses = "MIT"\n'
                'project-files = ["consumer.gpr"]\n[[depends-on]]\n'
                'ams_gra_oms_json = "=0.1.0-dev"\ngprbuild = "=26.0.1"\n'
                'gnat_native = "=16.1.0"\n[[pins]]\n'
                'ams_gra_oms_json = { path = "../support" }\n')
            (scratch / "consumer.gpr").write_text(
                'with "ams_gra_oms_json";\nproject Consumer is\n'
                'for Source_Dirs use ("."); for Object_Dir use "obj";\n'
                'for Exec_Dir use "bin"; for Main use ("ada_consumer.adb");\n'
                'package Compiler is for Default_Switches ("Ada") use '
                '("-gnat2022", "-gnato", "-O0"); end Compiler;\nend Consumer;\n')
            checked(["alr", "--version"], marker="alr 2.1.1")
            checked(["alr", "-n", "toolchain", "--select", "--local",
                     "gnat_native=16.1.0", "gprbuild=26.0.1"], cwd=scratch)
            checked(["alr", "-n", "exec", "--", "gnat", "--version"], cwd=scratch, marker="GNAT 16.1.0")
            checked(["alr", "-n", "exec", "--", "gprbuild", "--version"], cwd=scratch, marker="26.0.0")
            checked(["alr", "-n", "build"], cwd=scratch)
            checked([scratch / "bin/ada_consumer"], cwd=scratch, marker="ADA SMOKE PASSED")
            # The C++17 conversion bridge alone; generated Ada over it runs in ada-cpp17-codec.yml.
            checked([sys.executable, ROOT / "scripts/check-ada-oms-codec-001.py", "bridge", "--scratch",
                     Path(directory) / "bridge", "--compilers", "g++"],
                    env=env, marker="ADA_OMS_CODEC_001_COMPLETE stage=bridge cells=1")
    print(f"SMOKE PASS {backend} elapsed_seconds={time.monotonic() - started:.3f}", flush=True)


def execute(backends, workflows, runner=smoke, validator=None):
    if workflows:
        (validator or (lambda: checked(["bash", ROOT / "scripts/check-ci-actionlint.sh"])))()
    for backend in BACKENDS:
        if backend in backends:
            runner(backend)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    router = commands.add_parser("route")
    router.add_argument("--base", required=True)
    router.add_argument("--head", required=True)
    router.add_argument("--github-output", type=Path)
    run = commands.add_parser("run")
    run.add_argument("backend", choices=BACKENDS)
    args = parser.parse_args()
    if args.command == "run":
        smoke(args.backend)
    else:
        selected, workflows = route(args.base, args.head)
        result = {backend: backend in selected for backend in BACKENDS}
        result["workflows"] = workflows
        print(json.dumps(result, sort_keys=True))
        if args.github_output:
            with args.github_output.open("a") as output:
                for key, value in result.items():
                    output.write(f"{key}={str(value).lower()}\n")


if __name__ == "__main__":
    main()