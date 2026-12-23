#!/usr/bin/env python3
"""Offline polymorphic (`$type`) qualification: both pinned UCI releases, two release CLIs."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import pr_smoke as smoke


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


time = load("cpp_time", "check-cpp-oms-013-time-zulu.py")
common, sweep = time.common, time.sweep
run, require = common.run, common.require
ROOT, CONSUMERS, FIXTURES = common.ROOT, common.CONSUMERS, common.FIXTURES
SAMPLES = {"SystemMetadata": None, "SubsystemStatus": "-DPOLY_SUBSYSTEM", "OpZone": "-DPOLY_OPZONE"}
TIME_CONTROLS = tuple(time.SAMPLES)
PARITY_ONLY = ("PositionReport", "FileMetadata")
CONTROLS = {
    **time.CONTROLS,
    "time-zulu": (smoke.CPP_TIME_ZULU_FIXTURE, "time_zulu_consumer.cpp", None, smoke.CPP_TIME_ZULU_MARKER),
}


def audit(root, markings):
    """Read the raw XSD independently of the generator."""
    xs = sweep.XS
    types = {}
    for path in (root, markings):
        schema = ET.parse(path).getroot()
        for node in schema.iter():
            require(all(node.get(key) is None for key in ("block", "final", "substitutionGroup",
                                                          "blockDefault", "finalDefault")),
                    f"{path}: unexpected substitution control")
        types.update({node.get("name"): node for node in schema.findall(xs + "complexType")})

    def base(name):
        require(types[name].find(f"{xs}complexContent/{xs}restriction") is None, f"{name}: complex restriction")
        extension = types[name].find(f"{xs}complexContent/{xs}extension")
        return None if extension is None else extension.get("base").split(":")[-1]

    def ancestors(name):
        while base(name) in types:
            name = base(name)
            yield name

    abstract = [name for name, node in types.items() if node.get("abstract") == "true"]
    lineage = {name: set(ancestors(name)) for name in types if name not in abstract}
    references = Counter((field.get("type") or "").split(":")[-1]
                         for node in types.values() for field in node.iter(xs + "element"))
    targets = {name: {"references": references[name],
                      "concrete": [other for other, up in lineage.items() if name in up]}
               for name in abstract if references[name]}
    inhabited = [row for row in targets.values() if row["concrete"]]
    concrete_bases = {base(name) for name in types if base(name)} - set(abstract)
    summary = {"complex_types": len(types), "abstract": len(abstract), "value_targets": len(targets),
               "inhabited": len(inhabited), "uninhabited": len(targets) - len(inhabited),
               "not_used_as_value": len(abstract) - len(targets),
               "alternatives": sum(len(row["concrete"]) for row in inhabited),
               "largest_sum": max(len(row["concrete"]) for row in inhabited),
               "concrete_types_with_derivations_used_as_values": sum(1 for name in concrete_bases if references[name])}
    return {"summary": summary, "targets": targets}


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
    require("service_codec.hpp" in codec and codec == repeat, f"{out}: codec missing or nondeterministic")
    require(base == plain == model_api, f"{out}: model/API parity")
    if newly_ready:
        require(not (out / "base-codec").exists() and '"$type" discriminator' in (out / "base-codec.log").read_text(),
                f"{out}: baseline did not reject atomically at the discriminator")
    else:
        require(common.files(out / "base-codec") == codec, f"{out}: non-polymorphic codec changed")
    return out / "codec"


def compare_readiness(out, workers):
    reports = out / "sweep"
    summary = {}
    with (out / "readiness.tsv").open("w", newline="") as file:
        ledger = csv.writer(file, delimiter="\t", lineterminator="\n")
        ledger.writerow(("uci", "message", "model", "codec before", "codec after",
                         "first blocker before", "first blocker after"))
        for release, count, model_count, old_count, new_count in (("2.5", 722, 676, 571, 643),
                                                                  ("2.6", 725, 679, 574, 646)):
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
            polymorphic = {name for name, row in before.items() if sweep.classify(row["blocker"]) == "abstract $type"}
            gains = set(new_ready) - set(old_ready)
            require(len(polymorphic) == 84 and SAMPLES.keys() <= gains <= polymorphic,
                    f"{release}: unrelated readiness delta")
            for name, previous in sorted(before.items()):
                current = after[name]
                require(all(previous[k] == current[k] for k in ("contract_valid", "closure", "model")),
                        f"{release}/{name}: model delta")
                if name not in polymorphic:
                    require(previous["blocker"] == current["blocker"], f"{release}/{name}: unrelated blocker delta")
                elif name not in gains:
                    require(current["blocker"] and current["blocker"] != previous["blocker"],
                            f"{release}/{name}: missing next blocker")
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
                                "polymorphic_first_with_next_blocker": sorted(polymorphic - gains),
                                "remaining_first_codec_blockers": dict(sorted(remaining.items())),
                                "model_projection_blocked": len(rejected)}
            print(f"UCI {release}: codec {len(old_ready)} -> {len(new_ready)}/{count}; newly READY {len(gains)}, "
                  f"next blocker {len(polymorphic - gains)}; {dict(sorted(remaining.items()))}", flush=True)
    (out / "readiness-summary.json").write_text(json.dumps(summary, indent=2) + "\n")


def matrix(out, compiler, flavor, synthetic, authentic, timed, controls, f32, f64):
    out.mkdir()
    version = run(out, "version", [compiler, "--version"]).splitlines()[0]
    flags = [*smoke.CPP_STRICT, "-O1", "-pthread", *common.SANITIZERS[flavor]]
    if flavor != "strict":
        flags += ["-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie"]
    compiles, runs = [], []

    def build(label, headers, source, define=None):
        binary = out / label
        run(out, f"{label}-compile", [compiler, *flags, *([define] if define else []), "-I", headers,
                                       CONSUMERS / source, "-o", binary])
        compiles.append(label)
        return binary

    def execute(label, command, marker):
        run(out, label, command, marker=marker)
        runs.append(label)

    binary = build("synthetic", synthetic, "polymorphic_consumer.cpp")
    execute("synthetic-run", [binary], smoke.CPP_POLYMORPHIC_MARKER)
    for (release, message), headers in authentic.items():
        label = f"uci{release}-{message}"
        binary = build(label, headers, "authentic_polymorphic_consumer.cpp", SAMPLES[message])
        tag = f"002.{release[-1]}.0"
        execute(f"{label}-run", [binary, tag], f"CPP_OMS_014_AUTHENTIC uci={tag} message={message} "
                "documents=2 rejections=8 recovery=8")
    for (release, message), headers in timed.items():
        label = f"uci{release}-{message}"
        binary = build(label, headers, "authentic_time_zulu_consumer.cpp", time.SAMPLES[message])
        tag = f"002.{release[-1]}.0"
        execute(f"{label}-run", [binary, tag], f"CPP_OMS_013_AUTHENTIC uci={tag} message={message} "
                "documents=2 rejections=8 recovery=8")
    for label, (_, source, define, marker) in CONTROLS.items():
        binary = build(label, controls[label], source, define)
        execute(f"{label}-run", [binary], marker)
        if label == "float32":
            execute("float32-decode", [binary, "decode", f32 / "decode.tsv"], "CPP_OMS_010_DECODE rows=16968 overflow=6")
            execute("float32-encode", [binary, "encode", f32 / "encode.tsv"], "CPP_OMS_010_ENCODE rows=10758 overflow=0")
        if label == "float64":
            execute("float64-decode", [binary, "decode", f64 / "conversions.tsv"],
                    "CPP_OMS_004_DECODE rows=27167 finite=27162 overflow=5 mismatches=0")
            tokens = out / "tokens.tsv"
            execute("float64-encode", [binary, "encode", f64 / "encoding.tsv", tokens],
                    "CPP_OMS_004_ENCODE rows=20474 roundtrip_mismatches=0")
            execute("float64-oracle", [sys.executable, "-I", CONSUMERS / "float64_oracle.py", "check-encoding", tokens],
                    "CPP_OMS_004_ORACLE_ENCODING rows=20474 mismatches=0")
    print(f"{out.name}: {version}; {len(compiles)} compiles and {len(runs)} runs exited 0", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("cli", "baseline", "uci-2-5", "uci-2-6", "scratch"):
        parser.add_argument(f"--{option}", type=lambda value: Path(value).resolve(), required=True)
    args = parser.parse_args()
    args.scratch.mkdir(parents=True)
    roots = {"2.5": args.uci_2_5, "2.6": args.uci_2_6}
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    inventories, identity = {}, {"cli": digest(args.cli), "baseline_cli": digest(args.baseline)}
    identity["head"] = run(args.scratch, "head", ["git", "rev-parse", "HEAD"]).strip()
    identity["tree"] = run(args.scratch, "tree", ["git", "rev-parse", "HEAD^{tree}"]).strip()
    identity["status"] = run(args.scratch, "status", ["git", "status", "--porcelain"])
    for release, root in roots.items():
        marks = root.with_name(f"UCI_SecurityMarkings_v2_{release[-1]}_0.xsd")
        for path, pin in ((root, sweep.PINS[release]), (marks, common.MARKINGS[release])):
            require(digest(path) == pin, f"not a pinned schema: {path}")
            identity[path.name] = pin
        inventories[release] = audit(root, marks)
        print(f"UCI {release} audit: {inventories[release]['summary']}", flush=True)
    (args.scratch / "identity.json").write_text(json.dumps(identity, indent=2) + "\n")
    (args.scratch / "polymorphic-inventory.json").write_text(json.dumps(inventories, indent=1) + "\n")

    def fixture(label, stem, newly_ready=False):
        schema = FIXTURES / f"{stem}.xsd"
        contract = schema.with_name("service.yaml") if stem.startswith("cpp-codec/") else schema.with_suffix(".yaml")
        return generate(args.scratch / label, args.cli, args.baseline, schema, contract, newly_ready)

    def readiness():
        workers = 4
        run(args.scratch, "readiness", [sys.executable, "-I", ROOT / "scripts/check-cpp-oms-006-codec-sweep.py",
            "--cli", args.cli, "--baseline", args.baseline, "--uci-2-5", roots["2.5"], "--uci-2-6", roots["2.6"],
            "--scratch", args.scratch / "sweep", "--workers", workers, "--require-no-loss"],
            marker="CPP_OMS_006_SWEEP_COMPLETE")
        compare_readiness(args.scratch, workers)

    def authentic_headers(release, message):
        label = f"uci{release}-{message}"
        contract = args.scratch / f"{label}.yaml"
        sweep.contract(contract, release, message)
        return generate(args.scratch / label, args.cli, args.baseline, roots[release], contract, message in SAMPLES)

    with ThreadPoolExecutor(max_workers=6) as pool:
        sweep_job = pool.submit(readiness)
        synthetic = pool.submit(fixture, "synthetic", smoke.CPP_POLYMORPHIC_FIXTURE, True)
        authentic = {(release, message): pool.submit(authentic_headers, release, message)
                     for release in roots for message in (*SAMPLES, *TIME_CONTROLS, *PARITY_ONLY)}
        controls = {label: pool.submit(fixture, f"control-{label}", spec[0]) for label, spec in CONTROLS.items()}
        f32, f64 = (args.scratch / name for name in ("float32-corpus", "float64-corpus"))
        oracle32 = pool.submit(run, args.scratch, "float32-corpus", [sys.executable, "-I", CONSUMERS / "float32_oracle.py", f32],
                               marker="CPP_OMS_010_ORACLE decode=16968 encode=10758 overflow=6")
        oracle64 = pool.submit(run, args.scratch, "float64-corpus", [sys.executable, "-I", CONSUMERS / "float64_oracle.py", "corpus", f64])
        for job in (*authentic.values(), oracle32, oracle64):
            job.result()
        selected = {key: job.result() for key, job in authentic.items() if key[1] in SAMPLES}
        timed = {key: job.result() for key, job in authentic.items() if key[1] in TIME_CONTROLS}
        headers = {name: job.result() for name, job in controls.items()}
        cells = [pool.submit(matrix, args.scratch / f"{name}-{flavor}", compiler, flavor, synthetic.result(),
                             selected, timed, headers, f32, f64 / "full")
                 for name, compiler in (("gcc", "g++"), ("clang", "clang++")) for flavor in common.SANITIZERS]
        for cell in cells:
            cell.result()
        sweep_job.result()
    exits = [path.read_text().strip() for path in args.scratch.rglob("*.exit") if "base-codec" not in path.name]
    require(set(exits) == {"0"}, "a required command did not exit 0")
    print(f"CPP_OMS_014_QUALIFICATION_COMPLETE commands={len(exits)}", flush=True)


if __name__ == "__main__":
    main()
