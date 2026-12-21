#!/usr/bin/env python3
"""Extended, broker-independent Float32 qualification for two pinned UCI releases."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

from pr_smoke import CPP_FLOAT32_MARKER, CPP_STRICT

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures"
CONSUMERS = ROOT / "tests/cpp-codec"
MARKINGS = {
    "2.5": "4a8056f1503234d423a0c2495844ab65387febced62bea58b87d4f343e9e7a0b",
    "2.6": "ee6e58d5db9fd80d526bc964b8244ec296d106301640d34c3cb2c5c00b710b88",
}
FILES = {"oam.hpp", "service_api.hpp", "service_codec.hpp"}
SAMPLES = {"DLZ_Request": ("-DFLOAT32_CHECKED",), "DiscreteStatus": ()}
SANITIZERS = {
    "strict": (),
    "asan-ubsan": ("-fsanitize=address,undefined", "-fno-sanitize-recover=all"),
    "tsan": ("-fsanitize=thread",),
}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(out, label, command, *, expected=0, marker=None):
    command = list(map(str, command))
    env = {**os.environ, "ASAN_OPTIONS": "detect_leaks=1:abort_on_error=1",
           "UBSAN_OPTIONS": "halt_on_error=1", "TSAN_OPTIONS": "halt_on_error=1"}
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=900)
    (out / f"{label}.log").write_text(f"+ {shlex.join(command)}\n{result.stdout}{result.stderr}")
    (out / f"{label}.exit").write_text(f"{result.returncode}\n")
    require(result.returncode == expected, f"{out}/{label}: exit {result.returncode}, expected {expected}")
    if marker:
        require(marker in result.stdout.splitlines(), f"{out}/{label}: missing exact marker {marker!r}")
    return result.stdout


def sweep_module():
    spec = importlib.util.spec_from_file_location("cpp_sweep", ROOT / "scripts/check-cpp-oms-006-codec-sweep.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def files(path):
    return {p.name: p.read_bytes() for p in path.iterdir() if p.is_file()}


def generate(out, cli, baseline, schema, contract, *, newly_ready):
    out.mkdir()
    common = ["--schema", schema, "--contract", contract, "--language", "cpp", "--world", "closed-schema"]
    for label, tool, codec, expected in (
        ("base", baseline, not newly_ready, 0), ("plain", cli, False, 0),
        ("codec", cli, True, 0), ("repeat", cli, True, 0),
    ):
        run(out, label, [tool, "service-generate", *common, "--output", out / label,
                         *(["--with-codec"] if codec else [])], expected=expected)
    if newly_ready:
        rejected = out / "baseline-rejected"
        run(out, "baseline-rejected", [baseline, "service-generate", *common, "--with-codec", "--output", rejected], expected=1)
        require(not rejected.exists() and "Float32" in (out / "baseline-rejected.log").read_text(),
                f"{out}: baseline did not atomically reject Float32")
    base, plain, codec, repeat = (files(out / name) for name in ("base", "plain", "codec", "repeat"))
    require(codec.keys() == FILES and codec == repeat, f"{out}: generated files or determinism")
    model_api = {name: value for name, value in codec.items() if name != "service_codec.hpp"}
    require(plain == model_api and base == (model_api if newly_ready else codec), f"{out}: parity failure")
    return out / "codec"


def inventory(sweep, root, marks):
    """Audit authored xs:float restrictions and field sites in both pinned XSD files."""
    import xml.etree.ElementTree as et

    xs = sweep.XS
    schemas = [et.parse(path).getroot() for path in (root, marks)]
    local = lambda name: name.rsplit(":", 1)[-1]
    restrictions = {
        node.get("name"): restriction for schema in schemas for node in schema.findall(xs + "simpleType")
        if (restriction := node.find(xs + "restriction")) is not None
    }
    found = {"float": []}
    while True:
        additions = {
            name: [*found[local(node.get("base", ""))],
                   *[(child.tag.removeprefix(xs), child.get("value")) for child in node if child.tag != xs + "annotation"]]
            for name, node in restrictions.items() if name not in found and local(node.get("base", "")) in found
        }
        if not additions:
            break
        found.update(additions)
    direct, named, inline = [], [], []
    for schema in schemas:
        for owner in schema:
            for field in owner.iter(xs + "element"):
                kind = local(field.get("type", ""))
                if kind in found:
                    entry = [owner.get("name"), field.get("name"), kind]
                    (direct if kind == "float" else named).append(entry)
                if any(local(node.get("base", "")) in found for node in field.iter(xs + "restriction")):
                    inline.append([owner.get("name"), field.get("name")])
    return dict(named_types={name: value for name, value in found.items() if name != "float"},
                direct_fields=direct, named_fields=named, inline_fields=inline)


def matrix(out, compiler, flavor, synthetic, authentic, corpus):
    out.mkdir()
    version = run(out, "version", [compiler, "--version"]).splitlines()[0]
    flags = [*CPP_STRICT, "-O1", "-pthread", *SANITIZERS[flavor]]
    if flavor != "strict":
        flags += ["-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie"]

    def build(label, include, source, extra):
        binary = out / label
        run(out, f"{label}-compile", [compiler, *flags, *extra, "-I", include, CONSUMERS / source, "-o", binary])
        return binary

    binary = build("synthetic", synthetic, "float32_consumer.cpp", ())
    run(out, "edges", [binary], marker=CPP_FLOAT32_MARKER)
    run(out, "decode", [binary, "decode", corpus / "decode.tsv"], marker="CPP_OMS_010_DECODE rows=16968 overflow=6")
    run(out, "encode", [binary, "encode", corpus / "encode.tsv"], marker="CPP_OMS_010_ENCODE rows=10758 overflow=0")
    for (release, message), generated in authentic.items():
        tag = f"{release}-{message}"
        binary = build(tag, generated, "authentic_float32_consumer.cpp", SAMPLES[message])
        version_tag = f"002.{release[-1]}.0"
        run(out, f"{tag}-run", [binary, version_tag], marker=f"CPP_OMS_010_AUTHENTIC uci={version_tag} message={message} "
            "documents=2 rejections=6 recovery=6 concurrent_iterations=64")
    print(f"{out.name}: {version}; 5 compiles and 7 runs exited 0", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("cli", "baseline", "uci-2-5", "uci-2-6", "scratch"):
        parser.add_argument(f"--{option}", required=True, type=lambda path: Path(path).resolve())
    args = parser.parse_args()
    args.scratch.mkdir(parents=True)
    sweep = sweep_module()
    roots = {"2.5": args.uci_2_5, "2.6": args.uci_2_6}
    audit = {}
    for release, root in roots.items():
        marks = root.with_name(f"UCI_SecurityMarkings_v2_{release[-1]}_0.xsd")
        for path, pin in ((root, sweep.PINS[release]), (marks, MARKINGS[release])):
            require(hashlib.sha256(path.read_bytes()).hexdigest() == pin, f"unverified schema: {path}")
        audit[release] = inventory(sweep, root, marks)
    (args.scratch / "float32-inventory.json").write_text(json.dumps(audit, indent=2) + "\n")
    sweep_dir = args.scratch / "sweep"
    run(args.scratch, "sweep", [sys.executable, "-I", ROOT / "scripts/check-cpp-oms-006-codec-sweep.py",
        "--cli", args.cli, "--baseline", args.baseline, "--uci-2-5", roots["2.5"], "--uci-2-6", roots["2.6"],
        "--scratch", sweep_dir, "--workers", "4", "--require-no-loss"], marker="CPP_OMS_006_SWEEP_COMPLETE")
    for release, expected_model in (("2.5", 676), ("2.6", 679)):
        before, after = (json.loads((sweep_dir / f"{label}-{release}.json").read_text()) for label in ("before", "after"))
        _, model, ready_before = sweep.totals(before)
        _, _, ready_after = sweep.totals(after)
        require((len(model), len(ready_before), len(ready_after)) == (expected_model, 409, 431),
                f"{release}: unexpected readiness totals")
        for message, previous in before.items():
            current = after[message]
            require(previous["closure"] == current["closure"], f"{release}/{message}: model closure changed")
            if previous["blocker"] != current["blocker"]:
                require("Float32" in (previous["blocker"] or ""), f"{release}/{message}: unrelated blocker changed")
    synthetic = FIXTURES / "cpp-codec/float32"
    generated = generate(args.scratch / "synthetic", args.cli, args.baseline,
                         synthetic / "float32.xsd", synthetic / "service.yaml", newly_ready=True)
    authentic = {}
    for release, root in roots.items():
        for message in (*SAMPLES, "PositionReport", "FileMetadata"):
            headers = generate(args.scratch / f"{release}-{message}", args.cli, args.baseline, root,
                               sweep_dir / f"contracts-{release}/{message}.yaml", newly_ready=message in SAMPLES)
            if message in SAMPLES:
                authentic[release, message] = headers
    corpus = args.scratch / "corpus"
    run(args.scratch, "oracle", [sys.executable, "-I", CONSUMERS / "float32_oracle.py", corpus],
        marker="CPP_OMS_010_ORACLE decode=16968 encode=10758 overflow=6")
    with ThreadPoolExecutor(max_workers=3) as pool:
        cells = [pool.submit(matrix, args.scratch / f"{name}-{flavor}", compiler, flavor, generated, authentic, corpus)
                 for name, compiler in (("gcc", "g++"), ("clang", "clang++")) for flavor in SANITIZERS]
        for cell in cells:
            cell.result()
    print("CPP_OMS_010_QUALIFICATION_COMPLETE", flush=True)


if __name__ == "__main__":
    main()