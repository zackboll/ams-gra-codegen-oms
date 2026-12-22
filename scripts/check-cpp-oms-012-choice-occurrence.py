#!/usr/bin/env python3
"""Extended offline C++ Choice occurrence qualification; no broker or downloads."""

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


# Use the same pin, subprocess, deterministic generation and sanitizer helpers
# as the previous C++ codec campaign, with separate admission and test cases.
common = load("cpp_float32", "check-cpp-oms-010-float32.py")
sweep = common.sweep_module()
run, require = common.run, common.require
ROOT, CONSUMERS, FIXTURES = common.ROOT, common.CONSUMERS, common.FIXTURES
SAMPLES = {"NavigationCapability": ("-DCHOICE_BOUNDED", 6), "ServiceConfigurationParams": (None, 5)}
CONTROLS = {
    "required-choice": ("service-generate/codec-ada-choice", "shapes_consumer.cpp", "-DSHAPE_CHOICE",
                        smoke.cpp_shape_marker("CHOICE", 36, 13)),
    "hex": (smoke.CPP_HEX_FIXTURE, "constrained_hex_consumer.cpp", None, smoke.CPP_HEX_MARKER),
    "bounded-ascii": (smoke.CPP_BOUNDED_ASCII_FIXTURE, "bounded_ascii_consumer.cpp", None,
                      smoke.CPP_BOUNDED_ASCII_MARKER),
    "structured-ascii": (smoke.CPP_STRUCTURED_ASCII_FIXTURE, "structured_ascii_consumer.cpp", None,
                         smoke.CPP_STRUCTURED_ASCII_MARKER),
    "float32": (smoke.CPP_FLOAT32_FIXTURE, "float32_consumer.cpp", None, smoke.CPP_FLOAT32_MARKER),
    "float64": (smoke.CPP_FLOAT64_FIXTURE, "float64_consumer.cpp", None, smoke.CPP_FLOAT64_MARKERS["edge"]),
}


def audit(root, markings):
    xs = sweep.XS
    occurrences, groups, non_single = Counter(), Counter(), []
    for source in (root, markings):
        tree = ET.parse(source).getroot()
        parents = {child: node for node in tree.iter() for child in node}
        for choice in tree.iter(xs + "choice"):
            group = (choice.get("minOccurs", "1"), choice.get("maxOccurs", "1"))
            groups["..".join(group)] += 1
            require(group == ("1", "1"), f"{source}: unexpected Choice compositor occurrence")
            owner = parents[choice]
            while owner.tag != xs + "complexType":
                owner = parents[owner]
            for field in choice:
                if field.tag == xs + "annotation":
                    continue
                require(field.tag == xs + "element", f"{source}: unexpected Choice particle: {field.tag}")
                bounds = (field.get("minOccurs", "1"), field.get("maxOccurs", "1"))
                occurrences["..".join(bounds)] += 1
                if bounds != ("1", "1"):
                    non_single.append({"schema": source.name, "owner": owner.get("name"),
                                       "alternative": field.get("name"), "type": field.get("type"),
                                       "min": bounds[0], "max": bounds[1]})
    return {"compositors": dict(groups), "alternatives": dict(occurrences), "non_single": non_single}


def generate(out, cli, baseline, schema, contract, *, newly_ready=False):
    out.mkdir()
    options = ["--schema", schema, "--contract", contract, "--language", "cpp", "--world", "closed-schema"]
    variants = [
        ("baseline", baseline, not newly_ready, 0), ("plain", cli, False, 0),
        ("codec", cli, True, 0), ("repeat", cli, True, 0),
    ]
    if newly_ready:
        variants.append(("rejected", baseline, True, 1))
    for label, tool, codec, expected in variants:
        run(out, label, [tool, "service-generate", *options, "--output", out / label,
                         *(["--with-codec"] if codec else [])], expected=expected)
    if newly_ready:
        require(not (out / "rejected").exists() and "required single Choice alternatives" in
                (out / "rejected.log").read_text(), f"{out}: baseline did not reject atomically at Choice")
    base, plain, codec, repeat = (common.files(out / label) for label in ("baseline", "plain", "codec", "repeat"))
    model_api = {name: content for name, content in codec.items() if name != "service_codec.hpp"}
    require(codec.keys() == common.FILES and codec == repeat, f"{out}: artifacts or determinism")
    require(plain == model_api and base == (model_api if newly_ready else codec), f"{out}: baseline/model/API parity")
    return out / "codec"


def compare_sweep(scratch, workers):
    reports = scratch / "sweep"
    result = {}
    ledger = []
    for release, model_size, size, choice_count in (("2.5", 676, 722, 164), ("2.6", 679, 725, 151)):
        before, after = (json.loads((reports / f"{label}-{release}.json").read_text())
                         for label in ("before", "after"))

        def rejected_projections(label, rows):
            return {item["request"]["id"]: item["stderr"].strip() for path in
                    (reports / f"{label}-{release}-w{worker}" / "stdout.json" for worker in range(workers))
                    for item in json.loads(path.read_text())["results"]
                    if not rows[item["request"]["id"]]["contract_valid"]}

        rejected = rejected_projections("after", after)
        require(rejected == rejected_projections("before", before), f"{release}: model projection diagnostics changed")
        _, model, old_ready = sweep.totals(before)
        _, new_model, new_ready = sweep.totals(after)
        require((len(before), len(model), len(old_ready), len(new_ready)) == (size, model_size, 431, 545),
                f"{release}: unexpected release totals")
        require(len(rejected) == size - model_size and all(rejected.values()), f"{release}: missing model blockers")
        require(before.keys() == after.keys() and model == new_model and set(old_ready) <= set(new_ready),
                f"{release}: selection or readiness loss")
        choices = {name for name, row in before.items() if sweep.classify(row["blocker"]) ==
                   "optional/repeated Choice alternative"}
        require(len(choices) == choice_count, f"{release}: unexpected baseline Choice count")
        newly = set(new_ready) - set(old_ready)
        require(newly <= choices and SAMPLES.keys() <= newly, f"{release}: unrelated admission")
        for name, previous in sorted(before.items()):
            current = after[name]
            require(all(previous[k] == current[k] for k in ("contract_valid", "closure", "model")),
                    f"{release}/{name}: model changed")
            if name not in choices:
                require(previous["blocker"] == current["blocker"], f"{release}/{name}: unrelated blocker changed")
            if previous["renderable"]:
                p, pt = map(int, previous["renderable"].split("/"))
                c, ct = map(int, current["renderable"].split("/"))
                require(p <= c and pt == ct, f"{release}/{name}: declaration readiness loss")
            if name in newly:
                ledger.append((release, name, "newly READY", previous["blocker"]))
            elif name in rejected:
                ledger.append((release, name, "model projection blocked", rejected[name]))
            elif name not in new_ready:
                require(current["blocker"], f"{release}/{name}: no codec blocker")
                ledger.append((release, name, "codec blocked", current["blocker"]))
        result[release] = {
            "newly_ready": {name: before[name]["blocker"] for name in sorted(newly)},
            "remaining_first_codec_blocker": {name: after[name]["blocker"] for name in sorted(model)
                                              if name not in new_ready},
        }
    (scratch / "readiness-delta.json").write_text(json.dumps(result, indent=2) + "\n")
    with (scratch / "readiness.tsv").open("w", newline="") as file:
        writer = csv.writer(file, delimiter="\t", lineterminator="\n")
        writer.writerow(("uci", "message", "status", "first blocker (before for newly READY; after otherwise)"))
        writer.writerows(ledger)


def matrix(out, compiler, flavor, synthetic, authentic, controls, f32, f64):
    out.mkdir()
    version = run(out, "version", [compiler, "--version"]).splitlines()[0]
    flags = [*smoke.CPP_STRICT, "-O1", "-pthread", *common.SANITIZERS[flavor]]
    if flavor != "strict":
        flags += ["-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie"]

    def build(label, include, source, define=None):
        binary = out / label
        run(out, f"{label}-compile", [compiler, *flags, *([define] if define else []), "-I", include,
                                      CONSUMERS / source, "-o", binary])
        return binary

    binary = build("synthetic", synthetic, "choice_occurrence_consumer.cpp")
    run(out, "synthetic-run", [binary], marker=smoke.CPP_CHOICE_OCCURRENCE_MARKER)
    for (release, message), headers in authentic.items():
        label = f"uci{release}-{message}"
        define, rejects = SAMPLES[message]
        binary = build(label, headers, "authentic_choice_occurrence_consumer.cpp", define)
        tag = f"002.{release[-1]}.0"
        run(out, f"{label}-run", [binary, tag], marker=f"CPP_OMS_012_AUTHENTIC uci={tag} message={message} "
            f"documents=2 rejections={rejects} recovery={rejects}")
    for label, (_, source, define, marker) in CONTROLS.items():
        binary = build(label, controls[label], source, define)
        run(out, f"{label}-run", [binary], marker=marker)
        if label == "float32":
            run(out, "float32-decode", [binary, "decode", f32 / "decode.tsv"],
                marker="CPP_OMS_010_DECODE rows=16968 overflow=6")
            run(out, "float32-encode", [binary, "encode", f32 / "encode.tsv"],
                marker="CPP_OMS_010_ENCODE rows=10758 overflow=0")
        if label == "float64":
            run(out, "float64-decode", [binary, "decode", f64 / "conversions.tsv"],
                marker="CPP_OMS_004_DECODE rows=27167 finite=27162 overflow=5 mismatches=0")
            tokens = out / "tokens.tsv"
            run(out, "float64-encode", [binary, "encode", f64 / "encoding.tsv", tokens],
                marker="CPP_OMS_004_ENCODE rows=20474 roundtrip_mismatches=0")
            run(out, "float64-oracle", [sys.executable, "-I", CONSUMERS / "float64_oracle.py", "check-encoding", tokens],
                marker="CPP_OMS_004_ORACLE_ENCODING rows=20474 mismatches=0")
    print(f"{out.name}: {version}; 11 compiles, 15 native runs and 1 Float64 oracle run exited 0", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("cli", "baseline", "uci-2-5", "uci-2-6", "scratch"):
        parser.add_argument(f"--{option}", type=lambda value: Path(value).resolve(), required=True)
    args = parser.parse_args()
    args.scratch.mkdir(parents=True)
    roots = {"2.5": args.uci_2_5, "2.6": args.uci_2_6}
    inventories = {}
    for release, root in roots.items():
        marks = root.with_name(f"UCI_SecurityMarkings_v2_{release[-1]}_0.xsd")
        for path, pin in ((root, sweep.PINS[release]), (marks, common.MARKINGS[release])):
            require(hashlib.sha256(path.read_bytes()).hexdigest() == pin, f"not a pinned schema: {path}")
        inventories[release] = audit(root, marks)
    (args.scratch / "choice-inventory.json").write_text(json.dumps(inventories, indent=2) + "\n")

    def fixture(tag, stem, *, newly_ready=False):
        xsd = FIXTURES / f"{stem}.xsd"
        contract = xsd.with_name("service.yaml") if stem.startswith("cpp-codec/") else xsd.with_suffix(".yaml")
        return generate(args.scratch / tag, args.cli, args.baseline, xsd, contract, newly_ready=newly_ready)

    def readiness():
        workers = 4
        run(args.scratch, "readiness", [sys.executable, "-I", ROOT / "scripts/check-cpp-oms-006-codec-sweep.py",
            "--cli", args.cli, "--baseline", args.baseline, "--uci-2-5", roots["2.5"], "--uci-2-6", roots["2.6"],
            "--scratch", args.scratch / "sweep", "--workers", workers, "--require-no-loss"],
            marker="CPP_OMS_006_SWEEP_COMPLETE")
        compare_sweep(args.scratch, workers)

    def authentic_headers(release, message):
        name = f"uci{release}-{message}"
        contract = args.scratch / f"{name}.yaml"
        sweep.contract(contract, release, message)
        return generate(args.scratch / name, args.cli, args.baseline, roots[release], contract,
                        newly_ready=message in SAMPLES)

    with ThreadPoolExecutor(max_workers=5) as pool:
        sweep_job = pool.submit(readiness)
        synthetic = pool.submit(fixture, "synthetic", smoke.CPP_CHOICE_OCCURRENCE_FIXTURE, newly_ready=True)
        authentic = {(release, message): pool.submit(authentic_headers, release, message)
                     for release in roots for message in (*SAMPLES, "PositionReport", "FileMetadata")}
        controls = {label: pool.submit(fixture, f"control-{label}", spec[0]) for label, spec in CONTROLS.items()}
        f32, f64 = (args.scratch / name for name in ("float32-corpus", "float64-corpus"))
        oracle32 = pool.submit(run, args.scratch, "float32-corpus", [sys.executable, "-I", CONSUMERS / "float32_oracle.py", f32],
                               marker="CPP_OMS_010_ORACLE decode=16968 encode=10758 overflow=6")
        oracle64 = pool.submit(run, args.scratch, "float64-corpus", [sys.executable, "-I", CONSUMERS / "float64_oracle.py", "corpus", f64])
        selected = {key: job.result() for key, job in authentic.items() if key[1] in SAMPLES}
        for job in (*authentic.values(), oracle32, oracle64):
            job.result()
        headers = {name: job.result() for name, job in controls.items()}
        cells = [pool.submit(matrix, args.scratch / f"{name}-{flavor}", compiler, flavor, synthetic.result(),
                             selected, headers, f32, f64 / "full")
                 for name, compiler in (("gcc", "g++"), ("clang", "clang++")) for flavor in common.SANITIZERS]
        for cell in cells:
            cell.result()
        sweep_job.result()
    print("CPP_OMS_012_QUALIFICATION_COMPLETE", flush=True)


if __name__ == "__main__":
    main()