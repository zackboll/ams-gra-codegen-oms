#!/usr/bin/env python3
"""Offline named Time qualification using both pinned UCI schemas and two release CLIs."""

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


def load_choice_campaign():
    spec = importlib.util.spec_from_file_location("cpp_choice", Path(__file__).with_name(
        "check-cpp-oms-012-choice-occurrence.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


choice = load_choice_campaign()
common, sweep = choice.common, choice.sweep
run, require = common.run, common.require
ROOT, CONSUMERS, FIXTURES = common.ROOT, common.CONSUMERS, common.FIXTURES
SAMPLES = {"DLZ": None, "DLZ_RequestStatus": "-DDLZ_STATUS"}
CONTROLS = {
    **choice.CONTROLS,
    "choice-occurrence": (smoke.CPP_CHOICE_OCCURRENCE_FIXTURE, "choice_occurrence_consumer.cpp", None,
                          smoke.CPP_CHOICE_OCCURRENCE_MARKER),
    "temporal": ("service-generate/codec-ada-repeated-temporal", "shapes_consumer.cpp", "-DSHAPE_TEMPORAL",
                 smoke.cpp_shape_marker("TEMPORAL", 15, 6)),
}


def audit(root, markings):
    """Read the raw XSD independently of the generator; record declarations and member sites."""
    xs = sweep.XS
    schemas = [(path.name, ET.parse(path).getroot()) for path in (root, markings)]
    restrictions = {node.get("name"): node.find(xs + "restriction")
                    for _, schema in schemas for node in schema.findall(xs + "simpleType")}
    effective = {"xs:time": []}
    while True:
        derived = {f"uci:{name}": [*effective[rule.get("base")],
                                   *[(facet.tag.removeprefix(xs), facet.get("value"))
                                     for facet in rule if facet.tag != xs + "annotation"]]
                   for name, rule in restrictions.items()
                   if rule is not None and rule.get("base") in effective and f"uci:{name}" not in effective}
        if not derived:
            break
        effective.update(derived)
    require(effective == {"xs:time": [], "uci:TimeType": [("pattern", ".+Z")]},
            f"{root}: unexpected named Time inventory: {effective}")
    sites = []
    for schema_name, schema in schemas:
        for owner in schema:
            choice_fields = {child for group in owner.iter(xs + "choice") for child in group}
            for field in owner.iter():
                if field.tag not in {xs + "element", xs + "attribute"}:
                    continue
                require(not any(node.get("base") in effective for node in field.iter(xs + "restriction")),
                        f"{root}: unexpected inline Time restriction")
                if field.get("type") in effective:
                    sites.append([schema_name, owner.get("name"), field.get("name"), field.get("type"),
                                  field.get("minOccurs", "1"), field.get("maxOccurs", "1"),
                                  field.get("nillable", "false"), field in choice_fields])
    counts = Counter(tuple(site[3:]) for site in sites)
    require(counts == {("uci:TimeType", "1", "1", "false", True): 2,
                       ("uci:TimeType", "1", "1", "false", False): 5,
                       ("uci:TimeType", "0", "1", "false", False): 5}, f"{root}: Time sites {counts}")
    return {"declarations": {"TimeType": {"base": restrictions["TimeType"].get("base"),
                                         "effective_facets": effective["uci:TimeType"]}}, "sites": sites}


def generate(out, cli, baseline, schema, contract, newly_ready):
    out.mkdir()
    options = ["--schema", schema, "--contract", contract, "--language", "cpp", "--world", "closed-schema"]
    for label, tool, with_codec in (("base", baseline, not newly_ready), ("plain", cli, False),
                                    ("codec", cli, True), ("repeat", cli, True)):
        run(out, label, [tool, "service-generate", *options, "--output", out / label,
                         *(["--with-codec"] if with_codec else [])])
    if newly_ready:
        rejected = out / "rejected"
        run(out, "rejected", [baseline, "service-generate", *options, "--with-codec", "--output", rejected], expected=1)
        require(not rejected.exists() and "named Time has no C++ codec mapping" in (out / "rejected.log").read_text(),
                f"{out}: baseline did not reject Time atomically")
    base, plain, codec, repeat = (common.files(out / label) for label in ("base", "plain", "codec", "repeat"))
    model_api = {name: content for name, content in codec.items() if name != "service_codec.hpp"}
    require(codec.keys() == common.FILES and codec == repeat, f"{out}: generated files or determinism")
    require(plain == model_api and base == (model_api if newly_ready else codec), f"{out}: baseline parity")
    return out / "codec"


def compare_readiness(out, workers):
    reports = out / "sweep"
    with (out / "readiness.tsv").open("w", newline="") as file:
        ledger = csv.writer(file, delimiter="\t", lineterminator="\n")
        ledger.writerow(("uci", "message", "model", "codec before", "codec after", "first blocker before", "first blocker after"))
        for release, count, model_count, time_count in (("2.5", 722, 676, 72), ("2.6", 725, 679, 75)):
            before, after = (json.loads((reports / f"{label}-{release}.json").read_text()) for label in ("before", "after"))

            def projection_failures(label, rows):
                return {item["request"]["id"]: item["stderr"].strip()
                        for worker in range(workers)
                        for item in json.loads((reports / f"{label}-{release}-w{worker}/stdout.json").read_text())["results"]
                        if not rows[item["request"]["id"]]["contract_valid"]}

            rejected = projection_failures("before", before)
            require(rejected == projection_failures("after", after) and all(rejected.values()), f"{release}: projection delta")
            _, model, old_ready = sweep.totals(before)
            _, new_model, new_ready = sweep.totals(after)
            time_first = {name for name, row in before.items() if sweep.classify(row["blocker"]) == "named Time"}
            gains = set(new_ready) - set(old_ready)
            require((len(before), len(model), len(old_ready), len(time_first)) == (count, model_count, 545, time_count),
                    f"{release}: unexpected baseline totals")
            require(before.keys() == after.keys() and model == new_model and set(old_ready) <= set(new_ready)
                    and SAMPLES.keys() <= gains <= time_first, f"{release}: unrelated readiness delta")
            for name, previous in sorted(before.items()):
                current = after[name]
                require(all(previous[k] == current[k] for k in ("contract_valid", "closure", "model")),
                        f"{release}/{name}: model delta")
                if name not in time_first:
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
            blockers = Counter(sweep.classify(after[name]["blocker"]) for name in model if name not in new_ready)
            print(f"UCI {release}: model {len(model)}/{count}; codec {len(old_ready)} -> {len(new_ready)}/{count}; "
                  f"newly READY {len(gains)}, Time-first with next blocker {len(time_first - gains)}; {dict(sorted(blockers.items()))}",
                  flush=True)


def matrix(out, compiler, flavor, synthetic, authentic, controls, f32, f64):
    out.mkdir()
    version = run(out, "version", [compiler, "--version"]).splitlines()[0]
    flags = [*smoke.CPP_STRICT, "-O1", "-pthread", *common.SANITIZERS[flavor]]
    if flavor != "strict":
        flags += ["-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie"]

    def build(label, headers, source, define=None):
        binary = out / label
        run(out, f"{label}-compile", [compiler, *flags, *([define] if define else []), "-I", headers,
                                       CONSUMERS / source, "-o", binary])
        return binary

    binary = build("synthetic", synthetic, "time_zulu_consumer.cpp")
    run(out, "synthetic-run", [binary], marker=smoke.CPP_TIME_ZULU_MARKER)
    for (release, message), headers in authentic.items():
        label = f"uci{release}-{message}"
        binary = build(label, headers, "authentic_time_zulu_consumer.cpp", SAMPLES[message])
        tag = f"002.{release[-1]}.0"
        run(out, f"{label}-run", [binary, tag], marker=f"CPP_OMS_013_AUTHENTIC uci={tag} message={message} "
            "documents=2 rejections=8 recovery=8")
    for label, (_, source, define, marker) in CONTROLS.items():
        binary = build(label, controls[label], source, define)
        run(out, f"{label}-run", [binary], marker=marker)
        if label == "float32":
            run(out, "float32-decode", [binary, "decode", f32 / "decode.tsv"], marker="CPP_OMS_010_DECODE rows=16968 overflow=6")
            run(out, "float32-encode", [binary, "encode", f32 / "encode.tsv"], marker="CPP_OMS_010_ENCODE rows=10758 overflow=0")
        if label == "float64":
            run(out, "float64-decode", [binary, "decode", f64 / "conversions.tsv"],
                marker="CPP_OMS_004_DECODE rows=27167 finite=27162 overflow=5 mismatches=0")
            tokens = out / "tokens.tsv"
            run(out, "float64-encode", [binary, "encode", f64 / "encoding.tsv", tokens],
                marker="CPP_OMS_004_ENCODE rows=20474 roundtrip_mismatches=0")
            run(out, "float64-oracle", [sys.executable, "-I", CONSUMERS / "float64_oracle.py", "check-encoding", tokens],
                marker="CPP_OMS_004_ORACLE_ENCODING rows=20474 mismatches=0")
    print(f"{out.name}: {version}; 13 compiles, 17 native runs and 1 Float64 oracle exited 0", flush=True)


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
    (args.scratch / "time-inventory.json").write_text(json.dumps(inventories, indent=2) + "\n")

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

    with ThreadPoolExecutor(max_workers=5) as pool:
        sweep_job = pool.submit(readiness)
        synthetic = pool.submit(fixture, "synthetic", smoke.CPP_TIME_ZULU_FIXTURE, True)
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
    print("CPP_OMS_013_QUALIFICATION_COMPLETE", flush=True)


if __name__ == "__main__":
    main()
