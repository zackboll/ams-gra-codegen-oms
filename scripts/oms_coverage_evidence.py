"""Admission for the archived CPP-OMS-014 offline receipts, not readiness."""
import hashlib
import re
import subprocess

from oms_coverage import (REPO, canonical, contract, evidence_key, fields, git, inventory, local,
                          read_json, require, sha, state)

ARCHIVE = REPO / "docs/evidence/oms-coverage/cpp-offline-receipts.json"
ARCHIVE_SHA256 = "d735dc418598e16c9e9ffe9f43d4c8d17d7ac4bbc8757009669e70c69f26ef23"
HISTORICAL = "ff554bb39fd4bada1b05f820fcc39abc0301cf9e"
RUNNER = "gcc-strict"
SAMPLES = ("DLZ", "DLZ_RequestStatus", "OpZone", "SubsystemStatus", "SystemMetadata")
ARTIFACTS = {"service_api.hpp", "service_codec.hpp", "oam.hpp"}
SUPPORTED = ["compilation", "offline_round_trip", "negative_input_rejection"]


def historical_receipts(data):
    require(sha(ARCHIVE) == ARCHIVE_SHA256, "historical C++ receipt archive identity mismatch")
    archive = read_json(ARCHIVE)
    source = archive["source"]
    require(source["commit"] == HISTORICAL and git("rev-parse", f"{HISTORICAL}^{{tree}}") == source["tree"],
            "historical C++ tree mismatch")
    require(archive["format"] == "oms-cpp-offline-receipts-v1" and archive["runner"] == RUNNER
            and source["executable_sha256"] == "41a0b6071ebdded10c6e23e6c64a60ae3a43d60aded58ccabc8c3998130fad9e",
            "historical C++ receipt identity mismatch")
    releases = {item["release"]: item for item in data["releases"]}
    require(set(releases) == {"2.5", "2.6"}, "C++ receipt schema mismatch")
    gen = data["generator"]
    require(git("rev-parse", f"{gen['commit']}^{{tree}}") == gen["tree"], "generator source identity mismatch")
    require(git("diff", "--name-only", HISTORICAL, gen["commit"], "--", "crates", "Cargo.toml", "Cargo.lock",
                "rust-toolchain.toml", "tests/cpp-codec").splitlines() == sorted(archive["instrumentation_hashes"])
            and all(git("rev-parse", f"{gen['commit']}:{path}") == blob
                    for path, blob in archive["instrumentation_hashes"].items()),
            "C++ qualification stale: production or consumer inputs changed")
    expect = [(release, message) for release in sorted(releases) for message in SAMPLES]
    require([(r["release"], local(r["message"])) for r in archive["receipts"]] == expect, "C++ receipt set mismatch")
    receipts = []
    rows = {}
    for row in data["evaluations"]:
        if row["mode"] == "codec":
            k = evidence_key(row)
            require(k not in rows, "duplicate qualification evaluation scope")
            rows[k] = row
    for entry in archive["receipts"]:
        release, message, world, lang, runtime = evidence_key(entry)
        meta = releases[release]
        require(message in meta["messages"] and entry["schema_hashes"] == meta["hashes"]
                and (world, lang, runtime) == ("closed-schema", "cpp", "default"), "C++ receipt scope mismatch")
        name = local(message)
        task = "013" if name.startswith("DLZ") else "014"
        consumer = "authentic_time_zulu_consumer.cpp" if task == "013" else "authentic_polymorphic_consumer.cpp"
        path = f"tests/cpp-codec/{consumer}"
        require(entry["consumer"] == path and git("rev-parse", f"{HISTORICAL}:{path}") == entry["consumer_blob"],
                "C++ consumer source mismatch")
        marker = f"CPP_OMS_{task}_AUTHENTIC uci={meta['schema_version']} message={name} documents=2 rejections=8 recovery=8"
        require(entry["run_marker"] == marker and entry["compile_exit"] == entry["run_exit"] == 0
                and entry["id"] == f"cpp-oms-014/{RUNNER}/{release}/{name}", "C++ proof of execution mismatch")
        require(set(entry["generated_sha256"]) == ARTIFACTS
                and all(re.fullmatch(r"[a-f0-9]{64}", value) for value in (
                    *entry["generated_sha256"].values(), entry["contract_sha256"], entry["tested_binary_sha256"])),
                "C++ receipt artifact identity mismatch")
        row = rows.get(evidence_key(entry))
        require(row is not None and state(row, "codec") == "READY", f"{entry['id']}: requires a codec-ready evaluation")
        receipts.append(dict(entry, source=source, demonstrated=SUPPORTED, archive=ARCHIVE.relative_to(REPO).as_posix(),
                             archive_sha256=ARCHIVE_SHA256))
    return receipts


def revalidation(generator, receipt, contract_hash, artifact_hashes):
    return dict(generator=dict(generator), historical_receipt=receipt["id"], archive_sha256=receipt["archive_sha256"],
                contract_sha256=contract_hash, generated_sha256=dict(artifact_hashes))


def validate_receipts(data):
    """Validate the recorded evidence; never run generation from this path."""
    receipts = data["qualification"]["receipts"]
    expected = historical_receipts(data)
    ids = [r["id"] for r in receipts]
    require(len(ids) == len(set(ids)), "duplicate qualification receipts")
    require(ids == [r["id"] for r in expected], "historical qualification receipt set mismatch")
    for actual, historical in zip(receipts, expected, strict=True):
        require("current_revalidation" in actual, "missing current artifact revalidation record")
        require(canonical({k: v for k, v in actual.items() if k != "current_revalidation"}) == canonical(historical),
                "historical qualification receipt identity or scope mismatch")
        current = actual["current_revalidation"]
        fields(current, "generator historical_receipt archive_sha256 contract_sha256 generated_sha256", "current artifact revalidation")
        require(current["generator"] == data["generator"], "stale current revalidation generator identity")
        contract_hash = hashlib.sha256(contract(historical["release"], historical["message"]).encode()).hexdigest()
        require(current == revalidation(data["generator"], historical, contract_hash, historical["generated_sha256"]),
                "current artifact revalidation contract, hashes or receipt identity mismatch")


def regenerate(data, cli, roots, directory):
    """Actually regenerate the ten C++ cases and record the matching artifacts."""
    gen = data["generator"]
    by_release = {r["release"]: (root, r) for root, r in zip(roots, data["releases"], strict=True)}

    def check_inputs():
        require(sha(cli) == gen["executable_sha256"], "C++ revalidation executable identity mismatch")
        require(all(inventory(root, r) == meta for r, (root, meta) in by_release.items()), "C++ revalidation schema mismatch")

    check_inputs()
    receipts = historical_receipts(data)
    for entry in receipts:
        release, message, world, lang, _ = evidence_key(entry)
        name = local(message)
        work = directory / f"evidence-{release}-{name}"
        work.mkdir()
        out = work / "generated"
        service = work / "service.yaml"
        service.write_bytes(contract(release, message).encode())
        # Historical YAML did not quote authentic NCNames. Parse-equivalent
        # quoting is accepted only if all actual generated bytes agree.
        with (work / "generate.log").open("wb") as log:
            subprocess.run([cli, "service-generate", "--schema", by_release[release][0], "--contract", service,
                            "--language", lang, "--world", world, "--with-codec", "--output", out],
                           stdout=log, stderr=subprocess.STDOUT, check=True)
        hashes = {p.name: sha(p) for p in out.iterdir()}
        require(hashes == entry["generated_sha256"], f"{release}/{name}: historical generated bytes differ")
        entry["current_revalidation"] = revalidation(gen, entry, sha(service), hashes)
    check_inputs()
    return dict(default="NOT_MEASURED", receipts=receipts)