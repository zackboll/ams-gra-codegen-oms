# OMS/UCI completion dashboard

This baseline measures **one UCI global message at a time**, using production
service-contract readiness for Ada, Rust, C++, and Python. It does not measure
complete XSD/OMS conformance, full-schema generation, compilation, or broker
interoperability by inference. The legacy [three-language report](backend-compatibility.md)
and all existing qualification evidence remain intact.

- [Completion matrices, exact parity, first blockers, and qualification](evidence/oms-coverage/matrices.md)
- Machine-readable [JSON inventory](evidence/oms-coverage/inventory.json.gz),
  [TSV inventory](evidence/oms-coverage/inventory.tsv.gz), and [summary](evidence/oms-coverage/summary.json)
- [Versioned format](oms-coverage-format.md) and [qualification record](oms-coverage-qualification.md)
- [Offline browser report](evidence/oms-coverage/index.html): download and open
  the file locally, or generate it with the renderer below.
  It is standalone (`file://` works), with no hosted service, dependencies, or network requests.
  No existing UCI Pages workflow, version browser, or published reference path is changed.

## C++ codec reconciliation after CPP-OMS-016

The figures below this section, the archived inventory, the browser report and
the matrices remain the OMS-COVERAGE-001 baseline for the source they record.
They are not regenerated here: the ten qualification receipts are bound to that
source and are rejected for any later C++ codec.

A complete four-language inventory (28,940 evaluations, no errors) was measured
at `89ce9b8` and compared with the baseline cell by cell. Exactly 66 cells
changed, all closed-schema C++ codec `NOT_READY` to `READY`: 44 from
[CPP-OMS-015](task-cpp-oms-015-uninhabited-members.md) and 22 from
[CPP-OMS-016](task-cpp-oms-016-unicode31-strings.md).

| Closed-schema JSON codec | UCI 2.5 | UCI 2.6 |
|---|---|---|
| C++ in the baseline | 643/722 (89.06%) | 646/725 (89.10%) |
| C++ at `89ce9b8` | 676/722 (93.63%) | 679/725 (93.66%) |
| Parity: Rust only | 33 to 0 | 33 to 0 |
| Parity: Rust + C++ only | 261 to 294 | 264 to 297 |

Ada, Rust, Python, every model and API cell, all open-extensions cells and all
other parity buckets are unchanged. The baseline's C++ codec priority rows no
longer apply. No qualification cell is added or altered. See the
[changed cells](evidence/cpp-oms-016-unicode31/coverage-delta.tsv) and
[reconciliation summary](evidence/cpp-oms-016-unicode31/coverage-reconciliation.json);
`scripts/check-cpp-oms-016-coverage.py` repeats the comparison.

## Executive summary

- **Frontend:** all 722 UCI 2.5 and 725 UCI 2.6 globals normalize and resolve to
  the exact expected message identities.
- **Closed model and API:** Ada, Rust, and C++ are each ready for 676/722 and
  679/725. Python is ready for 355/722 and 355/725. The open model and API results
  are lower in all four languages; see the [four release/world matrices](evidence/oms-coverage/matrices.md).
- **Codecs:** Rust admitted every model-ready message in both worlds. C++ admitted
  643/722 and 646/725 closed and 571/722 and 574/725 open. Python admitted every
  Python model-ready message. Portable Ada admitted 290/722 and 288/725 in each
  world; the lossless opt-in profile admitted 409 messages per release/world.
- **Qualification:** ten C++ closed-schema cells have independently checked
  compilation, offline round-trip, and negative-input evidence. No standalone,
  live publication/reception, or verified WSS cell is admitted in this baseline.

## What is measured

The shared frontend loads and validates both pinned release closures. Independent
XML enumeration of direct global `xs:element` declarations agrees exactly with
normalized IR and with each resolved contract identity: **722/722** for UCI 2.5
and **725/725** for UCI 2.6. This measures those pins, not general-purpose XSD
coverage. The records use Clark names (`{namespace-uri}local-name`), release,
world, backend, runtime profile, and evaluation mode as their stable key.

The model and typed API are evaluated together without codecs; each codec profile
is evaluated separately. For Ada, Rust, and C++, model readiness counts the
selected closure and required generated support, including backend preflight;
typed API readiness adds the wrapper boundary. Python runs its actual model/API
and codec renderers in memory. OpenExtensions does not assume known derived types
are exhaustive and does not silently apply closed-world elision. Neither world
adds overlays in this campaign. Percentages are READY divided by **all** globals,
not by the model-ready subset. Ada opt-in glibc 2.41 and glibc 2.41 lossless-v1 are
distinct codec profiles; neither contributes to portable Ada or four-way parity.

The inventory contains **11,576** default backend/message/release/world cells.
Two modes give **23,152** default evaluations; two additional Ada codec profiles
add **5,788**, for **28,940**. No model/API results are copied from codec mode or
deduced from qualification. Batches reuse parsed IR, resolved plans for identical
contracts, and immutable fallback renderability by world/backend when a model
cannot be projected; successful projected evaluations remain independent.

## Reproduce and browse

Use Python 3.11+ and the repository Rust toolchain. Paths printed by the existing
fetchers identify the pinned release roots; the inventory also verifies the
SecurityMarkings includes using the repository's Task 105 pins.

```bash
repo=$(git rev-parse --show-toplevel)
scratch=$(mktemp -d)
uci25=$(bash "$repo/scripts/fetch-pinned-uci-2.5.sh" "$scratch/uci25")
uci26=$(bash "$repo/scripts/fetch-pinned-uci-2.6.sh" "$scratch/uci26")
source=$(git -C "$repo" rev-parse HEAD)
CARGO_TARGET_DIR="$scratch/target" cargo build --release --locked -p ams-gra-codegen-oms
python3 -B "$repo/scripts/oms_coverage.py" \
  --source "$source" --cli "$scratch/target/release/ams-gra-codegen-oms" \
  --uci-2-5 "$uci25" --uci-2-6 "$uci26" --scratch "$scratch/run" \
  --workers 16 --shard-messages 12
python3 -B "$repo/scripts/oms_coverage.py" --uci-2-5 "$uci25" --uci-2-6 "$uci26" \
  --validate "$scratch/run/inventory.json" --reconcile "$scratch/run"
python3 -B "$repo/scripts/render_oms_coverage.py" "$scratch/run/inventory.json" \
  --output "$scratch/index.html" --compact "$scratch/compact"
```

To reproduce the archived source identity, build the commit named by
`generator.commit` in the tracked summary using a clean detached worktree,
use that commit for `--source`, and run today's inventory script; add
`--admit-cpp` to recheck the archived offline artifacts. `--source` is an
operator assertion about the supplied executable, not remote attestation.
The SHA-256 records the binary actually used; it can legitimately differ
across toolchains/build paths. To browse the checked-in baseline offline from
a clone with the receipt and generator commits in its local Git history, pass
the archive to the renderer. No generator or XSD files are needed:

```bash
repo=$(git rev-parse --show-toplevel)
scratch=$(mktemp -d)
python3 -B "$repo/scripts/render_oms_coverage.py" "$repo/docs/evidence/oms-coverage/inventory.json.gz" \
  --output "$scratch/index.html" --compact "$scratch/compact"
```

Offline rendering checks internal archive consistency before writing anything;
it does not independently enumerate the pinned XSDs or regenerate artifacts.
To recheck only the ten admitted C++ receipts without rerunning readiness, use
the pinned roots and the exact executable recorded in the archived inventory:

```bash
python3 -B "$repo/scripts/oms_coverage.py" --uci-2-5 "$uci25" --uci-2-6 "$uci26" \
  --validate "$repo/docs/evidence/oms-coverage/inventory.json.gz" \
  --cli "$scratch/target/release/ams-gra-codegen-oms" --recheck-cpp "$scratch/rechecked"
```

This writes a separate inventory and regenerated artifacts to a new directory
outside the repository. Add `--reconcile` pointing at the original shard directory
to check the archived readiness results against the raw production reports too.

The scratch directory must not already exist and must be outside the checkout.
It retains manifests, raw stdout/stderr, JSON, TSV, and a separate metrics record
of elapsed wall time, worker count, and peak child RSS (Linux KiB; not aggregate
RSS). A failed shard is an execution error, not an unsupported message; completed
shards remain available. The full inventory is manual and not an ordinary PR gate.

## Limits and evidence policy

- An output-only contract is a common API generation probe, not evidence that a
  particular input contract, role, collection of messages, or production service works.
- The planner reports typed capability boundaries such as recursive generated by-value
  graphs, required abstract values without descendants, and open-world abstract
  values separately from malformed configuration, analysis integrity failures,
  and execution failures. This does not implement any previously unsupported construct.
- First blockers are deterministic attribution, not an independent census of every
  construct affecting a message. Additional unsupported declarations are retained
  where available. Fixing a reported first blocker may reveal another.
- `null` means a stage/declaration count was not measured, not zero. Python rendering
  is fail-fast; for a failed render it does not expose a partial renderable declaration
  count. Codec scope is the emitted declarations, not the raw transitive closure.
- Archive admission for C++ independently checks release/world/contract scope,
  exact source identifiers, and regenerated bytes; it does not rerun the old
  compilation or extend to other messages. Every other qualification cell not
  explicitly associated with a verified receipt is **NOT_MEASURED** in this dashboard.
- Codec readiness is at the supported JSON payload boundary, not an envelope/topic
  mapping, deployment, standalone client, security validation, or interoperable
  runtime guarantee. See [backend compatibility](backend-compatibility.md) and
  [schema compatibility](uci-schema-compatibility.md) for the known semantic boundaries.