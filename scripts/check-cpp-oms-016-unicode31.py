#!/usr/bin/env python3
"""Offline Unicode 3.1 String codec qualification: both pinned UCI releases, two release CLIs.

The baseline CLI is `main` with CPP-OMS-015. Previously qualified codecs are
controlled by byte identity with that CLI, not by rerunning their campaigns.
"""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

import pr_smoke as smoke
import qualification_cargo


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


common = load("cpp_float32", "check-cpp-oms-010-float32.py")
sweep = common.sweep_module()
run, require = common.run, common.require
ROOT, CONSUMERS, FIXTURES = common.ROOT, common.CONSUMERS, common.FIXTURES
PROFILES = ("NITF_DateAndTimeType", "NITF_DateType", "NITF_MSTGTA_TargetLocationType")
SYNTHETIC_PROFILES = ("StampValue", "DayValue", "LocationValue")
SAMPLES = {"AO_CapabilityStatus": None, "SAR_CapabilityStatus": "-DUNICODE_SAR_STATUS",
           "AO_SettingsCommand": "-DUNICODE_AO_SETTINGS", "SAR_SettingsCommand": "-DUNICODE_SAR_SETTINGS"}
GAINS = set(SAMPLES) | {"PO_Activity", "PO_Capability", "PO_CapabilityStatus", "PO_Command",
                        "PO_SettingsCommand", "SAR_Command", "Task"}
# Previously codec-READY authentic messages: their bytes must not move.
UNCHANGED = ("SystemMetadata", "SubsystemStatus", "OpZone", "DLZ", "DLZ_RequestStatus", "PositionReport",
             "FileMetadata", "CommSupportStatus", "OpNotification", "NavigationCapability",
             "ServiceConfigurationParams", "DiscreteStatus", "DLZ_Request", "AMTI_SettingsCommand")
BLOCKER = "String profile Unicode 3.1"
READINESS = (("2.5", 722, 676, 665, 676), ("2.6", 725, 679, 668, 679))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def facets(schema, name):
    xs = sweep.XS
    rule = next(node for node in schema.findall(xs + "simpleType") if node.get("name") == name).find(xs + "restriction")
    return rule.get("base"), [(child.tag.removeprefix(xs), child.get("value")) for child in rule]


def audit(root, markings):
    """The raw XSD: every regex class escape, the three restrictions and their sites."""
    xs = sweep.XS
    schemas = [ET.parse(path).getroot() for path in (root, markings)]
    escaped = {node.get("name") for schema in schemas for node in schema.findall(xs + "simpleType")
               if any(re.search(r"\\[dDwWsSpPiIcC]", p.get("value")) for p in node.iter(xs + "pattern"))}
    require(escaped == set(PROFILES), f"unexpected class-escape declarations: {escaped}")
    derived = [node.get("base") for schema in schemas for node in schema.iter(xs + "restriction")
               if node.get("base", "").split(":")[-1] in PROFILES]
    require(not derived, f"unexpected derivation of a Unicode profile: {derived}")
    synthetic = ET.parse(FIXTURES / f"{smoke.CPP_UNICODE31_FIXTURE}.xsd").getroot()
    declarations = {}
    for name, generic in zip(PROFILES, SYNTHETIC_PROFILES, strict=True):
        declarations[name] = facets(schemas[0], name)
        require(declarations[name] == facets(synthetic, generic), f"synthetic {generic} is not {name}")
    sites = [{"owner": owner.get("name"), "member": field.get("name"), "type": field.get("type").split(":")[-1],
              "min": field.get("minOccurs", "1"), "max": field.get("maxOccurs", "1")}
             for schema in schemas for owner in schema for field in owner.iter(xs + "element")
             if (field.get("type") or "").split(":")[-1] in PROFILES]
    return {"declarations": declarations, "sites": sites}


def generate(out, cli, baseline, schema, contract, newly_ready):
    out.mkdir()
    options = ["--schema", schema, "--contract", contract, "--language", "cpp", "--world", "closed-schema"]
    for label, tool, codec in (("base-plain", baseline, False), ("plain", cli, False),
                               ("codec", cli, True), ("repeat", cli, True)):
        run(out, label, [tool, "service-generate", *options, "--output", out / label,
                         *(["--with-codec"] if codec else [])])
    run(out, "base-codec", [baseline, "service-generate", *options, "--with-codec", "--output",
                            out / "base-codec"], expected=1 if newly_ready else 0)
    base, plain, codec, repeat = (common.files(out / label) for label in ("base-plain", "plain", "codec", "repeat"))
    model_api = {name: content for name, content in codec.items() if name != "service_codec.hpp"}
    require(codec.keys() == common.FILES and codec == repeat, f"{out}: codec missing or nondeterministic")
    require(base == plain == model_api, f"{out}: model/API parity")
    if newly_ready:
        require(not (out / "base-codec").exists() and BLOCKER in (out / "base-codec.log").read_text(),
                f"{out}: baseline did not reject atomically at the Unicode profile")
    else:
        require(common.files(out / "base-codec") == codec, f"{out}: previously qualified codec changed")
    return out / "codec"


def compare_readiness(out, workers):
    reports = out / "sweep"
    summary = {}
    with (out / "readiness.tsv").open("w", newline="") as file:
        ledger = csv.writer(file, delimiter="\t", lineterminator="\n")
        ledger.writerow(("uci", "message", "model", "codec before", "codec after",
                         "first blocker before", "first blocker after"))
        for release, count, model_count, old_count, new_count in READINESS:
            before, after = (json.loads((reports / f"{label}-{release}.json").read_text())
                             for label in ("before", "after"))

            def projection_failures(label, rows):
                return {item["request"]["id"]: item["stderr"].strip()
                        for worker in range(workers)
                        for item in json.loads((reports / f"{label}-{release}-w{worker}/stdout.json").read_text())["results"]
                        if not rows[item["request"]["id"]]["contract_valid"]}

            rejected = projection_failures("before", before)
            require(rejected == projection_failures("after", after) and all(rejected.values()),
                    f"{release}: projection delta")
            _, model, old_ready = sweep.totals(before)
            _, new_model, new_ready = sweep.totals(after)
            require((len(before), len(model), len(old_ready), len(new_ready)) ==
                    (count, model_count, old_count, new_count), f"{release}: unexpected totals")
            require(before.keys() == after.keys() and model == new_model and set(old_ready) <= set(new_ready),
                    f"{release}: selection or readiness loss")
            blocked = {name for name, row in before.items() if sweep.classify(row["blocker"]) == "Unicode 3.1"}
            gains = set(new_ready) - set(old_ready)
            require(blocked == gains == GAINS, f"{release}: unrelated readiness delta: {sorted(gains)}")
            for name, previous in sorted(before.items()):
                current = after[name]
                require(all(previous[k] == current[k] for k in ("contract_valid", "closure", "model")),
                        f"{release}/{name}: model delta")
                if name not in blocked:
                    require(previous["blocker"] == current["blocker"], f"{release}/{name}: unrelated blocker delta")
                if previous["renderable"]:
                    p, pt = map(int, previous["renderable"].split("/"))
                    c, ct = map(int, current["renderable"].split("/"))
                    require(p <= c and pt == ct, f"{release}/{name}: declaration readiness loss")
                ledger.writerow((release, name, current["model"] or "PROJECTION BLOCKED",
                                 previous["codec"] or "NOT RUN", current["codec"] or "NOT RUN",
                                 rejected.get(name, previous["blocker"]) or "-",
                                 rejected.get(name, current["blocker"]) or "-"))
            remaining = Counter(sweep.classify(after[name]["blocker"]) for name in model if name not in new_ready)
            summary[release] = {"global_elements": count, "model_ready": len(model), "codec_before": len(old_ready),
                                "codec_after": len(new_ready), "newly_ready": sorted(gains),
                                "remaining_first_codec_blockers": dict(sorted(remaining.items())),
                                "model_projection_blocked": len(rejected)}
    (out / "readiness-summary.json").write_text(json.dumps(summary, indent=2) + "\n")


RUST_DRIVER = r'''#[path = "../service_api.rs"]
pub mod generated;
use ams_gra_oms_runtime_rust::OmsJsonCodec;
use generated::{model as m, service_codec::ServiceCodec};
use std::io::{BufRead, Write};

fn main() {
    let mut out = std::io::stdout().lock();
    for line in std::io::stdin().lock().lines() {
        let json: serde_json::Value = serde_json::from_str(&line.unwrap()).unwrap();
        let value: Result<m::UnicodePayload, _> = ServiceCodec.decode_payload(&json);
        match value {
            Ok(value) => writeln!(out, "{}", ServiceCodec.encode_payload(&value).unwrap()).unwrap(),
            Err(_) => writeln!(out, "REJECTED").unwrap(),
        }
    }
}
'''
CPP_DRIVER = r'''#include "service_codec.hpp"
#include <iostream>
#include <string>

int main() {
    for (std::string line; std::getline(std::cin, line);) {
        const auto value = service_codec::decode_UnicodePayload(line);
        if (!value.ok()) {
            std::cout << "REJECTED\n";
            continue;
        }
        std::cout << service_codec::encode_UnicodePayload(value.value()).value() << '\n';
    }
}
'''


def wire_parity(out, cli, reference):
    """One fixture, both generated codecs, every reference row: same verdict and same value."""
    out.mkdir()
    schema = FIXTURES / "service-generate/codec-unicode31.xsd"
    for language in ("rust", "cpp"):
        run(out, f"{language}-generate", [cli, "service-generate", "--schema", schema, "--contract",
            schema.with_suffix(".yaml"), "--language", language, "--world", "closed-schema", "--with-codec",
            "--output", out / language])

    documents, verdicts = [], []
    for index, row in enumerate(reference.read_text().splitlines()):
        profile, valid, spelling = row.split("\t")
        value = bytes.fromhex(spelling).decode()
        document = {"Stamp": "202612252359", "Day": "20261225", "Location": "395959.99N1045959.99W",
                    "Selection": {"Date": "20261225"}}
        # Required, optional, repeated and Choice placements take turns.
        if profile == "0":
            document["Stamp"] = value
        elif profile == "1":
            placement = index % 4
            if placement == 0:
                document["Day"] = value
            elif placement == 1:
                document["Optional"] = value
            elif placement == 2:
                document["Repeated"] = [value]
            else:
                document["Selection"] = {"Date": value}
        elif index % 2:
            document["Location"] = value
        else:
            document["Selection"] = {"Position": value}
        documents.append(document)
        verdicts.append(valid == "1")
    text = "".join(json.dumps(item, ensure_ascii=bool(index % 2), separators=(",", ":")) + "\n"
                   for index, item in enumerate(documents))

    (out / "main.cpp").write_text(CPP_DRIVER)
    run(out, "cpp-compile", ["g++", *smoke.CPP_STRICT, "-I", out / "cpp", out / "main.cpp", "-o", out / "cpp-driver"])
    rust = out / "rust"
    qualification_cargo.initialize(rust)
    (rust / "src/main.rs").write_text(RUST_DRIVER)
    run(out, "rust-build", ["cargo", "build", "--locked", "--offline", "--manifest-path", rust / "Cargo.toml",
                            "--target-dir", out / "target"])
    binaries = list((out / "target/debug").iterdir())
    executables = [path for path in binaries if path.is_file() and path.stat().st_mode & 0o111]
    require(len(executables) == 1, f"expected one Rust driver: {executables}")

    answers = {}
    for label, binary in (("cpp", out / "cpp-driver"), ("rust", executables[0])):
        done = subprocess.run([str(binary)], input=text, capture_output=True, encoding="utf-8", timeout=900)
        (out / f"{label}-run.exit").write_text(f"{done.returncode}\n")
        (out / f"{label}-run.log").write_text(done.stderr)
        require(done.returncode == 0, f"{label} driver exit {done.returncode}")
        answers[label] = done.stdout.split("\n")[:-1]
        require(len(answers[label]) == len(documents), f"{label}: {len(answers[label])} answers")
    for document, valid, cpp, other in zip(documents, verdicts, answers["cpp"], answers["rust"], strict=True):
        for label, answer in (("cpp", cpp), ("rust", other)):
            require((answer != "REJECTED") == valid, f"{label} verdict differs from the reference: {document}")
            if valid:
                require(json.loads(answer) == document, f"{label} changed the value: {document}")
    print(f"wire parity: C++ and Rust agree on {len(documents)} documents, {sum(verdicts)} accepted", flush=True)


def matrix(out, compiler, flavor, synthetic, reference, authentic):
    out.mkdir()
    run(out, "version", [compiler, "--version"])
    flags = [*smoke.CPP_STRICT, "-O1", "-pthread", *common.SANITIZERS[flavor]]
    if flavor != "strict":
        flags += ["-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie"]

    def check(label, headers, source, arguments, marker, define=None):
        binary = out / label
        run(out, f"{label}-compile", [compiler, *flags, *([define] if define else []), "-I", headers,
                                       CONSUMERS / source, "-o", binary])
        output = run(out, f"{label}-run", [binary, *arguments])
        require(output.strip() == marker, f"{out}/{label}: unexpected output: {output}")

    strings = FIXTURES / "string"
    check("synthetic", synthetic, "unicode31_consumer.cpp",
          [strings / "task066-unicode31-nd.tsv", strings / "task066-corpus.tsv", reference],
          smoke.CPP_UNICODE31_MARKER)
    for (release, message), headers in authentic.items():
        tag = f"002.{release[-1]}.0"
        check(f"uci{release}-{message}", headers, "authentic_unicode31_consumer.cpp", [tag],
              f"CPP_OMS_016_AUTHENTIC uci={tag} message={message} documents=3 rejections=6 recovery=6",
              SAMPLES[message])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("cli", "baseline", "uci-2-5", "uci-2-6", "ucd", "scratch"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    for name, value in vars(args).items():
        if name != "jobs":
            setattr(args, name, value.resolve())
    args.scratch.mkdir()
    roots = {"2.5": args.uci_2_5, "2.6": args.uci_2_6}
    identity = {"cli": digest(args.cli), "baseline_cli": digest(args.baseline), "ucd": digest(args.ucd)}
    identity["head"] = run(args.scratch, "head", ["git", "rev-parse", "HEAD"]).strip()
    identity["tree"] = run(args.scratch, "tree", ["git", "rev-parse", "HEAD^{tree}"]).strip()
    identity["status"] = run(args.scratch, "status", ["git", "status", "--porcelain"])
    inventories = {}
    for release, root in roots.items():
        marks = root.with_name(f"UCI_SecurityMarkings_v2_{release[-1]}_0.xsd")
        for path, pin in ((root, sweep.PINS[release]), (marks, common.MARKINGS[release])):
            require(digest(path) == pin, f"not a pinned schema: {path}")
            identity[path.name] = pin
        inventories[release] = audit(root, marks)
        print(f"UCI {release} audit: 3 profiles, {len(inventories[release]['sites'])} member sites", flush=True)
    (args.scratch / "identity.json").write_text(json.dumps(identity, indent=2) + "\n")
    (args.scratch / "unicode31-inventory.json").write_text(json.dumps(inventories, indent=1) + "\n")
    run(args.scratch, "authority", [sys.executable, "-I", ROOT / "scripts/verify-task066-unicode-authority.py", args.ucd],
        marker="TASK066 UNICODE 3.1 AUTHORITY: PASSED (248 code points, 21 ranges)")
    reference = args.scratch / "reference.tsv"
    run(args.scratch, "oracle", [sys.executable, "-I", ROOT / smoke.CPP_UNICODE31_ORACLE, reference, "--ucd", args.ucd],
        marker=smoke.CPP_UNICODE31_ORACLE_MARKER)

    def fixtures(pool):
        """Every fixture with a codec on both CLIs: identical bytes and verdicts."""
        jobs = []
        for schema in sorted(FIXTURES.glob("cpp-codec/**/*.xsd")) + sorted(FIXTURES.glob("service-generate/*.xsd")):
            contract = schema.with_name("service.yaml") if "cpp-codec" in schema.parts else schema.with_suffix(".yaml")
            if contract.is_file():
                jobs.append(pool.submit(compare_fixture, schema, contract))
        results = Counter(job.result() for job in jobs)
        require(results["newly-generated"] == 2, f"fixture delta: {results}")
        print(f"fixture codec comparison: {dict(sorted(results.items()))}", flush=True)

    def compare_fixture(schema, contract):
        label = f"fixture-{schema.parent.name}-{schema.stem}"
        out = args.scratch / label
        out.mkdir()
        results = []
        for side, tool in (("before", args.baseline), ("after", args.cli)):
            target = out / side
            command = [str(part) for part in (tool, "service-generate", "--schema", schema, "--contract", contract,
                       "--language", "cpp", "--world", "closed-schema", "--with-codec", "--output", target)]
            done = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=900)
            require(done.returncode in (0, 1), f"{label}: exit {done.returncode}")
            results.append((done.returncode, common.files(target) if target.is_dir() else None))
        before, after = results
        if before[0] == 0:
            require(before == after, f"{label}: previously generated output changed")
            return "identical"
        if after[0] == 0:
            require(schema.stem in ("codec-unicode31", "unicode31"), f"{label}: unexpected new codec")
            return "newly-generated"
        return "still-rejected"

    def readiness():
        workers = 8
        run(args.scratch, "readiness", [sys.executable, "-I", ROOT / "scripts/check-cpp-oms-006-codec-sweep.py",
            "--cli", args.cli, "--baseline", args.baseline, "--uci-2-5", roots["2.5"], "--uci-2-6", roots["2.6"],
            "--scratch", args.scratch / "sweep", "--workers", workers, "--require-no-loss"],
            marker="CPP_OMS_006_SWEEP_COMPLETE")
        compare_readiness(args.scratch, workers)

    def authentic_headers(release, message, newly_ready):
        label = f"uci{release}-{message}"
        contract = args.scratch / f"{label}.yaml"
        sweep.contract(contract, release, message)
        return generate(args.scratch / label, args.cli, args.baseline, roots[release], contract, newly_ready)

    def compile_header(release, message, compiler, headers):
        out = args.scratch / f"uci{release}-{message}"
        source = out / f"{compiler}.cpp"
        source.write_text('#include "service_codec.hpp"\n')
        run(out, f"{compiler}-header", [compiler, *smoke.CPP_STRICT, "-c", "-I", headers, source,
                                        "-o", out / f"{compiler}.o"])

    readiness()
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        schema = FIXTURES / f"{smoke.CPP_UNICODE31_FIXTURE}.xsd"
        synthetic = generate(args.scratch / "synthetic", args.cli, args.baseline, schema,
                             schema.with_name("service.yaml"), True)
        gained = {(release, message): pool.submit(authentic_headers, release, message, True)
                  for release in roots for message in sorted(GAINS)}
        previous = [pool.submit(authentic_headers, release, message, False)
                    for release in roots for message in UNCHANGED]
        headers = {key: job.result() for key, job in gained.items()}
        for job in previous:
            job.result()
        print(f"byte-identical previously READY authentic services: {len(previous)}", flush=True)
        fixtures(pool)
        wire_parity(args.scratch / "wire-parity", args.cli, reference)
        # Every newly READY message must generate and compile, not only report READY.
        for job in [pool.submit(compile_header, *key, compiler, headers[key])
                    for key in headers for compiler in ("g++", "clang++")]:
            job.result()
        print(f"compiled {len(headers)} newly READY codecs with g++ and clang++", flush=True)
        selected = {key: value for key, value in headers.items() if key[1] in SAMPLES}
        for cell in [pool.submit(matrix, args.scratch / f"{name}-{flavor}", compiler, flavor, synthetic,
                                 reference, selected)
                     for name, compiler in (("gcc", "g++"), ("clang", "clang++")) for flavor in common.SANITIZERS]:
            cell.result()
    exits = [path.read_text().strip() for path in args.scratch.rglob("*.exit") if path.name != "base-codec.exit"]
    require(set(exits) == {"0"}, "a required command did not exit 0")
    print(f"CPP_OMS_016_QUALIFICATION_COMPLETE commands={len(exits)}", flush=True)


if __name__ == "__main__":
    main()
