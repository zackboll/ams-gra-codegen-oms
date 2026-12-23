#!/usr/bin/env python3
"""Run and validate the OMS completion inventory (stdlib only)."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import gzip
import hashlib
import io
import itertools
import json
from pathlib import Path
import re
import resource
import subprocess
import sys
from time import monotonic
import xml.etree.ElementTree as ET

from task105.schema import PINS, XS

REPO = Path(__file__).resolve().parents[1]
FORMAT = "oms-coverage-v1"
DENOMINATORS = {"2.5": 722, "2.6": 725}
WORLDS = ("closed-schema", "open-extensions")
LANGUAGES = ("ada", "rust", "cpp", "python")
ADA_RUNTIMES = ("linux-x86_64-glibc-2.41", "linux-x86_64-glibc-2.41-lossless-v1")
PROFILES = (("ada", "portable"), ("rust", "default"), ("cpp", "default"), ("python", "default"))
CONFIGS = tuple((lang, runtime, mode) for lang, runtime in PROFILES for mode in ("model-api", "codec")) + tuple(
    ("ada", runtime, "codec") for runtime in ADA_RUNTIMES)
CAPABILITIES = ("model", "api", "codec")
QUALIFICATION = ("compilation", "offline_round_trip", "negative_input_rejection",
                 "standalone_client", "live_publication", "live_reception", "verified_wss")
STATES = ("READY", "NOT_READY", "BLOCKED_BY_MODEL", "BLOCKED_BY_DEPENDENCY",
          "NOT_MEASURED", "NOT_APPLICABLE", "EVALUATION_ERROR")
COUNTS = (("renderable_selected", "selected"), ("renderable_support", "support"),
          ("codec_renderable", "codec_emitted"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(value, names, context):
    require(isinstance(value, dict) and set(value) == set(names.split()), f"invalid fields: {context}")


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def read_batch(raw, root, meta, requests, returncode):
    report = read_json(raw)
    require(report["format"] == "service-check-batch-results-v2" and report["schema"] == str(root)
            and report["schema_version"] == meta["schema_version"] and report["schema_loads"] == 1,
            "batch transport/schema identity mismatch")
    require(sorted(report["messages"]) == meta["messages"], "XSD and frontend inventories differ")
    results = report["results"]
    require(report["completed"] == len(results) == len(requests), "incomplete batch")
    require([record["request"] for record in results] == requests, "batch request echo mismatch")
    failed = any(record["exit_code"] != 0 for record in results)
    require(returncode == int(failed), f"batch exit mismatch: {returncode}")
    return [normalize(meta["release"], record) for record in results]


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def write(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args):
    return subprocess.check_output(["git", "-C", REPO, *args], text=True).strip()


def inventory(root, release, synthetic=False):
    root = root.resolve(strict=True)
    tree = ET.parse(root).getroot()
    if synthetic:
        roots = [(root, tree)]
        expected = None
        require(not any(child.tag in (XS + "include", XS + "import", XS + "redefine") for child in tree),
                "synthetic fixture must be standalone")
    else:
        digit = release[-1]
        names = [f"UCI_{kind}_v2_{digit}_0.xsd" for kind in ("MessageDefinitions", "SecurityMarkings")]
        require(root.name == names[0], f"{release}: wrong root filename")
        dependency = root.with_name(names[1])
        require(tuple(map(sha, (root, dependency))) == PINS[release.replace(".", "")],
                f"{release}: schema pin mismatch")
        roots = [(root, tree), (dependency, ET.parse(dependency).getroot())]
        for i, (_, element) in enumerate(roots):
            edges = [(child.tag, child.get("schemaLocation")) for child in element
                     if child.tag in (XS + "include", XS + "import", XS + "redefine")]
            require(edges == ([(XS + "include", names[1])] if i == 0 else []),
                    f"{release}: unexpected schema closure")
        require(tree.get("version") == f"002.{digit}.0", f"{release}: wrong XSD version")
        expected = DENOMINATORS[release]
    messages = []
    for _, document in roots:
        ns = document.get("targetNamespace", tree.get("targetNamespace", ""))
        for element in document.findall(XS + "element"):
            name = element.get("name")
            require(name and "}" not in ns, "unidentifiable global element")
            messages.append(f"{{{ns}}}{name}")
    require(messages and len(messages) == len(set(messages)), f"{release}: duplicate or absent globals")
    require(expected in (None, len(messages)), f"{release}: independently enumerated {len(messages)}, expected {expected}")
    require(len({local(m) for m in messages}) == len(messages), "contracts cannot address ambiguous local names")
    return dict(release=release, schema_version=tree.attrib["version"], root=root.name,
                hashes={path.name: sha(path) for path, _ in roots}, denominator=len(messages), messages=sorted(messages))


def local(message):
    return message.split("}", 1)[1]


def contract(version, message):
    # Same historical single-output contract, independently reused for all profiles.
    return f'''contract_version: "0.1"
service:
  name: cpp-oms-006-sweep
  version: "0.1.0"
  kind: service
standards:
  oms_version: "{version}"
  uci_schema_version: "{version}"
functions:
  - id: f
    name: F
    category: specific
    applicability: applicable
    exchanges:
      - id: out
        kind: oms_message
        direction: output
        mandate: mandatory
        message: {json.dumps(local(message), ensure_ascii=False)}
        topic: t
        timing:
          kind: asynchronous
'''


def evaluations(release):
    yield from itertools.product(release["messages"], WORLDS, CONFIGS)


def request(message, world, config, directory, index):
    lang, runtime, mode = config
    return dict(id=str(index), contract=str(directory / f"{local(message)}.yaml"),
                message=message, world=world, language=lang, with_codec=mode == "codec",
                ada_codec_runtime=runtime if runtime in ADA_RUNTIMES else None)


def run_batch(cli, root, meta, requests, directory):
    directory.mkdir()
    manifest = directory / "manifest.json"
    write(manifest, canonical(dict(format="service-check-batch-v2", schema_version=meta["schema_version"], requests=requests)))
    raw = directory / "stdout.json"
    with raw.open("wb") as out, (directory / "stderr.log").open("wb") as err:
        run = subprocess.run([cli, "service-check-batch", "--schema", root, "--manifest", manifest],
                             stdout=out, stderr=err, check=False)
    write(directory / "returncode", f"{run.returncode}\n".encode())
    return read_batch(raw, root, meta, requests, run.returncode)


def normalize(release, record):
    req = record["request"]
    lang = req["language"]
    runtime = req["ada_codec_runtime"] or ("portable" if lang == "ada" else "default")
    mode = "codec" if req["with_codec"] else "model-api"
    data = dict(release=release, message=req["message"], world=req["world"], language=lang,
                runtime=runtime, mode=mode, exit_code=record["exit_code"], error=None)
    if "error_stage" in record:
        require("details" not in record and not record["stdout"], "partial evaluation masquerading as result")
        data["error"] = dict(stage=record["error_stage"], diagnostic=record["stderr"].rstrip("\n"))
        data["details"] = None
    else:
        require(record["stdout"].startswith("service contract valid\n"), "missing service-check result")
        data["details"] = record["details"]
    validate_row(data)
    reconcile_transport(record, data)
    return data


def reconcile_transport(record, normalized):
    """Cross-check machine verdicts against the unchanged standalone report."""
    if normalized["error"] is not None:
        return
    details = normalized["details"]
    output = record["stdout"].splitlines()
    expected_codec = details["codec"]["state"]
    codec_status = [line.removeprefix("codec status: ") for line in output if line.startswith("codec status: ")]
    if expected_codec in ("READY", "NOT_READY"):
        require(codec_status == [expected_codec.replace("_", " ")], "structured codec result disagrees with production report")
    else:
        require(not codec_status, "unexpected codec verdict from production report")
    if normalized["mode"] == "model-api" and "model boundary: " not in record["stdout"]:
        expected = "READY" if details["model"]["state"] == details["api"]["state"] == "READY" else "NOT READY"
        require([line for line in output if line.startswith("status: ")] == [f"status: {expected}"],
                "structured model/API result disagrees with production report")


def key(row):
    return tuple(row[k] for k in ("release", "message", "world", "language", "runtime", "mode"))


def state(row, capability):
    return row["details"][capability]["state"] if row["error"] is None else "EVALUATION_ERROR"


def validate_row(row):
    fields(row, "release message world language runtime mode exit_code error details", "evaluation")
    details = row["details"]
    require(type(row["exit_code"]) is int and row["exit_code"] in (0, 1, 2), "invalid request exit")
    if row["error"] is not None:
        fields(row["error"], "stage diagnostic", "evaluation error")
        require(details is None and row["exit_code"] != 0 and row["error"]["diagnostic"]
                and row["error"]["stage"] in ("configuration", "analysis", "execution"), "invalid evaluation error")
        return
    fields(details, "model api codec selected renderable_selected support renderable_support codec_emitted "
                    "codec_renderable unsupported_selected unsupported_support", "readiness details")
    for cap in CAPABILITIES:
        value = details[cap]
        fields(value, "state blocker", cap)
        require(value["state"] in STATES[:-1] and (value["blocker"] is not None) == (value["state"] == "NOT_READY"),
                f"invalid {cap} classification")
        if value["blocker"] is not None:
            blocker = value["blocker"]
            fields(blocker, "kind location diagnostic", "blocker")
            require(all(isinstance(blocker[k], str) and blocker[k] for k in ("kind", "diagnostic"))
                    and (blocker["location"] is None or isinstance(blocker["location"], str)), "invalid blocker")
    model, api, codec = (state(row, cap) for cap in CAPABILITIES)
    require(model in ("READY", "NOT_READY") and api in ("READY", "NOT_READY", "BLOCKED_BY_MODEL"), "invalid model/API")
    require((api != "READY" or model == "READY") and (api != "BLOCKED_BY_MODEL" or model == "NOT_READY"),
            "API model dependency mismatch")
    expected = ("NOT_MEASURED",) if row["mode"] == "model-api" else (
        ("BLOCKED_BY_MODEL",) if model == "NOT_READY" else
        ("BLOCKED_BY_DEPENDENCY",) if api != "READY" else ("READY", "NOT_READY"))
    require(codec in expected, "codec dependency/profile mismatch")
    require(row["exit_code"] == int(not (model == api == "READY" and codec in ("READY", "NOT_MEASURED"))),
            "failed evaluation presented as READY or inconsistent exit")
    for numerator, denominator in COUNTS:
        n, d = details[numerator], details[denominator]
        require(d is None or type(d) is int and d >= 0, f"invalid {denominator} count")
        require(n is None or type(n) is int and d is not None and 0 <= n <= d, f"invalid {numerator} count")
    for num, den, unsupported in (("renderable_selected", "selected", "unsupported_selected"),
                                  ("renderable_support", "support", "unsupported_support")):
        names = details[unsupported]
        require(isinstance(names, list) and len(names) == len(set(names)), f"invalid {unsupported}")
        if row["language"] != "python" and details[num] is not None:
            require(details[den] - details[num] == len(names), f"{unsupported} counts do not reconcile")
        if details[num] is None:
            require(not names, f"unmeasured {unsupported} list")
        if model == "READY":
            require(details[den] == details[num] and details[den] is not None, "READY model count mismatch")
    require((details["codec_emitted"] is not None) == (codec in ("READY", "NOT_READY")), "unmeasured codec counts")
    if codec == "READY":
        require(details["codec_emitted"] == details["codec_renderable"], "READY codec count mismatch")


def percent(numerator, denominator):
    # Exact integer arithmetic, rounded half-up to two decimal places.
    basis = (20000 * numerator + denominator) // (2 * denominator)
    return f"{basis // 100}.{basis % 100:02d}%"


def category(blocker):
    """Report grouping only; never used to determine readiness."""
    diagnostic = blocker["diagnostic"].split(" (supported:")[0].lower()
    for needle, label in (
        ("cyclic generated value", "cyclic_value_dependency"), ("uninhabited abstract", "uninhabited_abstract_member"),
        ("has no concrete structural descendants", "no_concrete_descendants"),
        ("unicode 3.1", "unicode_3_1_string"), ("$type", "abstract_discriminator"),
        ("linux-x86_64-glibc", "ada_runtime"), ("float32", "float32"), ("float64", "float64"),
        ("named time", "named_time"), ("hexbinary", "hex_binary"), ("unbounded", "unbounded_occurrence"),
        ("must be required, singular and non-nillable", "choice_occurrence"),
        ("choice alternatives", "choice_occurrence"),
        ("string profile", "string_profile"), ("unsupported string", "string_profile"),
        ("unsupported constraints", "unsupported_constraints"),
    ):
        if needle in diagnostic:
            return label
    return blocker["kind"]


def blocker_location(blocker):
    # Python renderer errors can be untyped but include the fully qualified
    # source declaration. Only extract an explicit Clark name, never infer it.
    if blocker["location"]:
        return blocker["location"]
    match = re.match(r"(\{[^}]*\}[^:\s]+):", blocker["diagnostic"])
    return match.group(1) if match else None


def selected_capabilities(row):
    return CAPABILITIES[:2] if row["mode"] == "model-api" else ("codec",)


def summarize(rows, releases):
    counts, blockers, membership = defaultdict(Counter), defaultdict(dict), defaultdict(lambda: defaultdict(set))
    denoms = {r["release"]: r["denominator"] for r in releases}
    for row in rows:
        r, m, w, lang, runtime, _ = key(row)
        for cap in selected_capabilities(row):
            group = (r, w, lang, runtime, cap)
            verdict = state(row, cap)
            counts[group][verdict] += 1
            if (lang, runtime) in PROFILES:
                ready = membership[r, w, cap][m]
                if verdict == "READY":
                    ready.add(lang)
            if verdict == "NOT_READY":
                blocker = row["details"][cap]["blocker"]
                group_kind = category(blocker)
                b = blockers[group].setdefault(group_kind, dict(count=0, representative_message=m, blocker=blocker))
                b["count"] += 1
    matrices = [dict(release=r, world=w, language=lang, runtime=runtime, capability=cap,
                     denominator=denoms[r], states={s: bucket[s] for s in STATES},
                     ready_percent=percent(bucket["READY"], denoms[r]), first_blockers=blockers[r, w, lang, runtime, cap])
                for (r, w, lang, runtime, cap), bucket in sorted(counts.items())]
    parity = []
    for (r, w, cap), messages in sorted(membership.items()):
        patterns = Counter("+".join(lang for lang in LANGUAGES if lang in ready) or "none" for ready in messages.values())
        exactly = Counter(map(len, messages.values()))
        parity.append(dict(release=r, world=w, capability=cap, exactly=[exactly[i] for i in range(5)],
                           patterns=dict(patterns), differences={m: [lang for lang in LANGUAGES if lang in ready]
                           for m, ready in messages.items() if 0 < len(ready) < 4}))
    return dict(matrices=matrices, parity=parity)


def validate(data, releases, generator=None):
    fields(data, "format releases configurations generator evaluations completeness summary qualification", "inventory")
    require(data["format"] == FORMAT and data["releases"] == releases, "wrong format/schema inventory or denominator")
    require(data["configurations"] == configurations(), "missing or incorrect generation configuration")
    require(generator is None or data["generator"] == generator, "generator identity mismatch")
    fields(data["generator"], "commit tree executable_sha256", "generator")
    for name, width in (("commit", 40), ("tree", 40), ("executable_sha256", 64)):
        require(re.fullmatch(f"[0-9a-f]{{{width}}}", data["generator"][name]), f"invalid generator {name}")
    rows = data["evaluations"]
    expected = sorted((r["release"], m, w, *config) for r in releases for m, w, config in evaluations(r))
    actual = list(map(key, rows))
    require(actual == sorted(set(actual)) and set(actual) <= set(expected), "duplicate, unknown or unordered evaluations")
    seen = {}
    for row in rows:
        validate_row(row)
        seen[key(row)] = row
    for row in rows:
        r, m, w, lang, _, mode = key(row)
        if mode != "codec" or row["error"] is not None:
            continue
        baseline = seen.get((r, m, w, lang, "portable" if lang == "ada" else "default", "model-api"))
        if baseline and baseline["error"] is None:
            model_fields = (*CAPABILITIES[:2], "selected", "renderable_selected", "support", "renderable_support",
                            "unsupported_selected", "unsupported_support")
            require(all(baseline["details"][field] == row["details"][field] for field in model_fields),
                    f"model/API changed across independent evaluations: {key(row)}")
    require(data["completeness"] == completeness(len(expected), rows), "incomplete campaign presented as complete")
    require(data["summary"] == summarize(rows, releases), "summary, percentage or first-blocker mismatch")
    validate_evidence(data)
    require(actual == expected and data["completeness"]["complete"], "missing evaluations or evaluation errors")


def validate_evidence(data):
    from oms_coverage_evidence import verify
    qualification = data["qualification"]
    fields(qualification, "default receipts", "qualification provenance")
    require(qualification["default"] == "NOT_MEASURED", "unverifiable qualification default")
    if qualification["receipts"]:
        require(qualification == verify(data), "invalid or stale qualification evidence")
        rows = {(*evidence_key(row), row["mode"]) for row in data["evaluations"]}
        require(all((*evidence_key(receipt), "codec") in rows for receipt in qualification["receipts"]),
                "evidence scope absent from the evaluation inventory")
    else:
        require(qualification == dict(default="NOT_MEASURED", receipts=[]), "invalid qualification provenance")


def completeness(expected, rows):
    errors = sum(row["error"] is not None for row in rows)
    return dict(expected=expected, observed=len(rows), errors=errors,
                complete=expected == len(rows) and errors == 0)


def configurations():
    return [dict(world=w, language=l, runtime=r, mode=m) for w in WORLDS for l, r, m in CONFIGS]


def package(releases, rows, generator):
    rows.sort(key=key)
    return dict(format=FORMAT, releases=releases, configurations=configurations(), generator=generator,
                evaluations=rows, completeness=completeness(sum(r["denominator"] for r in releases) * len(configurations()), rows),
                summary=summarize(rows, releases), qualification=dict(default="NOT_MEASURED", receipts=[]))


def evidence_key(row):
    return tuple(row[k] for k in ("release", "message", "world", "language", "runtime"))


def tsv(data):
    out = io.StringIO()
    writer = csv.writer(out, delimiter="\t", lineterminator="\n")
    writer.writerow(("release", "message", "world", "language", "runtime", "mode", "exit_code",
                     "error", *CAPABILITIES, *(field for pair in COUNTS for field in pair),
                     "unsupported_selected", "unsupported_support", *QUALIFICATION, "receipt"))
    receipts = {evidence_key(r): r for r in data["qualification"]["receipts"]}
    for row in data["evaluations"]:
        details = row["details"] or {}
        evidence = receipts.get(evidence_key(row), {}) if row["mode"] == "codec" else {}
        writer.writerow((*key(row), row["exit_code"], json.dumps(row["error"]),
                         *(json.dumps(details.get(cap) or {"state": "EVALUATION_ERROR"}, sort_keys=True) for cap in CAPABILITIES),
                         *(details.get(field) for pair in COUNTS for field in pair),
                         *(json.dumps(details.get(field)) for field in ("unsupported_selected", "unsupported_support")),
                         *("DEMONSTRATED" if label in evidence.get("demonstrated", []) else "NOT_MEASURED"
                           for label in QUALIFICATION), evidence.get("id", "")))
    return out.getvalue().encode()


def run_campaign(args, roots, releases):
    directory = args.scratch.resolve()
    require(not directory.is_relative_to(REPO), "scratch must be outside the repository")
    directory.mkdir(parents=True, exist_ok=False)
    cli = args.cli.resolve(strict=True)
    source = git("rev-parse", f"{args.source}^{{commit}}")
    generator = dict(commit=source, tree=git("rev-parse", f"{source}^{{tree}}"), executable_sha256=sha(cli))
    start = monotonic()
    jobs = []
    for root, meta in zip(roots, releases, strict=True):
        contracts = directory / (meta["release"] + "-contracts")
        contracts.mkdir()
        version = ".".join(str(int(part)) for part in meta["schema_version"].split(".")[:2])
        for message in meta["messages"]:
            (contracts / f"{local(message)}.yaml").write_text(contract(version, message), encoding="utf-8")
        # Small, similarly sized shards preserve completed requests on worker failure.
        # Keep all configurations for each message together and load IR once per shard.
        requests = [request(m, w, c, contracts, i) for i, (m, w, c) in enumerate(evaluations(meta))]
        for offset in range(0, len(requests), args.shard_messages * len(configurations())):
            jobs.append((cli, root, meta, requests[offset:offset + args.shard_messages * len(configurations())],
                         directory / f"batch-{meta['release']}-{offset:05}"))
    rows, failures = [], {}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(run_batch, *job): job for job in jobs}
        for future in as_completed(futures):
            job = futures[future]
            try:
                rows.extend(future.result())
            except (ValueError, KeyError, TypeError, OSError) as error:
                failures[job[-1].name] = str(error)
                print(f"{job[-1].name}: {error}", file=sys.stderr, flush=True)
                rows.extend(dict(release=job[2]["release"], message=req["message"], world=req["world"],
                                 language=req["language"], runtime=req["ada_codec_runtime"] or (
                                     "portable" if req["language"] == "ada" else "default"),
                                 mode="codec" if req["with_codec"] else "model-api", details=None, exit_code=1,
                                 error=dict(stage="execution", diagnostic="Unusable batch; see campaign metrics and raw shard"))
                            for req in job[3])
    data = package(releases, rows, generator)
    write(directory / "inventory.json", canonical(data))
    write(directory / "inventory.tsv", tsv(data))
    metrics = dict(seconds=round(monotonic() - start, 3), workers=args.workers,
                   schema_batches=len(jobs), shard_messages=args.shard_messages, failures=failures,
                   peak_child_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
    write(directory / "metrics.json", canonical(metrics))
    require(sha(cli) == generator["executable_sha256"] and all(
        inventory(root, meta["release"], args.synthetic is not None) == meta
        for root, meta in zip(roots, releases, strict=True)), "campaign inputs changed during execution")
    validate(data, releases, generator)
    if args.admit_cpp:
        from oms_coverage_evidence import verify
        evidence_start = monotonic()
        data["qualification"] = verify(data, cli, roots, directory)
        validate(data, releases, generator)
        write(directory / "inventory.json", canonical(data))
        write(directory / "inventory.tsv", tsv(data))
        metrics["evidence_seconds"] = round(monotonic() - evidence_start, 3)
        write(directory / "metrics.json", canonical(metrics))
    print(data["completeness"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uci-2-5", type=Path)
    parser.add_argument("--uci-2-6", type=Path)
    parser.add_argument("--synthetic", type=Path, help="offline standalone fixture, never reported as authentic UCI")
    parser.add_argument("--validate", type=Path, help="validate an inventory JSON or gzip file against the supplied XSDs")
    parser.add_argument("--reconcile", type=Path, help="independently re-normalize raw shards against a completed inventory")
    parser.add_argument("--cli", type=Path)
    parser.add_argument("--admit-cpp", action="store_true", help="recheck byte identity with the tracked C++ historical receipt")
    parser.add_argument("--source", default="HEAD", help="commit used to build the supplied CLI")
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--shard-messages", type=int, default=24)
    args = parser.parse_args()
    require(1 <= args.workers <= 16 and 1 <= args.shard_messages <= 200, "workers 1..16, shard messages 1..200")
    if args.synthetic:
        require(not (args.uci_2_5 or args.uci_2_6), "synthetic and authentic inputs are exclusive")
        roots = [args.synthetic.resolve(strict=True)]
        releases = [inventory(roots[0], "synthetic", True)]
    else:
        require(args.uci_2_5 and args.uci_2_6, "both pinned roots required")
        roots = [root.resolve(strict=True) for root in (args.uci_2_5, args.uci_2_6)]
        releases = [inventory(root, release) for root, release in zip(roots, DENOMINATORS, strict=True)]
    if args.validate:
        raw = args.validate.read_bytes()
        data = json.loads(gzip.decompress(raw) if args.validate.suffix == ".gz" else raw, object_pairs_hook=unique)
        validate(data, releases)
        if args.reconcile:
            by_release = {r["release"]: (root, r) for root, r in zip(roots, releases, strict=True)}
            rows = []
            for shard in sorted(args.reconcile.glob("batch-*")):
                root, meta = by_release[shard.name.rsplit("-", 1)[0].removeprefix("batch-")]
                manifest = read_json(shard / "manifest.json")
                requests = manifest["requests"]
                exit_record = shard / "returncode"
                if exit_record.exists():
                    returncode = int(exit_record.read_text())
                else:
                    # Original baseline shards captured the aggregate exit in
                    # stderr; the runner checked the actual process exit.
                    stderr = (shard / "stderr.log").read_text()
                    require(stderr in ("", "error: one or more batch service checks failed\n"),
                            "unrecognized archival batch exit")
                    returncode = int(bool(stderr))
                rows.extend(read_batch(shard / "stdout.json", root, meta, requests, returncode))
            rebuilt = package(releases, rows, data["generator"])
            rebuilt["qualification"] = data["qualification"]
            validate(rebuilt, releases)
            require(canonical(rebuilt) == canonical(data), "raw shards do not reproduce inventory bytes")
        print("OMS coverage inventory validated")
    else:
        require(not args.reconcile, "--reconcile requires --validate")
        require(args.cli and args.scratch, "--cli and --scratch required for evaluation")
        run_campaign(args, roots, releases)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, ET.ParseError) as exc:
        sys.exit(f"OMS coverage: {exc}")