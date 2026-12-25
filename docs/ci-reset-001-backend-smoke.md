# CI-RESET-001: backend-specific PR smoke, complete main qualification

This is the active CI architecture. CI-SELECT-001/002/003/004 and the PR
artifact reconciliation gate are retired. Their design/evidence documents are
historical, not current PR requirements.

## Pull requests to main

`.github/workflows/pr-smoke.yml` runs on every PR without branch or path
filters. It uses independent GitHub-hosted Ubuntu runners, has read-only
contents access, does not persist checkout credentials, and cancels superseded
runs of that PR. There is no matrix, private executor, shared build state,
secret, or Deep qualification dispatch.

`route`, `ci-contracts`, and `static-validation` can start immediately. Each
selected `smoke-*` job starts after `route` and independently checks out
`github.sha` (the proposed merge). The two validation jobs are mandatory on
every PR: `ci-contracts` runs the inherited workflow contract checks using
full history; `static-validation` runs router/execution tests, OMS completion
inventory controls (which also read historical Git objects), and actionlint.
The final `smoke-complete` job is the
stable required **PR smoke** check. It has no checkout and waits for all seven
dependencies, including skipped ones. It requires valid routing outputs,
success for routing, both validators and each selected lane, and exactly
`skipped` for each unselected lane. See the [parallel smoke qualification
record](oms-ci-005-parallel-pr-smoke.md) for the baseline and review details.

The route job verifies that the checkout is the event merge commit and that
its parents are the event base and PR head. `scripts/pr_smoke.py` uses
`git diff --no-renames --name-only -z BASE MERGE`.
Disabling rename detection deliberately classifies both the deleted source and
added destination. New and deleted files do not need to exist on disk to route.
Invalid paths, undecodable diffs, empty diffs and diff errors select all four
lightweight suites (and syntax validation), never Deep CI.

Rules are applied per path and backend sets are unioned:

| Path | Execution |
| --- | --- |
| `.github/workflows/*.yml`, `*.yaml` | No language by itself; workflow syntax is always validated |
| `docs/**` with `.md`, `.rst`, `.txt`; README/CONTRIBUTING/CHANGELOG; LICENSE, NOTICE | No backend compilation |
| Any `Cargo.toml`, `Cargo.lock`, `rust-toolchain.toml` | All four |
| `crates/backend-python/**`, `python/**`, `tests/fixtures/python-*`, `tests/python-*`, `crates/cli/tests/python_*`, `scripts/check-py*`, `scripts/test-py*`, `scripts/measure-py*` | Python |
| `crates/backend-rust/**`, `crates/runtime-rust/**`, `crates/runtime-api-rust/**`, `crates/runtime-rust-facade-tests/**`, `tests/rust-*`, `tests/fixtures/rust-*` | Rust |
| `crates/backend-ada/**`, `ada/**`, `qualification/ada/**`, `tests/ada-*`, `tests/fixtures/ada-*`, `tests/fixtures/service-generate/codec-ada-*`, `crates/cli/tests/ada_*` | Ada |
| `crates/backend-cpp/**`, `cpp/oms-lacal-runtime/**`, `tests/cpp-codec/**`, `tests/cpp-lacal/**`, `tests/fixtures/cpp-codec/**`, `examples/cpp-uci-client/**`, and owned C++ tests/scripts | C++ |
| Shared IR/frontend/core/CLI, infrastructure scripts, shared fixtures, unknown or ambiguous implementation | All four |
| Mixed backend changes | Union |

Documentation-only and workflow-only runs do not install any language
toolchains. Shared CI script changes qualify all four backends.

## Exact lightweight suites

Run from the repository root (absolute paths are printed in execution logs):

```sh
python3.11 scripts/pr_smoke.py run python
python3 scripts/pr_smoke.py run rust
python3 scripts/pr_smoke.py run ada
python3 scripts/pr_smoke.py run cpp
python3 scripts/check-qualification-cargo.py
```

Every suite builds the debug production CLI with
`cargo build --locked -p ams-gra-codegen-oms --bin ams-gra-codegen-oms`.

* **Python:** verifies Python 3.11; runs
  `cargo test --locked -p ams-gra-oms-backend-python --test models --test codecs -- --nocapture`;
  generates the `python-codec/oam.xsd` model and codec via `service-generate`,
  `python-codec/service.yaml`, `--language python --world closed-schema --with-codec`;
  executes the existing nine independent/adversarial codec tests in
  `crates/backend-python/tests/codec_runtime.py`. Package tests also execute
  model/alias/scalar probes. No pip runtime is required.
* **Rust:** runs exactly `tests::track_matches_golden_and_is_deterministic` and
  `tests::schema_set_matches_dependency_order_golden` with
  `cargo test --locked -p ams-gra-oms-backend-rust --lib NAME -- --exact --nocapture`;
  generates the track fixture with the production `generate` command;
  compiles `tests/pr-smoke/rust_consumer.rs` against that output using
  `rustc --edition=2024 main.rs -o consumer`; executes positive and negative
  bounded-ID checks in the consumer. The Rust lane also runs the standalone
  Cargo dependency preparation smoke from an empty Cargo home.
* **Ada:** runs the same two exact renderer tests in
  `ams-gra-oms-backend-ada`; generates `service-generate/codec-ada-minimal`
  with `service-generate --language ada --world closed-schema --with-codec`;
  compiles `tests/pr-smoke/ada_consumer.adb` against the generated model/codec
  and existing `ada/oms-json-support`. Alire 2.1.1 selects exactly
  `gnat_native=16.1.0` and `gprbuild=26.0.1`; `alr exec -- gnat --version`
  must report **GNAT 16.1.0**, and gprbuild must report 26.0.0, before
  `alr -n build`. One consumer checks decode, encode/decode round-trip,
  optional absence, service metadata, and rejection of missing fields.
* **C++:** runs focused renderer and codec tests, then generates and compiles
  strict C++17 consumers for the registered codec and LA-CAL runtime probes.
  The lane installs Boost.Beast and OpenSSL for the local runtime checks.

Missing tools, zero-test Rust runs, ignored Rust tests, unexpected skips,
missing completion markers, compilation and execution failures are errors.
There are no failure-masking steps. Each language job has a 30-minute timeout
to accommodate cold dependency/toolchain provisioning. No smoke suite
fetches UCI, builds the Sleet server, or invokes whole-workspace tests.

## Main, nightly, manual

`ci.yml` runs on every push to main and `workflow_dispatch` (including a
one-time pre-merge dispatch against this implementation branch). It always
calls complete `deep-ci.yml`, also available nightly/manual. All product
qualification jobs and their commands, both GNAT versions, both Python
versions, pinned real UCI/Sleet and historical regressions remain unchanged.
Main and Deep runner jobs share ten noncancelling `queue: max` lanes,
`oms-main-slot-1` through `oms-main-slot-10`. CI002, the portable benchmark,
UCI pages and trusted dispatch retain their existing shared lanes. The initial
ten-lane placement balances historical job durations from successful run
`41262591658`; it is a scheduling estimate, not a runtime guarantee. Scheduling
takes effect on the next main push after merge; measure actual concurrency and
elapsed completion time from that run, not from a manual pre-merge Deep campaign.

`Main qualification outcome` inspects only `needs.*.result`. A failed,
cancelled or skipped mandatory job makes it fail; it downloads no artifacts
and validates no historical receipts. Product qualification jobs still
publish and check their own substantive evidence.

`CI002 Security Contracts` runs on main, not routine PRs. `scripts/ci002/`,
its authorization tests, the trusted PR signal, and the private-dispatch
authorization workflow are unchanged. The repository activation variable
`OMS_TRUSTED_PR_DISPATCH_ENABLED` must remain false/unset: the signal alone
must not start qualification. Do not enable private PR qualification as part
of this architecture.

## Retired versus preserved

Removed: selector CLI/modules, policy projection modules, CI split-policy
shell entrypoints, PR artifact gate/retry replay, selector-only tests, and
their workflow invocations. Product qualification discovery, adversarial
runner/no-skip controls, owned evidence verifiers, Task 100/101 evidence and
Git trust-boundary tests, real-UCI disjoint-shard checks, and manual benchmark
authorization/reconciliation tests were retained or moved out of selector
test files into discoverable product test files. GNAT compiler placement
guards now reject conditional main qualification rather than require a PR
selector. The generic block reader is `scripts/workflow_text.py`.

`scripts/ci-qualification-inventory.json` is retained **unchanged as historical
data only** because the immutable real-UCI evidence contract lists its bytes
as an input, and manual benchmark trust tests consume its historical record.
It is not loaded by PR routing or main orchestration. Historical hashes,
test-result contracts, product sources and qualification command bodies were
not rewritten to make an obsolete policy pass.

## Required check and next merges

Required status after cutover: **PR smoke**, not `pr-ci-required`, old CI
matrix cells or CI002. Inspect branch protection **and** repository rulesets
using owner-authenticated access; an old required check is a merge blocker,
not an assumed successful check. Hosted validation and the configuration
change are reported in the delivery record.

**Tasks 102–106 (#134, #142, #144, #145, #147) must be reconciled against this
architecture before merging.** Their stacked historical workflow edits must
not restore `ci.yml`'s `pull_request` trigger, selectors, policy projection or
mandatory PR artifact gate. Preserve their product qualifications as main
qualification. This task does not modify those PRs or PERF-009.

## Validation records

Local/hosted observations, exact source identities, elapsed time and actual
runner-minutes are recorded separately at delivery, not inferred from the
initial performance goal. The stopped CI-SELECT-004-A1 controller and its
existing evidence are preserved outside the repository at
`/home/zboll/ci-reset-001-evidence/acceptance-snapshot`; disposable PRs #151
and #152 were closed unmerged. Unrelated campaigns/task processes were not
stopped.