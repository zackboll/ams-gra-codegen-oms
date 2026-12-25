#!/usr/bin/env python3
"""Offline absent-only member qualification: both pinned UCI releases, two release CLIs.

The baseline CLI is `main` with CPP-OMS-014. The CPP-OMS-014 consumer matrix is
reused unchanged as the codec regression control.
"""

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


poly = load("cpp_polymorphic", "check-cpp-oms-014-polymorphic.py")
common, sweep = poly.common, poly.sweep
run, require = common.run, common.require
ROOT, CONSUMERS, FIXTURES = common.ROOT, common.CONSUMERS, common.FIXTURES
SYNTHETIC = "cpp-codec/uninhabited/uninhabited"
SYNTHETIC_MARKER = "CPP_OMS_015_UNINHABITED rejections=33"
SAMPLES = {"CommSupportStatus": None, "CommSupportCommandStatus": "-DABSENT_COMMAND",
           "OpNotification": "-DABSENT_NOTIFICATION"}
BLOCKER = "uninhabited abstract structural member"
READINESS = (("2.5", 722, 676, 643, 665), ("2.6", 725, 679, 646, 668))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(root, markings):
    """Every element whose abstract type has no concrete descendant, from the raw XSD."""
    xs = sweep.XS
    types = {}
    for path in (root, markings):
        types.update({node.get("name"): node for node in ET.parse(path).getroot().findall(xs + "complexType")})

    def base(name):
        extension = types[name].find(f"{xs}complexContent/{xs}extension")
        return None if extension is None else extension.get("base").split(":")[-1]

    abstract = {name for name, node in types.items() if node.get("abstract") == "true"}
    inhabited = set()
    for name in set(types) - abstract:
        parent = base(name)
        while parent in types:
            inhabited.add(parent)
            parent = base(parent)
    sites = [{"owner": owner, "member": field.get("name"), "type": field.get("type").split(":")[-1],
              "min": field.get("minOccurs", "1"), "max": field.get("maxOccurs", "1"),
              "nillable": field.get("nillable", "false")}
             for owner, node in sorted(types.items()) for field in node.iter(xs + "element")
             if (field.get("type") or "").split(":")[-1] in abstract - inhabited]
    shapes = Counter(f"{row['min']}..{row['max']} nillable={row['nillable']}" for row in sites)
    require(shapes == {"0..1 nillable=false": 12, "0..unbounded nillable=false": 1},
            f"unexpected uninhabited shapes: {shapes}")
    return {"shapes": dict(shapes), "sites": sites}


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
        require(not (out / "base-codec").exists() and BLOCKER in (out / "base-codec.log").read_text(),
                f"{out}: baseline did not reject atomically at the absent-only member")
    else:
        require(common.files(out / "base-codec") == codec, f"{out}: unaffected codec changed")
    return out / "codec"


def compare_readiness(out, workers):
    reports = out / "sweep"
    summary, gained = {}, []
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
            blocked = {name for name, row in before.items() if BLOCKER in (row["blocker"] or "")}
            gains = set(new_ready) - set(old_ready)
            require(len(blocked) == 22 and gains == blocked and SAMPLES.keys() <= gains,
                    f"{release}: unrelated readiness delta")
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
            gained += [(release, name) for name in sorted(gains)]
    (out / "readiness-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return gained


def matrix(out, compiler, flavor, synthetic, authentic):
    out.mkdir()
    run(out, "version", [compiler, "--version"])
    flags = [*smoke.CPP_STRICT, "-O1", "-pthread", *common.SANITIZERS[flavor]]
    if flavor != "strict":
        flags += ["-g", "-fno-omit-frame-pointer", "-fno-pie", "-no-pie"]

    def check(label, headers, source, arguments, marker, define=None):
        binary = out / label
        run(out, f"{label}-compile", [compiler, *flags, *([define] if define else []), "-I", headers,
                                       CONSUMERS / source, "-o", binary])
        run(out, f"{label}-run", [binary, *arguments], marker=marker)

    check("synthetic", synthetic, "uninhabited_consumer.cpp", [], SYNTHETIC_MARKER)
    for (release, message), headers in authentic.items():
        tag = f"002.{release[-1]}.0"
        check(f"uci{release}-{message}", headers, "authentic_uninhabited_consumer.cpp", [tag],
              f"CPP_OMS_015_AUTHENTIC uci={tag} message={message} documents=1 rejections=5 recovery=5",
              SAMPLES[message])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("cli", "baseline", "uci-2-5", "uci-2-6", "scratch"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    args = parser.parse_args()
    for name, value in vars(args).items():
        setattr(args, name, value.resolve())
    args.scratch.mkdir()
    roots = {"2.5": args.uci_2_5, "2.6": args.uci_2_6}
    identity = {"cli": digest(args.cli), "baseline_cli": digest(args.baseline)}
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
        print(f"UCI {release} audit: {inventories[release]['shapes']}", flush=True)
    (args.scratch / "identity.json").write_text(json.dumps(identity, indent=2) + "\n")
    (args.scratch / "uninhabited-inventory.json").write_text(json.dumps(inventories, indent=1) + "\n")

    def fixture(label, stem, newly_ready=False, generator=generate):
        schema = FIXTURES / f"{stem}.xsd"
        contract = schema.with_name("service.yaml") if stem.startswith("cpp-codec/") else schema.with_suffix(".yaml")
        return generator(args.scratch / label, args.cli, args.baseline, schema, contract, newly_ready)

    def authentic_headers(release, message, newly_ready, generator=generate):
        label = f"uci{release}-{message}"
        contract = args.scratch / f"{label}.yaml"
        sweep.contract(contract, release, message)
        return generator(args.scratch / label, args.cli, args.baseline, roots[release], contract, newly_ready)

    def compile_header(release, message, compiler, headers):
        out = args.scratch / f"uci{release}-{message}"
        source = out / f"{compiler}.cpp"
        source.write_text('#include "service_codec.hpp"\n')
        run(out, f"{compiler}-header", [compiler, *smoke.CPP_STRICT, "-c", "-I", headers, source,
                                        "-o", out / f"{compiler}.o"])

    workers = 8
    run(args.scratch, "readiness", [sys.executable, "-I", ROOT / "scripts/check-cpp-oms-006-codec-sweep.py",
        "--cli", args.cli, "--baseline", args.baseline, "--uci-2-5", roots["2.5"], "--uci-2-6", roots["2.6"],
        "--scratch", args.scratch / "sweep", "--workers", workers, "--require-no-loss"],
        marker="CPP_OMS_006_SWEEP_COMPLETE")
    gained = compare_readiness(args.scratch, workers)

    with ThreadPoolExecutor(max_workers=8) as pool:
        # Every newly READY message must generate and compile, not only report READY.
        jobs = {key: pool.submit(authentic_headers, *key, True) for key in gained}
        headers = {key: job.result() for key, job in jobs.items()}
        for job in [pool.submit(compile_header, *key, compiler, headers[key])
                    for key in gained for compiler in ("g++", "clang++")]:
            job.result()
        print(f"compiled {len(gained)} newly READY codecs with g++ and clang++", flush=True)

        synthetic = pool.submit(fixture, "synthetic", SYNTHETIC, True)
        poly_synthetic = pool.submit(fixture, "polymorphic", smoke.CPP_POLYMORPHIC_FIXTURE, False, poly.generate)
        controls = {label: pool.submit(fixture, f"control-{label}", spec[0], False, poly.generate)
                    for label, spec in poly.CONTROLS.items()}
        previous = {(release, message): pool.submit(authentic_headers, release, message, False, poly.generate)
                    for release in roots for message in (*poly.SAMPLES, *poly.TIME_CONTROLS, *poly.PARITY_ONLY)}
        f32, f64 = (args.scratch / name for name in ("float32-corpus", "float64-corpus"))
        oracles = (
            pool.submit(run, args.scratch, "float32-corpus",
                        [sys.executable, "-I", CONSUMERS / "float32_oracle.py", f32],
                        marker="CPP_OMS_010_ORACLE decode=16968 encode=10758 overflow=6"),
            pool.submit(run, args.scratch, "float64-corpus",
                        [sys.executable, "-I", CONSUMERS / "float64_oracle.py", "corpus", f64]))
        for job in (*previous.values(), *oracles):
            job.result()

        def results(key_filter):
            return {key: job.result() for key, job in previous.items() if key[1] in key_filter}

        selected = {key: value for key, value in headers.items() if key[1] in SAMPLES}
        cells = []
        for name, compiler in (("gcc", "g++"), ("clang", "clang++")):
            for flavor in common.SANITIZERS:
                cells.append(pool.submit(matrix, args.scratch / f"{name}-{flavor}", compiler, flavor,
                                         synthetic.result(), selected))
                cells.append(pool.submit(
                    poly.matrix, args.scratch / f"previous-{name}-{flavor}", compiler, flavor,
                    poly_synthetic.result(), results(poly.SAMPLES), results(poly.TIME_CONTROLS),
                    {label: job.result() for label, job in controls.items()}, f32, f64 / "full"))
        for cell in cells:
            cell.result()
    exits = [path.read_text().strip() for path in args.scratch.rglob("*.exit") if "base-codec" not in path.name]
    require(set(exits) == {"0"}, "a required command did not exit 0")
    print(f"CPP_OMS_015_QUALIFICATION_COMPLETE commands={len(exits)}", flush=True)


if __name__ == "__main__":
    main()
