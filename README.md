# ams-gra-codegen-oms

**CI:** PRs run lightweight smoke tests for the changed backend; complete
qualification runs after merge to main (also manual/nightly). The required
PR check is **PR smoke**. See [current CI architecture](docs/ci-reset-001-backend-smoke.md);
CI-SELECT design documents describe the retired architecture.

Task071 adds read-only `service-routes --schema ROOT.xsd --contract SERVICE.yaml`
TSV inventory and optional `--format sleet-toml --service-id ID --service-uuid UUID`
preview. Every derived topic gets a nonempty message binding. Pinned Sleet
permissions authorize both PUB and SUB, not direction-specific least privilege;
only exact OAM messages are supported for TOML. See
[route projection and limitations](docs/task-071-service-route-allowlists.md).

## Semantic schema diff

```sh
ams-gra-codegen-oms schema-diff --before OLD_ROOT.xsd --after NEW_ROOT.xsd
ams-gra-codegen-oms schema-diff --before OLD_ROOT.xsd --after NEW_ROOT.xsd --format tsv
```

Read-only, deterministic normalized-IR change inventory; differences exit successfully.
Repeatable `--before-overlay` and `--after-overlay` options preserve caller order.
This is **not a compatibility guarantee** or dependency-impact analysis.
See [Task 069](docs/task-069-semantic-schema-diff.md) for the stable output contract,
comparison boundary, and pinned UCI evidence.

Schema-driven, multi-language code generation for OMS/UCI services that preserves the existing AMS GRA / OMS Language-Agnostic CAL (LA-CAL) runtime architecture.

> **Status:** the XSD frontend fully normalizes the authoritative UCI 2.5 and
> UCI 2.6 schema sets into semantic IR. This is not a claim of general-purpose
> complete XML Schema support. Ada, Rust, C++, and Python generation remains
> partial; see the [OMS/UCI completion dashboard](docs/oms-coverage.md) for
> pinned four-language readiness and independently demonstrated qualification,
> and [backend compatibility](docs/backend-compatibility.md) for historical
> measurements and backend limitations.

## Quick start

For an application consuming generated Rust APIs with the production LA-CAL
runtime, see the [standalone Rust UCI client](examples/rust-uci-client/README.md)
(UCI 2.5/2.6, typed Log and RDMA subscriptions/publications against pinned Sleet).

Validate a standalone XSD or the root of a local include/import graph:

```bash
cargo run -p ams-gra-codegen-oms -- \
  validate \
  --schema tests/fixtures/codegen-order/root.xsd
```

Generate Ada, Rust, or C++ source under an output directory:

```bash
cargo run -p ams-gra-codegen-oms -- \
  generate \
  --schema tests/fixtures/codegen-order/root.xsd \
  --language ada \
  --output generated/ada \
  --world closed-schema
```

Browse the normalized schema offline, without a language or world selection:

```bash
cargo run -p ams-gra-codegen-oms -- docs \
  --schema tests/fixtures/service-plan/root.xsd \
  --overlay tests/fixtures/service-plan/private-overlay.xsd \
  --output generated/uci-docs
```

Open `generated/uci-docs/index.html` locally; navigation and client-side search
work from `file://` with no server. See [Task 043](docs/task-043-uci-html-type-browser.md).

**UCI HTML Reference:** https://zackboll.github.io/ams-gra-codegen-oms/

The hosted reference offers both UCI 2.5 and UCI 2.6, built from exact pinned
authoritative revisions. No UCI schema source is vendored here. Build the same
Task 043 browser locally with the `docs` command above, or assemble the complete
site with `scripts/build-uci-pages.sh <empty-output-directory>`. See
[Task 045](docs/task-045-uci-pages.md).
The full site is built after relevant changes reach `main`, including this
workflow's initial merge, or on a manual UCI Pages workflow run; ordinary PR CI
tests the code without rebuilding both authoritative releases on every PR.

`--world closed-schema` here is **your assertion** that the supplied schema set
is the complete value-type universe — it is not an inferred default. `generate`
and `coverage` have no default world and fail as a usage error without one; see
[`--world` is required for `generate` and `coverage`](#--world-is-required-for-generate-and-coverage).

Add known private derived types without editing the authoritative root document
by supplying them as repeatable additive overlays:

```bash
cargo run -p ams-gra-codegen-oms -- \
  generate \
  --schema public.xsd \
  --overlay private-extension.xsd \
  --language rust \
  --output generated \
  --world closed-schema
```

See [Additive schema overlays](#additive-schema-overlays).

The accepted model-generation language values are `ada`, `rust`, `cpp`, and
`python`. For standalone Python 3.11+ models:

```bash
cargo run --locked -p ams-gra-codegen-oms -- generate \
  --schema crates/xsd-frontend/tests/fixtures/track.xsd \
  --language python --world closed-schema --output generated/python
python3 -m py_compile generated/python/model.py
```

Python reuses the [PY-001 model backend](docs/task-py-001-python-model-backend.md)
and its bounded subset validation. Both explicit worlds are accepted without
changing their semantics; unsupported constructs (including abstract values)
fail before output files are written. [PY-003](docs/task-py-003-python-service-api.md)
adds authoritative selected-service readiness and typed `service_api.py`
generation beside `model.py`, with injected publish/subscribe adapters.
[PY-004](docs/task-py-004-python-oms-json-codecs.md) adds opt-in `service_codec.py`
for the qualified Boolean/integer/String/enum/concrete Record subset. Codec
readiness is separate from model/API readiness; unqualified members and other
unsupported mappings fail before output. Generated files contain no transport. The
existing three-language coverage inventory remains unchanged.

[PY-005](docs/task-py-005-python-lacal-runtime.md) adds a separate, optional
Python LA-CAL runtime under `python/oms-lacal-runtime`: async OWP/WebSocket
publish/subscribe through explicit generated-codec registrations, with pinned
`websockets==17.2`. Generated files remain transport-independent.

[CPP-OMS-003](docs/task-cpp-oms-003-lacal-runtime.md) adds a separate,
handwritten C++17 LA-CAL runtime under `cpp/oms-lacal-runtime`: the adapter the
unchanged generated `service_api.hpp` forwards to, over Boost.Beast WebSocket
(`owp` subprotocol, verbose OWP 1.0, `ws://` only), with payloads encoded and
decoded by the generated `service_codec.hpp`. Authentic UCI 2.5/2.6 `Log`
publish/subscribe is qualified against the unmodified pinned Sleet.

[CPP-OMS-004](docs/task-cpp-oms-004-float64-position-report.md) adds Float64
to the generated C++ codec (correctly rounded `std::from_chars` decode,
shortest-digit `std::to_chars` encode, `"NaN"`/`"Infinity"`/`"-Infinity"`,
overflow rejected, signed-zero underflow), qualified against the exact-rational
Task 096 oracle. The authentic UCI 2.5/2.6 `PositionReport` is codec READY
(59/59) and its typed publish/subscribe is qualified through the same runtime
and pinned Sleet.

[CPP-OMS-005](docs/task-cpp-oms-005-bounded-ascii-amti-settings.md) adds the
Task 058 bounded-ASCII String profiles to the generated C++ codec (decode
through the model carrier's checked `create`, encode its `value()`; nothing is
restated). The authentic UCI 2.5/2.6 `AMTI_SettingsCommand` is codec READY
(59/59), including the zero-length `EmptyType` `UnassignAll` (present `""` and
absent stay distinct), and its typed publish/subscribe is qualified through the
same runtime and pinned Sleet.

[CPP-OMS-006](docs/task-cpp-oms-006-structured-ascii-file-metadata.md) adds the
27 pinned Task 059 structured-ASCII String profiles (e.g. `FileNameType`,
`IMO_NumberType`, the length-guided `AO_PRF_CodeType`) to the generated C++
codec, again only through the model carrier's `create`/`value()`. Six authentic
messages per release became codec READY (compile smoke only).
[OMS-SLEET-002](docs/oms-sleet-002-offline-file-metadata.md) adds checked named
length-only `hexBinary` codecs. Authentic `FileMetadata` is now codec READY
in UCI 2.5 and 2.6; the optional `SHA_2_Hash` is validated as exactly 32 octets.
This is offline codec support, not Sleet interoperability or acceptance.

[PY-006](docs/task-py-006-uci-header-profiles.md) adds exact checked UCI
schema-version and UUID String carriers, preserving lexical spelling (including
UUID case and nil), and generated JSON String codecs. The OAM UUID special
mapping requires its exact normalized profile, not its name alone. Synthetic
header-profile broker qualification is separate from real-UCI service readiness:
PositionReport, RDMA_InitializeSetup and SubsystemStream remain unsupported.

[PY-007](docs/task-py-007-python-record-inheritance.md) adds pure Record
inheritance using the shared structural projection: each concrete type is one
flattened frozen, slotted, keyword-only dataclass, with inherited and local
members in schema order and flat OMS JSON codecs. Abstract Records are supported
only as ancestry and have no generated class. Abstract value positions, Choice
lowering, Python subclass polymorphism and `$type` substitution remain rejected.

[PY-008](docs/task-py-008-python-float64.md) adds checked named Float64 carriers
and unconstrained direct `float` members, using the shared binary64 range
classifier. Demand-gated standard-library codecs preserve finite bits (including
negative zero), correctly round original JSON number tokens, and use exact OMS
special Strings. Integer syntax/arbitrary precision and duplicate rejection are
unchanged. Float32, Decimal, Binary, Choice and abstract values remain
outside this Python subset; numerical qualification is not complete-UCI readiness.

[PY-009](docs/task-py-009-python-datetime.md) adds checked named DateTime Zulu
carriers (the shared exact effective `.+Z` profile) and unconstrained direct
`xs:dateTime` members. Models and OMS JSON codecs retain XML-whitespace-normalized
lexical spelling, arbitrary fractional precision, long/negative years, hour 24
and the established leap-second contract without `datetime` conversion.
Direct members additionally admit omitted and bounded numeric timezones.
Named unconstrained DateTime, other temporal facets, Time and Duration remain
unsupported. DateTime support is not complete real-UCI service interoperability;
the qualification document records measured successor blockers.

[PY-010](docs/task-py-010-python-visible-ascii.md) adds checked named
visible-ASCII String carriers and lossless OMS JSON String codecs for the exact
shared Task 039 family: lengths `1..20/32/64/81/128/256/480/512/1024` and `2..4`,
with only U+0020–U+007E. Leading, trailing and repeated spaces are significant.
Construction and codec ingress/egress validate exact types without coercion or
normalization, including under `python -O`. Other String profiles, Binary and
field-local constrained Strings remain unsupported. Measured PositionReport
now first blocks on `NATO_SpecialWordsType`; UCI 2.5 SubsystemStream first blocks
on unbounded `SubsystemStreamString`. None of the measured services is READY.

Run
`ams-gra-codegen-oms --help` or a command followed by `--help` for complete
usage. Exit status `0` means success, `2` means invalid command-line usage, and
`1` means schema, code-generation, or filesystem execution failed.

## Why this repository exists

The current public AMS GRA Hello World Starter Kit demonstrates OMS Service integration by connecting directly to Sleet's LA-CAL endpoint with WebSockets, sending OMS WebSocket Protocol (OWP) operations such as `INIT`, `SUB`, and `PUB`, and manually constructing/parsing UCI JSON payloads. That is an excellent interoperability baseline because any language that can speak WebSocket + JSON can participate, but it leaves each language ecosystem to recreate a large amount of repetitive plumbing.

As of **2026-09-16**, we did **not** find a shared, general-purpose code generator in the public AMS GRA Hello World Starter Kit that accepts the UCI XSD schema set and emits strongly typed LA-CAL bindings for Ada/SPARK, Rust, C++, and Python. The Starter Kit documentation instead shows language-agnostic pseudocode that manually constructs OWP frames and JSON. This project is intended to fill that tooling gap.

That statement is deliberately narrow:

- it does **not** mean OMS is hostile to code generation;
- it does **not** mean no OMS implementation generates code;
- the current Rust CAL ecosystem (`rcal`) already demonstrates that UCI types can be generated from XSD;
- OMS also has language-specific CAL interface generation specifications.

The missing capability this project targets is a **shared, language-neutral generation pipeline** suitable for multiple AMS GRA language ecosystems.

## Core architectural decision

We keep the OMS runtime architecture intact and add a build-time generation layer:

```text
                         UCI / OMS XSD
                              |
                              v
                    +-------------------+
                    |   XSD frontend    |
                    +---------+---------+
                              |
                              v
                    +-------------------+
                    | language-neutral  |
                    |    schema IR      |
                    +---------+---------+
                              |
                              v
                    +-------------------+
                    | shared structural |
                    | projection/analysis|
                    +---------+---------+
                              |
          +-------------------+-------------------+
          |                   |                   |
          v                   v                   v
     Ada/SPARK             Rust                 C++
      backend              backend              backend
          |                   |                   |
          v                   v                   v
     generated            generated            generated
     types/codecs         types/codecs         types/codecs
     typed CAL API        typed CAL API        typed CAL API
          |                   |                   |
          +-------------------+-------------------+
                              |
                 small handwritten runtimes
                              |
                       OWP / WebSocket
                       JSON on the wire
                              |
                              v
                            Sleet
                              |
                           LA-CAL
                              |
                             ASB
```

The generator is therefore **not a replacement for Sleet, LA-CAL, OWP, WebSockets, JSON, UCI, or the OMS CAL boundary**. It is a developer-tooling layer above them.

## What stays exactly the same

### Sleet remains the LA-CAL server

Services still connect to the Sleet LA-CAL endpoint. Existing Sleet deployments do not need to understand whether a client was handwritten or generated.

### WebSocket remains the transport exposed to LA-CAL clients

The generated client APIs ultimately use the same WebSocket endpoint and lifecycle as a manually written LA-CAL client.

### OWP remains the protocol

Operations such as `INIT`, `SUB`, `PUB`, message delivery, unsubscribe, errors, and connection lifecycle remain OWP concerns. The generated API hides string construction from application code; it does not invent a replacement protocol.

### JSON remains the LA-CAL payload representation

Generated codecs produce and consume the same OMS/UCI JSON expected by the existing LA-CAL implementation. There is no new binary wire format and no DDS dependency in the runtime path.

### UCI XSD remains authoritative

This project does not create a competing IDL. The UCI/OMS schema set remains the source of truth. The IR is a compiler-internal normalized representation derived from that authoritative schema.

### The CAL abstraction boundary remains intact

OMS Services continue to depend on the CAL abstraction rather than directly depending on an ASB transport implementation. This project improves how application code reaches that boundary; it does not move the boundary.

### Existing manual clients remain compatible

Generated and handwritten clients can coexist. No Sleet-side migration is required.

### MEL and high-rate sensor-data paths are unaffected

This repository targets OMS/UCI CAL messaging. It does not replace AMS GRA MEL interfaces or attempt to move raw/high-bandwidth sensor traffic into LA-CAL.

## What changes

The change is in **developer experience and build-time assurance**.

Instead of application code doing this conceptually:

```text
open websocket
format INIT string
format SUB string
construct JSON object with schema field names
serialize JSON
format PUB string
parse MSG string
parse JSON
manually validate expected fields
```

application code should eventually look like this:

```ada
Publisher.Publish
  ((Latitude  => ...,
    Longitude => ...,
    Altitude  => ...));
```

or:

```rust
publisher.publish(PositionReport { /* typed fields */ }).await?;
```

The generator is responsible for producing the repetitive schema-specific pieces:

- language-native UCI data types;
- enumerations and constrained scalar wrappers;
- optional/repeated-field representations;
- schema-derived validation;
- JSON serialization/deserialization glue;
- UCI qualified-name and message metadata;
- typed publish/subscribe wrappers;
- deterministic generated-file manifests;
- source/schema version provenance;
- eventually service-contract helpers and compatibility reports.

A small handwritten runtime per language remains responsible for the stable protocol machinery:

- WebSocket connection management;
- OWP framing and state machine;
- initialization/handshake;
- subscription lifecycle;
- publish/receive dispatch;
- error mapping;
- reconnect/backoff policy where appropriate;
- TLS/authentication integration where required.

This separation keeps schema churn out of the runtime and keeps transport/protocol code out of generated files.

## Why a language-neutral schema IR

A direct `XSD -> Ada`, `XSD -> Rust`, and `XSD -> C++` design would create three independent schema interpreters. They would inevitably disagree about edge cases such as namespace resolution, inheritance, anonymous types, `choice`, cardinality, restrictions, and schema evolution.

Instead, this repository introduces one semantic normalization pipeline:

```text
XSD documents
    |
    v
parse XML/XSD syntax
    |
    v
resolve imports/includes/QNames
    |
    v
normalize XSD semantics
    |
    v
classify OMS/UCI message roles
    |
    v
validate invariants
    |
    v
Schema IR
    |
    +----> Ada/SPARK backend
    +----> Rust backend
    +----> C++ backend
    +----> Python backend (bounded model + typed service API)
    +----> offline HTML type browser (docs)
    +----> schema-diff / lint tools (planned)
```

The IR is **not another public interface standard** and is **not serialized onto the mission network**. It is an internal compiler representation.

The important rule is:

> XSD-specific complexity is resolved once, before any language backend runs.

Backends should not need to understand XML Schema syntax. They should consume normalized semantic concepts such as:

- qualified names and namespaces;
- scalar aliases;
- enumerations;
- records/complex types;
- inheritance/extension;
- choices/unions;
- field cardinality;
- optionality and nillability;
- numeric/string/list restrictions;
- publishable-message classification;
- documentation and source provenance.

See [docs/ir.md](docs/ir.md) for the initial IR model.

## Why not DDS IDL?

DDS inspired the developer experience we want: define types once, generate strongly typed language APIs, and keep serialization details out of application code.

But replacing the OMS/UCI model with DDS IDL would introduce a second authoritative type system and could bypass the CAL/ASB abstraction that AMS GRA/OMS intentionally preserves.

The goal here is therefore:

```text
DDS lesson:       schema -> generated typed APIs
OMS implementation: UCI XSD -> generated typed LA-CAL APIs
```

not:

```text
UCI XSD -> convert to DDS IDL -> make DDS the application API
```

A DDS-backed ASB could still be explored independently in the future without changing generated application APIs, because the CAL boundary remains preserved.

## Repository layout

```text
ams-gra-codegen-oms/
├── crates/
│   ├── ir/                # Language-neutral semantic schema model
│   ├── xsd-frontend/      # XSD loading, resolution, normalization into IR
│   ├── codegen-core/      # Backend contract, generated-file model, Service Plan
│   ├── service-contract/  # Portable Service Contract v0.1 parsing and IR
│   ├── backend-ada/       # Ada/SPARK generator
│   ├── backend-rust/      # Rust generator
│   ├── backend-cpp/       # C++ generator
│   ├── cli/               # ams-gra-codegen-oms command-line driver
│   ├── runtime-api-rust/  # Stable Rust adapter traits used by generated code
│   ├── runtime-rust/      # Rust LA-CAL runtime over pinned sleet-client
│   └── runtime-rust-facade-tests/  # Test-only: generated facade -> runtime
├── cpp/
│   └── oms-lacal-runtime/ # Handwritten C++17 LA-CAL runtime (CPP-OMS-003)
├── docs/
│   ├── architecture.md
│   ├── ir.md
│   ├── compatibility.md
│   ├── service-contract-integration.md
│   ├── roadmap.md
│   ├── references.md
│   └── adr/
├── examples/
│   └── minimal/
└── .github/workflows/
```

### Continuous integration

- **Fast CI** (`ci.yml`): the blocking PR check. It runs once per PR head, and
  a newer push to the PR cancels the older run. It is deterministic and local:
  Rust, GNAT/Ada, strict generated C++, generated facades and codecs through
  mock OWP, and the runtime crates at the Rust 1.95.0 floor. It never downloads
  real UCI and never builds Sleet.
- **Deep CI** (`deep-ci.yml`): runs after merge to `main`, nightly, and on
  demand. It covers the pinned real UCI 2.5/2.6 inventories, the real-UCI
  generated-code compile at 1.95.0, and the runtime against unmodified pinned
  Sleet.

Deep CI keeps every one of these checks; they just run after merge instead of
on each PR. See [CONTRIBUTING](CONTRIBUTING.md#continuous-integration-fast-ci-and-deep-ci)
and [Task 055](docs/task-055-ci-fast-deep-split.md).

## Proposed generated/runtime split

The long-term product should have two kinds of artifacts.

### Generated, schema-version-specific artifacts

Regenerated whenever the authoritative UCI schema changes:

```text
UCI 2.5 schema
   |
   +--> generated Ada/SPARK UCI model
   +--> generated Rust UCI model
   +--> generated C++ UCI model
```

### Small, stable handwritten runtimes

Changed only when OWP/LA-CAL behavior changes:

```text
oms_ada runtime
oms_rust runtime
oms_cpp runtime
```

The generator backends target the public contracts of those runtimes. This avoids regenerating or duplicating WebSocket/OWP machinery for every UCI message type.

## SPARK-specific objective

The Ada backend should be designed so that as much generated schema logic as practical can be used in SPARK:

```text
mission algorithm
      |
 generated SPARK-friendly UCI types
      |
 generated validation/contracts
      |
 ================================
 trusted / non-SPARK boundary
 ================================
      |
 Ada LA-CAL runtime
 WebSocket / TLS / JSON machinery
      |
    Sleet
```

The goal is not to pretend the network stack is formally verified. The goal is to make the mission-domain data model, constraints, and application logic easier to reason about while keeping the unavoidable runtime boundary explicit.

## Command-line interface

The CLI exposes schema-set validation and source generation:

```text
ams-gra-codegen-oms validate \
  --schema /path/to/root.xsd

ams-gra-codegen-oms generate \
  --schema /path/to/root.xsd \
  --language ada \
  --output generated/ada \
  --world closed-schema

ams-gra-codegen-oms generate \
  --schema /path/to/root.xsd \
  --language rust \
  --output generated/rust \
  --world open-extensions

ams-gra-codegen-oms coverage \
  --schema /path/to/root.xsd \
  --world closed-schema

ams-gra-codegen-oms service-plan \
  --schema /path/to/root.xsd \
  --contract /path/to/service.yaml

ams-gra-codegen-oms service-check \
  --schema /path/to/root.xsd \
  --contract /path/to/service.yaml \
  --language rust \
  --world closed-schema

ams-gra-codegen-oms service-generate \
  --schema /path/to/root.xsd \
  --contract /path/to/service.yaml \
  --language rust \
  --world closed-schema \
  --output generated/service

ams-gra-codegen-oms generate \
  --schema /path/to/public-root.xsd \
  --overlay /path/to/private-extension.xsd \
  --language cpp \
  --output generated/cpp \
  --world closed-schema
```

Generation completes schema loading, validation, backend generation, and
generated-path validation before writing any file. Existing generated files may
be overwritten; unrelated files are retained. Files written before a later I/O
failure are not rolled back.

### `--world` is required for `generate` and `coverage`

A complete schema *file* set does not prove a complete *type* universe: XSD
derivation is open by default, so an instance may select an externally declared
derived type. The generator cannot decide that from schema content, and it
refuses to guess — so `generate` and `coverage` require an explicit `--world`,
with **no default**. Omitting it is a usage error (exit code 2).

- `--world closed-schema` — you **assert** that the supplied schema set contains
  every concrete type that may legally inhabit an abstract value. This is a
  claim about your deployment, not something schema loading can verify. Under
  it, known concrete descendants of an abstract value are treated as exhaustive
  and lowered to a closed sum, and an abstract value with zero known descendants
  is treated as genuinely uninhabited.
- `--world open-extensions` — external or private derived types may exist
  outside the supplied schema set. Known descendant sets are never assumed
  exhaustive, so every abstract structural **value** position fails closed with
  a diagnostic instead of being represented by a sum that might be incomplete.
  No placeholder value is invented. Abstract types used only as inheritance
  ancestry are unaffected, and ordinary concrete values generate identically.

If you need open-extension types to actually generate, the supported route today
is to add the private derived-type schema to the generation schema set (same
target namespace) and use `--world closed-schema`. Since Task 029 that no longer
requires editing the root document: see
[Additive schema overlays](#additive-schema-overlays) and
`docs/adr/0004-open-extension-points.md`. Runtime-polymorphic open extensions
are not implemented.

`validate` takes no `--world`: schema validity is independent of generation
policy.

### Additive schema overlays

`validate`, `coverage`, and `generate` accept a repeatable `--overlay PATH`:
an additional top-level schema document loaded into the same normalized schema
set as `--schema`.

```text
ams-gra-codegen-oms generate \
  --schema public.xsd \
  --overlay private-extension.xsd \
  --language rust \
  --output generated \
  --world closed-schema
```

- **Repeatable.** Pass `--overlay` as many times as needed. Overlays are applied
  in command-line order, which is the deterministic composition input; they are
  never sorted by filesystem path, because absolute paths vary by machine.
- **Additive only.** An overlay may add declarations and may derive from types
  declared in the root or in an earlier overlay. It may not replace, override,
  mutate, or remove an existing declaration.
- **Same target namespace.** Every top-level overlay must declare the same
  `targetNamespace` as the root, or loading fails with an explicit overlay
  namespace-mismatch diagnostic. An accepted overlay's own `xs:include` and
  `xs:import` dependencies then follow the ordinary loader rules.
- **Duplicates are errors.** A qualified name declared twice — root versus
  overlay, or overlay versus overlay — fails existing duplicate validation.
  There is no precedence and no "last overlay wins".
- **The root stays authoritative** for schema version, namespace presentation
  metadata, and initial declaration order. Files reachable through more than one
  route are loaded once, by canonical path.
- **Overlays never choose a world.** Supplying a private descendant does not
  select `closed-schema` or relax `open-extensions`; under `open-extensions`,
  known descendants still are not treated as exhaustive.

This is the current preferred mechanism for supplying known private extension
types against a pinned public root such as the authoritative UCI schema. It is
build-time schema composition, **not** a runtime extension registry: no runtime
type registration, unknown-subtype representation, or `xsi:type` dispatch is
implemented.

### Service Contract planning

A portable AMS GRA Service Contract is a first-class generator input. The
read-only `service-plan` command joins one to a normalized schema set:

```text
ams-gra-codegen-oms service-plan \
  --schema tests/fixtures/service-plan/root.xsd \
  --contract tests/fixtures/service-plan/service.yaml
```

```text
service contract valid
contract version: 0.1
service: Contract Codegen Test
kind: service
contract uci schema version: 2.5
schema root version: 000.1.0
capabilities: (omitted by contract)

functions: 1
exchange occurrences: 2
oms message exchanges: 2
unique uci messages: 2
selected type closure: 5

mission-data / position-input
  input PositionReport
  topic: mission.position-report
  resolved: {urn:test}PositionReport

mission-data / observation-output
  output ObservationMeasurementReport
  topic: mission.observation-measurement-report
  resolved: {urn:test}ObservationMeasurementReport
```

- **The contract owns interface semantics; the XSD owns type identity.** The
  contract states which functions and exchanges exist, with direction,
  mandate, topic, and timing. The schema states which messages exist, their
  qualified names, payload types, and transitive type graphs. The Resolved
  Service Plan owns only the join.
- **Exact message resolution.** Contract message names resolve by exact
  local-name equality. Zero matches fail; more than one fails as ambiguous
  with the candidate qualified names listed. There is no case folding, affix
  matching, fuzzy matching, or first-match-wins.
- **Non-UCI exchanges are preserved.** `data_transfer`, `special_signal`,
  `security_exchange`, and `non_oms_message` are kept verbatim, never resolved
  against the schema, and never a cause of failure.
- **Contract order is preserved.** Functions and exchanges keep author order.
  `ServicePlan::selected_messages()` separately exposes the deduplicated
  message selection in first-occurrence order.
- **Writes nothing, and takes no `--world`.** Contract validity and
  message/type resolution are independent of the `closed-schema` /
  `open-extensions` policy.

Contract `standards.uci_extension_schemas` entries are logical **identifiers**,
not paths, so each is mapped explicitly:

```text
ams-gra-codegen-oms service-plan \
  --schema public.xsd \
  --contract service.yaml \
  --extension ext-a-1.0=/path/private-a.xsd \
  --extension ext-b-2.0=/path/private-b.xsd
```

The supplied set must match the declared set exactly — a missing mapping, an
undeclared mapping, and a duplicate identifier all fail — and the Task 029
overlay loader receives the paths in **contract** declaration order, not
command-line order.

### Service Contract backend readiness

`service-plan` answers **what** a contract selects. `service-check` answers
**whether** one backend, under one generation world, can render that selected
UCI type model:

```text
ams-gra-codegen-oms service-check \
  --schema root.xsd \
  --contract service.yaml \
  --language rust \
  --world closed-schema
```

```text
service contract valid
service: Readiness Ready
language: rust
generation world: closed-schema

selected oms messages: 1
renderable selected oms messages: 1
selected type closure: 1
renderable selected types: 1
status: READY
```

- **Requires `--language` and `--world`, with no default.** Readiness is
  backend- and world-specific, so `service-check` requires both — exactly the
  options `service-plan` refuses, because planning is neither.
- **Only the selected closure is measured.** An unrenderable UCI declaration
  the contract does not select does not make the service unready. A contract
  can be READY against a schema set whose full-schema `generate` fails; that
  asymmetry is the reason contract-selected generation is worth building.
- **READY covers generated support too (Task 056).** A selected abstract
  structural value is generated as a closed sum over its concrete descendants
  (closed-schema). The contract did not select those descendants, so they are
  never counted as selected types, but `service-generate` emits them, so every
  one must render. When the projection has any, the report adds
  `generated support types: N` / `renderable generated support types: M`
  after the selected lines, and lists blockers under
  `unsupported generated support types:` in schema order. A service whose
  projection has no generated support prints exactly the pre-Task-056 report.
  See [Task 056](docs/task-056-generated-support-readiness.md).
- **XML Schema `duration` (Task 057).** A named zero-facet `xs:duration` (UCI
  `DurationType`) or a direct unconstrained `xs:duration` member is generated
  as a checked lexical carrier in Ada, Rust and C++. It stores the collapsed
  spelling and offers no arithmetic or ordering, and it is NOT Ada `Duration`
  or `std::chrono`. The Rust codec encodes it as a JSON string.
  `xs:time` and constrained Duration remain unsupported. See
  [Task 057](docs/task-057-duration-support.md).
- **Non-UCI exchanges require no UCI type model.** A contract with zero OMS
  Message exchanges is vacuously ready.
- **READY includes the service API wrapper (Task 047).** A contract whose IDs
  cannot form safe wrapper names in the requested language is NOT READY, on a
  separate `service api boundary:` line; selected-type counts are unaffected.
- **Deterministic blockers.** Unsupported selected types are listed in schema
  declaration order with qualified names; blocked selected messages are listed
  in contract first-occurrence order, each with one first blocker. A message
  selected by several exchanges is reported once.
- **Current capability only.** No hypothetical feature family is enabled, so
  there is no "ready if X were implemented" verdict.
- **Same extension mapping.** `--extension ID=PATH` behaves exactly as in
  `service-plan`; there is no raw `--overlay`.
- **Exit status.** `0` READY, `1` NOT READY (the full report is still written
  to stdout), `2` usage error — usable directly as a CI gate.

Neither command writes generated code. READY means a backend *could* render the
selection, not that any service source has been generated yet.

### Contract-selected type generation

The three contract commands answer three separate questions:

| Command | Question |
| --- | --- |
| `service-plan` | **what** the contract selects |
| `service-check` | **whether** that selection is renderable today |
| `service-generate` | **emit** the selected UCI type model and typed service API wrapper, after readiness succeeds |

```text
ams-gra-codegen-oms service-generate \
  --schema root.xsd \
  --contract service.yaml \
  --language rust \
  --world closed-schema \
  --output generated/service
```

```text
service contract valid
service: Selected Generation Both
language: rust
generation world: closed-schema

selected oms messages: 2
contract-selected types: 5
generated support types: 0
projected schema types: 5
generated model files: 1
generated service api files: 1
generated 2 file(s)
output: generated/service
```

- **Readiness is the gate.** Task 031 readiness runs first. If the selection is
  NOT READY the same report `service-check` prints goes to stdout, no backend
  is invoked, no output directory is created, no file is written, and the
  command exits 1.
- **Only the selection is emitted.** Unrelated schema declarations are absent,
  so a schema set whose full-schema `generate` fails can still generate a
  contract's selected model. Helper emission follows the projected model too:
  an unselected unbounded field contributes no unbounded sequence helper.
- **Contract-selected types and generated support types are reported
  separately.** The contract selects the former. The latter exist only because
  generated representation needs them — most importantly the Task 024
  closed-sum concrete descendants of a selected abstract structural value,
  which the contract never named. Support types are never presented as
  contract selections.
- **Type order follows the schema, not the contract.** Reordering a contract's
  exchanges while selecting the same messages produces byte-identical *model*
  files. (The service API wrapper, below, deliberately follows contract order.)
- **Same extension mapping.** `--extension ID=PATH` and contract-ordered
  overlay composition behave exactly as in `service-plan`; there is no raw
  `--overlay`.
- **Exit status.** `0` generated, `1` NOT READY / projection / filesystem
  error, `2` usage error.

### Typed service API wrappers

Beside the model, `service-generate` emits one wrapper entrypoint —
`service_api.rs`, `service_api.hpp`, or `service_api.ads` — with one scope per
contract function and per exchange occurrence, in contract order:

```rust
pub mod service_api {
    pub const SERVICE_NAME: &str = "example-service";

    pub mod function_position_input_example {
        pub const ID: &str = "position-input-example";

        pub mod exchange_position_report_input {
            pub const KIND: &str = "oms_message";
            pub const DIRECTION: &str = "input";
            pub const TOPIC: &str = "PositionReport";
            pub type Payload = super::super::super::model::PositionReportMT;
        }
    }
}
```

- **Every exchange occurrence, all five kinds.** Two exchanges that select the
  same UCI message stay two endpoints. Only OMS Message exchanges get `TOPIC`
  and a `Payload` bound to the generated payload type; the four non-UCI kinds
  carry `ID`/`KIND`/`DIRECTION`/`MANDATE` only.
- **Names come from contract IDs, never human names**, behind fixed
  `function_`/`exchange_` prefixes. IDs that normalize to the same identifier
  (`foo-bar` / `foo_bar`) fail closed: `service-check` reports NOT READY on a
  separate `service api boundary:` line, and nothing is written.
- **A zero-OMS service** produces zero model files and exactly one wrapper.
- **Ordinary `generate` never emits a wrapper.**

**Typed publish/subscribe façade (Task 048).** Each OMS Message exchange also
gets exactly one direction-safe operation: an `output` exposes Publish taking
exactly its `Payload`, an `input` exposes Subscribe taking a handler for
exactly its `Payload`. The application passes no topic, message name,
namespace, or group; the operation forwards those to an adapter the
application injects:

```rust
output_endpoint::publish(&mut runtime, &payload);
input_endpoint::subscribe(&mut runtime, |message: &input_endpoint::Payload| { /* typed */ });
```

Calling the wrong operation, publishing another type, or registering a
handler for another type is a compile error in Rust, C++, and Ada. The
adapter chooses its own result, error, and subscription-token types.

**The generated wrapper itself still does no communication.** It sends,
receives, encodes, decodes, dispatches, and connects to nothing. See
[Task 047](docs/task-047-service-api-wrappers.md) and
[Task 048](docs/task-048-publish-subscribe-facade.md).

**Rust LA-CAL runtime (Task 049).** The Rust adapter traits live in the tiny
`ams-gra-oms-runtime-api` crate, and a generated Rust wrapper re-exports them.
Compile `service_api.rs` with that crate available (for example, as a Cargo
dependency of the crate that owns the generated file). The handwritten
`ams-gra-oms-runtime-rust` crate implements the traits over the pinned public
Sleet `sleet-client`, so the same generated calls now reach a real LA-CAL
server:

```rust
let mut runtime = SleetRuntime::connect(
    RuntimeConfig::new("ws://127.0.0.1:9000", "my-service", "002.5.0"),
    codecs, // OmsJsonCodec<P> implementations (generated by --with-codec, Task 050)
)?;
let subscription = input_endpoint::subscribe(&mut runtime, |m: &input_endpoint::Payload| { /* typed */ })?;
output_endpoint::publish(&mut runtime, &payload)?;
subscription.unsubscribe()?;
runtime.close()?;
```

The runtime owns the OMS JSON global-element wrapper, subscription IDs, OWP
framing through `sleet-client`, `MSG` dispatch, and runtime events. A
non-verbose connection means `Ok` indicates the frame was sent, and a server
`-ERR` arrives later as an event. There are no Ada or C++ runtimes yet. See
[Task 049](docs/task-049-rust-la-cal-runtime.md).

**Duplicate-member ingress policy (Task 077).** `RuntimeConfig::new` keeps
legacy last-member-wins JSON parsing. Opt in per connection with
`.with_duplicate_member_policy(DuplicateMemberPolicy::Reject)` to reject repeated
decoded names within any object before codec/handler dispatch. Rejection emits
`SubscriptionDecodeError` with `MessageDecodeError::DuplicateMember`, while the
subscription stays active. This receiver policy is not CAL/XSD validation or
expanded-QName collision detection. See
[Task 077](docs/task-077-duplicate-member-ingress.md).

**Generated Rust OMS JSON codecs (Task 050).** Add `--with-codec` to
`service-check` and `service-generate` (Rust) and the generator also emits
`service_codec.rs`, mounted by `service_api.rs` as `service_codec`, with one
`OmsJsonCodec<P>` impl per unique selected payload, so no codec is written by
hand:

```rust
let mut runtime = SleetRuntime::connect(config, service_api::service_codec::ServiceCodec)?;
```

The codec follows OMSC-SPC-013 Rev B §6.1 (XSD member names, exact enum
wire values, one-member Choices, `$type` on closed abstract values,
`"NaN"`/`"Infinity"`/`"-Infinity"`), rejects unknown/missing/invalid members,
and builds every value through the generated model's checked constructors.
The real UCI 2.5 `PositionReport` round-trips through unmodified Sleet as a
typed `PositionReportMT`. Without the flag all output is unchanged. See
[Task 050](docs/task-050-rust-oms-json-codecs.md).

**C++ OMS JSON codec (CPP-OMS-001, CPP-OMS-002, CPP-OMS-004, CPP-OMS-005, CPP-OMS-006).** `--language cpp --with-codec`
emits a separate, standard-library-only `service_codec.hpp` with typed
`encode_<Payload>` / `decode_<Payload>` functions returning `CodecResult<T>`,
for: Boolean, integral, plain String, enumeration and concrete Record (required,
optional and repeated members) plus, since CPP-OMS-002, the UUID, schema-version,
visible-ASCII, whitespace-visible and NATO-special-words String profiles, named
`DateTimeZulu` / `Duration` and direct `xs:dateTime` / `xs:duration`,
unconstrained `xs:hexBinary`, and required-single Choices. The authentic pinned
UCI `Log` message is READY in both UCI 2.5 (42 selected types, 41/41 codec
declarations) and UCI 2.6 (44, 43/43). Since CPP-OMS-004, named Float64
(unconstrained or bound-only) and direct unconstrained `xs:double` are
supported and the authentic `PositionReport` is READY in both releases (60
selected types, 59/59). Since CPP-OMS-005, the Task 058 bounded-ASCII String
profiles are supported and the authentic `AMTI_SettingsCommand` is READY in both
releases (61 selected types, 59/59). Since CPP-OMS-006, the Task 059
structured-ASCII String profiles are supported too. CPP-OMS-009A adds checked
alternating-ASCII and IPv6 profiles. OMS-SLEET-002 adds checked named length-only
`xs:hexBinary`, making `FileMetadata` READY (50/50 in UCI 2.5, 52/52 in UCI 2.6).
CPP-OMS-010 adds named unconstrained and bound-only Float32 and direct
unconstrained `xs:float`. It rounds the original token directly to binary32;
22 additional messages in each pinned release are codec READY offline.
CPP-OMS-012 supports present optional and bounded/unbounded repeated Choice
alternatives. The selected branch still has exactly one JSON key; a selected
zero-minimum array keeps its key even when empty, and a selected but disengaged
optional alternative is rejected rather than encoded ambiguously. This brings
both pinned releases to 545 codec-ready messages offline.
CPP-OMS-013 adds the checked named `TimeZulu` profile (including UCI `TimeType`)
as a JSON string. It preserves the validated spelling after XML whitespace
collapse. This brings offline codec readiness to 571/722 for UCI 2.5 and
574/725 for UCI 2.6; it does not establish broker interoperability.
CPP-OMS-014 adds closed-schema abstract values: the selected concrete object
carries `"$type"`, and only the alternatives of the generated closed sum are
accepted. Offline readiness is now 643/722 for UCI 2.5 and 646/725 for UCI 2.6.
CPP-OMS-015 omits optional members of uninhabited abstract types, and
CPP-OMS-016 admits the three exact Unicode 3.1 String profiles. Offline
readiness is now 676/722 and 679/725, every model-ready message.
Direct `xs:time` and named Time outside the exact `TimeZulu` profile remain
unsupported. Field-local constrained direct floating members, other String
restrictions, unsupported Binary restrictions/encodings, unsupported Choice
shapes, other uninhabited abstract occurrences and derived types substituted for
a concrete declared type remain outside the codec subset. Rejections
write no files; successful generation leaves the model and service API headers
byte-identical with and without the flag. See
[CPP-OMS-001](docs/task-cpp-oms-001-cpp-oms-json-codecs.md),
[CPP-OMS-002](docs/task-cpp-oms-002-real-log.md),
[CPP-OMS-004](docs/task-cpp-oms-004-float64-position-report.md),
[CPP-OMS-005](docs/task-cpp-oms-005-bounded-ascii-amti-settings.md),
[CPP-OMS-006](docs/task-cpp-oms-006-structured-ascii-file-metadata.md),
[CPP-OMS-010](docs/task-cpp-oms-010-float32.md),
[CPP-OMS-012](docs/task-cpp-oms-012-choice-occurrence.md),
[CPP-OMS-013](docs/task-cpp-oms-013-time-zulu.md),
[CPP-OMS-014](docs/task-cpp-oms-014-polymorphic-values.md),
[CPP-OMS-015](docs/task-cpp-oms-015-uninhabited-members.md), and
[CPP-OMS-016](docs/task-cpp-oms-016-unicode31-strings.md).

**hexBinary (Task 052).** Schema IR keeps each Binary value's XSD lexical
primitive (`xs:hexBinary`) as provenance separate from its value kind, resolved
through named restrictions. The generated model still stores bytes
(`Vec<u8>` / named wrapper); the generated Rust codec writes a canonical
uppercase hex JSON string and reads any XML Schema hexBinary lexical form
(either case, whiteSpace collapse), rejecting odd lengths, non-hex characters,
and non-string JSON. Binary with unknown provenance and `base64Binary` still
fail closed. The real UCI 2.5 `SubsystemStream` round-trips through
unmodified Sleet with a hexBinary value. See
[Task 052](docs/task-052-hexbinary-provenance-codec.md).

**Constrained Binary (Task 053).** A NAMED Binary restriction with only
`length`/`minLength`/`maxLength` (counted in octets) is a checked carrier in
all three backends: Rust `T::new(Vec<u8>) -> Option<T>`, C++
`T::create(std::vector<std::uint8_t>) -> std::optional<T>` with a copy-only
lifecycle, and Ada `Create`/`Value` over a private type whose default
initialization raises. One shared `codegen-core` classifier decides the
octet domain for every backend, coverage, readiness, and the Rust codec,
which validates decoded bytes through the generated constructor.
Unconstrained Binary output is byte-identical. Direct field-local Binary
facets, Binary patterns, and `base64Binary` stay fail-closed. Every real UCI
2.5/2.6 constrained Binary declaration is now model renderable. See
[Task 053](docs/task-053-constrained-binary-carriers.md).

**Reserved member identifiers (Task 054).** A Record field or Choice
alternative whose ordinary generated identifier is a target reserved word gets
one fixed escape: `Field_` for Record fields, `Alternative_` for Choice
alternatives (Ada `Range` -> `Field_Range`, Rust `type` -> `field_type`, C++
`operator` -> `field_operator`, Rust variant `Self` -> `AlternativeSelf`).
Only reserved words are escaped; malformed names and post-remap collisions
still fail closed (no suffixes, hashing, or counters). Schema IR and wire
names are unchanged: the Rust codec still encodes `"Type"`. Every reserved
structural member in UCI 2.5/2.6 is now renderable. See
[Task 054](docs/task-054-member-identifier-remapping.md).

**Member QNames (Task 051).** Schema IR keeps each local element's effective
target namespace (`elementFormDefault` plus local `form`), separately from its
local name and its type. Host models still name fields from the local name.
The codec keys members from the element's own QName: OAM gives `Count`, a
qualified extension namespace gives `{urn:test}Count`, and `$type` gives
`{urn:shape}BoxShape`. So a qualified single-namespace extension service
gets a generated codec. An unqualified local element has no specified OMS
JSON spelling and fails closed. See
[Task 051](docs/task-051-member-qname-provenance.md).

Compatibility is defined by `contract_version`, not by repository SHA. The
baseline is `zackboll/ams-gra-service-contract`
`4ea5be8dd36e9695bd58f2c36c6b3dd8075de249`, `contract_version: 0.1`. OMS
profile conformance and contract completion remain owned by that project: no
profile engine was ported, and nothing here infers Capabilities, groups
functions, generates topics, or regenerates Section 3.3 topology.

See `docs/service-contract-integration.md` and
`docs/adr/0005-service-contract-codegen-plan.md`.

## First implementation milestone

The first meaningful vertical slice should be deliberately small:

1. load a controlled XSD fixture;
2. resolve namespaces and named types;
3. normalize enums, scalar restrictions, records, optional fields, and bounded sequences into IR;
4. validate IR invariants;
5. generate one equivalent message model in Ada, Rust, and C++;
6. round-trip the same JSON fixture through each generated language implementation;
7. verify that a generated client still interoperates with the unmodified Sleet LA-CAL endpoint.

Only after that slice is stable should support expand to the full UCI schema surface.

## Non-goals

This project does **not** initially aim to:

- replace Sleet;
- replace LA-CAL;
- define a new ASB;
- replace OWP with a new protocol;
- replace JSON with a binary serialization;
- replace UCI XSD with a new IDL;
- generate AMS GRA MEL interfaces;
- make a claim of OMS compliance solely because code was generated;
- vendor the authoritative UCI/OMS standards into this repository;
- reimplement the Service Contract project's OMS profile engine or
  completion-assistant tooling. A portable contract is consumed here, never
  authored, completed, or inferred.

## Source provenance and standards handling

The generator should consume an externally supplied, versioned UCI/OMS schema tree rather than silently embedding a private copy. Every generated output should record:

- generator version/commit;
- schema version;
- schema-set digest;
- backend version;
- generation options.

This makes generated code auditable and reproducible.

## References

See [docs/references.md](docs/references.md). The key public references used for this initial architecture are:

- AMS GRA Hello World Starter Kit — Overview and Terminology
- AMS GRA Hello World Starter Kit — How to Build an OMS Service
- UCI Standard public repository
- OMS Standard public repository
- Rust `rcal` documentation showing XSD-generated UCI types

## License

Apache-2.0. See [LICENSE](LICENSE).
