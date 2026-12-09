# CPP-OMS-014R3 — qualification against the corrected cumulative Sleet broker

**Disposition: `QUALIFICATION_RUNNING` (replacement evidence in progress),
`HOSTED_CI_BLOCKED_BY_COMPUTE_QUOTA` (Sleet), `ENGINEERING_MERGE_HOLD`.**
The candidate is **not** adopted. Every production pin is unchanged.
This record is updated from `ledger.py` output only. A campaign counts as
passed when the ledger shows it as `PASS`, and not before.

This branch changes test and qualification infrastructure only. A later, focused
adoption task can move the default broker without also reconciling tests.

## Source identities

| Item | Commit | Tree |
| --- | --- | --- |
| Reconciled `origin/main` (PR #227 merge) | `19ca8bb6acc1b51d28cf7546d2813f9086c2ba89` | `2a3e336ea8448c71aaaf5672f894ceae59d8991e` |
| Incoming PR #228 head | `b31fd983f32a4eed6786e7cecbe5dc9b22859f9b` | `b01128df2b18cc947719036f30575a57f11199a6` |
| Ordinary two-parent main reconciliation | `b1d7a7339244da564a376d0be66fc5b6dd90ded1` | `b419e0147478a35dcc8d7129e0551eccb14daebd` |
| R3 qualification source (before ledger/documentation update) | `b2ba47b60a250ae71cb77464ad396aa1024cd63a` | `d29d40706970e8739f385ab425076ce160d32e47` |
| Candidate Sleet `https://gitlab.com/zackboll/sleet.git` | `53393423af7078000b07176a24bf4b838fbe8e48` | `20fc993bd5860c53c5cc1edd2063c6a3ac2bdd60` |
| Default (original) Sleet, unchanged | `e38f61d8ce0d75c8508434a52f2ed77c69cf6a3b` | `7e705f4eb5f658957bd414b4abc8207311f3c1e4` |
| PR #208 head, inspected only | `7fee8ebe9b182d2d3a0482047b70e1aaaceb2388` | — |
| PR #198 head, untouched | `00b4d0ffec54b37f85fadd01a291989308df66c3` | — |

| Broker | `Cargo.lock` SHA-256 | Executable SHA-256 (`cargo +1.95.0 build --release --locked -p sleet`) |
| --- | --- | --- |
| `corrected-53393423` | `be57e8d7934fced9cc04ebc9c34c0bdd525e18b597d44d9b012ce8d789e08437` | `08a348b44c4d3205704f8b6384d6568ae5fd7d3f9e95066bcf01935312c15982` |
| `baseline` | `744f8610779d47502092d08e2cfe3e59b72deeb36199042b990db36195f090ac` | `4a2e9ee872d1deaa1a6ce1a1494a2f601660eb57c0df28a447b28a08eba21c94` |

The historical candidate executable above was built in two independent target directories from
the clean detached checkout; both are byte-identical. `rustc 1.95.0 (59807616e
2026-04-14)`. The moving `bugfixes` ref was never built.

Unchanged dependency identities: Rust `sleet-client` remains
`git+…/ams-gra-hello-world-sk-infra-sleet?rev=e38f61d8…` in `Cargo.lock`; AHT and
websocket-ada pins, UCI 2.5/2.6 pins and the OMS profile are unchanged. No
`Cargo.lock`, `Cargo.toml`, `src/`, generator, runtime, CI workflow or historical
CPP-OMS-014 evidence file is modified (`git diff origin/main --name-only`).

## Candidate selection contract

`scripts/qualification_broker.py` keeps `baseline` and the historical CPP-OMS-014
`candidate` (`8c2dd454`), and adds the distinct profile `corrected-53393423`.

- A selection is used only when **all** of `AMS_GRA_QUALIFICATION_BROKER`,
  `…_REPOSITORY`, `…_REVISION`, `…_TREE` and (mandatory for the corrected
  profile) `…_LOCK_SHA256` equal the reviewed identity.
- Any `AMS_GRA_QUALIFICATION_BROKER*` variable present without a complete exact
  request fails closed. It can never silently select the baseline.
- The source checkout must have the exact origin URL, commit, tree and lockfile,
  a detached HEAD and no tracked or untracked changes, before and after building.
- The build removes any pre-existing binary, requires `release: 1.95.0`, and
  writes `target/oms-qualification-build.json`. Consumers
  (`verify_installed`) re-verify the source and compare the executable path and
  SHA-256; a missing, symlinked or substituted executable is refused.
- Omitting every variable keeps the original default selectors unchanged.

Negative controls (`scripts/test_qualification_broker.py`, 9 tests): wrong
repository, revision, tree, lockfile; abbreviated/moving refs; dirty and
attached checkouts; missing and substituted executable; partial environment;
mixed baseline/candidate identities; in-tree build targets.

## Broker-versus-decoder model

| Outcome | Requirement |
| --- | --- |
| `ACCEPTED_AND_DELIVERED` | `+OK`, exactly one independent observer `MSG`, byte-identical JSON, typed delivery with exact values |
| `BROKER_REJECTED` | `-ERR Invalid-Message`, exact category, member path and facet; no observer `MSG`; no typed callback; **no decoder event**; valid recovery on the same subscription |
| `CLIENT_DECODER_REJECTED` | real inbound `MSG`; generated decoder rejects; error attributed to the original SID and message; no callback; recovery; clean unsubscribe and close |

The expected outcome is selected from the verified broker identity, never from
the broker's response. The original-broker expectations (decoder boundary for
documents it admits, and its recorded defects) are unchanged and remain the
default.

### Preserved client-decoder coverage

Where the corrected broker now rejects a document before routing, the same
malformed payload is delivered as a genuine inbound `MSG` by an independent
mock OWP peer through the production runtime and generated decoder (no broker
validation is disabled, and no broker defect is relied on):

| Language | Harness | Payloads |
| --- | --- | --- |
| Rust | `real_sleet_support/attribution.rs` (existing `MockPeer`) | RUST-OMS-001 `"0"`, `"0G"`, `"00 80 FF"`; 002/012 `not-a-dateZ`; 003/004 Log `0G` + RDMA/Survivability timestamp; 006 `not-a-timeZ`; 010 16-octet and non-hex hash |
| Python | `support.decoder_peer_control` (existing `test_mock.Peer`) | PY-009 impossible calendar date; PY-013 all six malformed binary payloads |
| C++ | `check_verified_wss.py` independent TLS peer, case `independent-decoder-recovery` | the three `decode-bad-*` documents, profile C, both releases |
| Ada | `scripts/cpp_oms_014/ada_decoder_peer.py` `DecoderPeer` (frame-aligned forwarder in front of the real broker) | Task101 `not-a-timeZ`; Task102 `000`, `0G`, `AA BB`; Task103/104/105 `not-a-dateZ`; Task106 all five inherited negatives |

All existing direct codec, numeric and receiver-core tests are unchanged.

### Ada Task101–106 drivers

The drivers keep the original pin as the default and never load the new module
for it. Only when the driver's asserted `REV`/`TREE` equals the exact selected
`corrected-53393423` identity (`qualification_broker.selected()`) does it:

1. subscribe an independent observer on its own connection before any negative;
2. require, per negative, the exact `-ERR Invalid-Message … FacetViolation`
   member path and `lexicalRepresentation` facet, then no observer frame;
3. deliver the same document as one `MSG` to the unchanged Ada consumer's own
   SID through `DecoderPeer`, which relays every broker byte unchanged and in
   order and never speaks OWP itself. The consumer's original decode-error count,
   SID and message attribution checks then apply unchanged;
4. require the valid recovery document as the observer's **first** frame and
   the consumer's original typed counts, unsubscribe witness and cleanup.

`scripts/test_ada_decoder_peer.py` (8 tests) covers the identity gate, exact
prefix (wrong category, path or facet fails), quiet observer, byte-for-byte
relay with only downstream insertion, no injection without a consumer SUB, and a
broker-forwarded rejected document failing.

**Task106 cleanup diagnosis.** The earlier “unexpected ownership/cleanup wire
unsubscribe count” was a consequence, not a cleanup defect. At plan step 37
(`odd-hex`), the corrected broker refused the document; the driver then waited
for a witness `MSG` that could not arrive, timed out, and killed the consumer
before its three `UNSUB`s. The connection log shows the three Ada
subscriptions registered on connection 1 and only the witness `UNSUB`s on
connection 2. With attribution corrected, the original check passes
unchanged: 3 `UNSUB`s on the Ada connection, 3 on the witness connection,
`TASK106_CLEANUP_COMPLETE lost_events=0`. The driver now keeps the first
error and records later consequences in `secondary_errors`, so such a cascade
cannot hide its cause again.

### Ada deep-pack integrity

The six driver hashes are recorded through the existing mechanism
(`retained_pack_changes` and the pinned inventory) by
`scripts/cpp_oms_014/reconcile_ada_pack.py` (`--check` exits 0). The historical
identity, the 330 inputs, packs, suites, compiler matrix, policies, original
commands and hashes are unchanged. No historical receipt was regenerated.

`test_ada_deep_pack.py`: **23/23 PASS** after the ordinary merge with #227,
including the previously failing unrelated-job preservation check and its new
negative controls. The alternating lane retains its standalone Cargo fetch,
and the real-Sleet hosted wall-clock budget is 180 minutes on the same slot.
The three merged workflows and the preservation test are unchanged from #227.

## Reuse from PR #208 (`7fee8eb`)

Reused, adapted to the exact identity: the OrdersMetadata
`timestamp-calendar-invalid` broker boundary with exact detail, the
original-subscription recovery marker, and the separate
`standalone_runtime_joins` test. Not copied: its candidate pin, its
`sleet-client` move to the fork, its lockfiles and fixture edits. PR #208 and
PR #198 were not modified.

## Admission acceptance (400 + 8)

`scripts/cpp_oms_014/admission_acceptance.py` gates the unchanged frozen corpus
and verifies each command against the historical CPP-OMS-014 SHA-256
(`admission-responses.json`, itself pinned by hash).

The historical observations below define the expectations; the original reports
are not accepted as R3 evidence. Both fresh R3 gates independently passed:
400/400 corrected verdicts and 8/8 echoed Close payloads; 186/400 baseline
verdicts match OMS expectations and all 400 verdicts and 8 Close outcomes
match the baseline contract.

| Group | Cases | Corrected: verdicts | Baseline: matches OMS expectation |
| --- | --- | --- | --- |
| A valid hexBinary | 31 | 31 | 14 |
| B invalid hexBinary | 46 | 46 | 39 |
| C whitespace | 26 | 26 | 18 |
| D `xs:time` | 118 | 118 | 52 |
| D `xs:dateTime` | 179 | 179 | 63 |
| **Total** | **400** | **400/400** | 186/400 (unchanged history) |
| E reciprocal Close | 8 | 8 × one Close, payload echoed, then TCP EOF | 8 × no Close (recorded defect) |

Each accepted case has `+OK` and one byte-identical observer `MSG`; each
rejected case has the reviewed category/path/facet, no observer `MSG`, and the
recovery sentinel on the original subscription. The baseline gate compares
against its own recorded responses, including its known discrepancies.
Mutation controls (`scripts/test_cpp_oms_014r2_acceptance.py`) show the gate
fails on a wrong verdict, wrong path, missing or extra observer `MSG`, wrong
command, missing recovery, wrong Close events or a missing row.

Valid temporal inputs `24:00:00.000Z`, `23:59:60Z`,
`2000-02-29T23:59:60+14:00`, XML-whitespace-padded values, extended/negative
years and long fractions are admitted and delivered. Impossible dates, year
zero, invalid leading zeros, offsets beyond ±14:00, hour-24 with non-zero
fields, second 61, non-ASCII digits and malformed text are broker-rejected.
Values without `Z` on the Z-only pattern types are rejected by `pattern`
after lexical validation; one lone-surrogate JSON escape is rejected by the
JSON parser.

## Qualification results

See [`evidence/cpp-oms-014r2/ledger.md`](evidence/cpp-oms-014r2/ledger.md) for
one row per campaign with exit status and evidence path. All results below are
**local** (one developer host). None is hosted CI.

The launchers refuse a dirty tree and record `oms-source.txt` and executable
digests. See the PR description for the exact published head and tree. The
ledger documents the reviewed evidence target; a documentation-only publication
can be verified against its new head without changing the source identities in
the evidence. Dependency identities are unchanged:
`sleet-client` e38f61d8, AHT `827b0c17`, websocket-ada `765d9cd6`, UCI 2.5
`093610b7`, UCI 2.6 `78eb61b6`, rustc 1.95.0, CPython 3.11.17 and 3.13.16,
GNAT 14.2.0 and 16.1.0, gprbuild 26.0.1, g++-14, clang++-19, Boost 1.83 headers.

`scripts/cpp_oms_014/ledger.py` enforces a mandatory inventory of **54
campaigns**. It refuses any missing, duplicate or non-required campaign. It
also refuses an Ada matrix that is not exactly the required cells, a cell
without its own exit file, and any nonzero cell exit.

A campaign is `PASS` only if `scripts/cpp_oms_014/provenance.py` also accepts
its evidence. Provenance locates that evidence itself, from the launcher run
directories given with `--run`; the records file is not trusted. It requires:

1. **Exact OMS source.** The run's `oms-source.txt` and every source identity
   the campaign records itself, such as `source.stdout`, Python receipts and the
   gate report, name one commit and its tree. That commit is an ancestor of the
   reviewed head and differs from it only in later non-input paths.
2. **Exact broker.** Revision and tree appear in every per-execution
   `sleet-source.txt` or log. The executable digest is bound to the run
   manifest, which is re-hashed. The corrected executable is checked against
   its installed build receipt, and the baseline checkout against its pin.
3. **Expected toolchain**, read both from recorded tool output and from the
   built executables (`.comment`, `GNAT Version`): GNAT 14.2.0 or 16.1.0,
   g++ 14.2.0, clang++ 19.1.7, CPython 3.11.17 or 3.13.16, rustc 1.95.0.
4. **The reviewed completion markers.**
5. **Actual execution counts**: per-configuration completion lines, per-suite
   test counts, stage counts, cell completions and Python receipts.
6. **Distinct cells.** Each matrix cell has its own evidence directory, and its
   consumer is that cell's own executable. For a replay, the consumer must come
   from the verified original campaign for the same compiler.
7. **Freshness.** Each campaign stage appears exactly once in the launcher log.
   Its recorded exit equals the exit file, and every checked file was written
   inside that stage's window. The records file must name exactly the files
   provenance located.

The negative controls are in `scripts/test_cpp_oms_014r2_provenance.py`
(60 tests). Each test builds a complete, accepted evidence tree, changes
exactly one association, and shows the change is rejected.

Inventory:

| Group | Campaigns | Matrix |
| --- | --- | --- |
| Admission + Close gate | 2 (corrected, baseline) | 400 cases + 8 Close each |
| Ordinary Rust/Python runner | 2 (corrected, baseline) | full runner incl. Python 3.11/3.13 × normal/`-O`, registered and owned |
| C++ 003/004/005/008 | 8 (both brokers) | as scripted, incl. sanitizer lanes |
| C++ client campaigns | 4 (GCC/Clang × both brokers) | 009/010/012/013 corrected; 009/010/012 baseline |
| C++ 011 verified WSS | 2 (both brokers) | g++-14 + clang++-19, ASan/UBSan + TSan |
| Ada Task100 WebSocket transport | 4 (GNAT 14/16 × both brokers) | 24 cells; 6 `oam-portable` cells execute the real broker |
| Ada Task101–106 original pin | 12 (6 tasks × GNAT 14/16) | release × Normal/Check/Ignore × O0/O2 |
| Ada Task101–106 corrected | 6 | both GNAT campaigns' cells replayed (24/24/24/12/12/12) |
| Ada Task109–115 | 14 (7 tasks × both brokers) | GNAT 14/16 × OpenSSL/mbedTLS |

### Coverage of the original mandatory lanes

The CPP-OMS-014 ledger listed 75 qualification lanes. Every one is covered by
one of the 54 campaigns, or is accounted for below:

| Original lane(s) | Covered by |
| --- | --- |
| Admission probe A–E, both brokers | `admission-400+8` × 2 |
| Rust ordinary runner and its sub-lanes: RUST-OMS-001…012, worker join, worker lifecycle, runtime lifecycle, clippy, Task049–053/071/077, Task050/052 real UCI | `rust-ordinary-{corrected,baseline}`. Provenance requires every per-test marker, including the standalone RUST-OMS-007/008/009 and the 2 000-iteration join. |
| Python PY-005…012, registered and owned runners, 3.11/3.13, normal and `-O` | the same runner campaigns. Provenance requires each stage exactly once, the PY-OMS-020…023 suite counts, and the four owned receipts per broker. |
| C++ CPP-OMS-003/004/005/008, with the original-pin control | `cpp-…-{corrected,baseline}` |
| C++ CPP-OMS-009/010/012/013 and the client build, with original-pin controls | `cpp-client-{g++,clang++}-{corrected,baseline}`. The baseline runs 009/010/012 on the same binaries; 013 is a deployment/bundle check whose broker step is the 012 harness. |
| C++ CPP-OMS-011, the **baseline requirement** included | `cpp-011-verified-wss-{corrected,baseline}` (added) |
| C++ CPP-OMS-006 | No broker in this script on `main`. It runs as a codec regression in PR smoke; not a broker lane. |
| C++ CPP-OMS-007 FileMetadata | Belongs to unmerged PR #198, with its own driver. Not part of this branch (prerequisite list below). |
| Ada **Task100** WebSocket transport (deep-pack lane `ada-websocket-real-sleet`) | `ada-task100-{default,corrected}-{14,16}` (added). It needed `267844d`, because its driver asserted `e38f61d8`. |
| Ada Task101–106, both compilers, original and corrected | 12 original + 6 replays |
| Ada Task102 constrained-hexBinary broker control | inside `ada-task102-default-{14,16}`. Provenance requires both releases' control results. |
| Ada Task109–115 | 14 campaigns × 4 cells |
| Every Ada campaign with GNAT 16.1.0 | every Ada campaign above includes GNAT 16.1.0 |
| Controls: `scripts/test_*.py`, `pr_smoke.py` (local) | Run separately; reported in the PR. Not broker campaigns. |

### Current evidence

The [ledger snapshot](evidence/cpp-oms-014r2/ledger.json) contains all **54**
mandatory campaigns and all **368** explicit Ada matrix cells. A listed matrix
cell is not an executed cell. **No `final-r2` or `final-r3` evidence is accepted.**
At the R3 publication snapshot, **2/54 PASS** (both admission gates) with
zero inventory errors and no provenance findings on the two accepted gates.
The other 52 rows are `FAIL` for missing exits at snapshot time; 368 explicit
matrix-cell exits were absent. Missing evidence does not establish provenance
success. The ledger exited 1.

`final-r2` (`9a89eea693ff252c528e8be2dda810bbc31a2df6`) ended with 22 closed
launcher stages (20 zero, 2 nonzero), and one interrupted stage
(`ada-task102-default-16`, no exit record). No launcher remained active at
inspection. `final-r3` did not start: it waited for `RESUME-ADA-DONE`, which
was never written. Its evidence directory was never created. The R2 runs,
including the two failures and interrupted stage, were left untouched.

### Main reconciliation: input impact

The complete merge delta from `b31fd98` was eight paths:

| Changed paths | Impact |
| --- | --- |
| `.github/workflows/deep-ci.yml` | Real-Sleet hosted budget 120 → 180 minutes; same runner, slot and commands. |
| `.github/workflows/pr-smoke.yml`, `scripts/test_pr_smoke.py` | Mandatory workflow contracts and Actionlint run regardless of diff routing; rerun smoke controls and require exact-head hosted smoke. |
| `.github/workflows/uci-pages.yml`, `scripts/test_validate_uci_pages.py` | Add the Ada preservation test to Pages path coverage; rerun Pages checkout history/security control. |
| `scripts/check-task077b-ci-layout.py`, `scripts/test-task077b-ci-layout.py` | Verify the existing standalone dependency fetch in the alternating offline lane, and verify it cannot move or disappear. |
| `scripts/test_ada_deep_pack.py` | Review exact allowed changes to the alternating and real-Sleet jobs; test that unrelated bytes stay frozen. No compiler, lane or inventory change. |

None of those eight files is executed by the standalone broker campaign
commands. The existing verifier nevertheless treats unlisted differences as
inputs; all 22 closed R2 stages had already failed provenance **even against
`b31fd98`**, because the baseline binary no longer matched the R2 run manifest.
The `LATER` list and the verifier were not changed. R3 re-execution is required
by the existing provenance and missing/failed execution, not just by a new SHA.

| Campaigns | Preserved result and required action |
| --- | --- |
| Both admission gates (2) | Earlier 400+8 reports claimed `dc89a867`, which lacks the acceptance module; invalidated. Rerun from clean committed source and freshly built brokers. |
| Ordinary Rust/Python (2) | Both exited 0; the baseline manifest binary changed and the corrected owned Python receipts recorded a different executable digest. Rerun with separate broker checkouts and manifests per ordinary runner. |
| C++ 003/004/005/008 and clients (12) | All exited 0, but share the invalid R2 manifest. Baseline 008 independently recorded a different broker digest. Replace run-bound evidence, retaining GCC/Clang and all sanitizer requirements. |
| CPP-OMS-011 (2) | Corrected run exited 1 on a stale baseline-only no-reply assertion; recorded client and broker Close payloads were both `03e8`. The test now requires one exact echo on the corrected broker and no response on baseline. No relay or production behavior changed. Baseline was never run. |
| Ada Task100 (4) | Never run by `final-r3`. Execute both brokers and both compilers, using the committed Task100 selector. |
| Ada Task101–106 originals (12) | Six completed with exit 0 but used a different baseline digest than the manifest. Task102/14 failed in the existing Alire hook check (`python` instead of `python3.13`); Task102/16 was interrupted; four others never started. Use the same private-Alire setup with the existing permitted interpreter name. |
| Ada Task101–106 replays (6), Task109–115 WSS (14) | Never started. Replays need verified original consumers; WSS needs GNAT 14/16 × OpenSSL/mbedTLS for each broker. |

Replacement run directories are `~/cpp-oms-014r2-evidence/r3-integration-*`.
`launch-r3-integration.sh` records each group and its stage intervals in
separate source/evidence directories. The first R3 ordinary attempts are
preserved but not counted: both launchers hashed a prebuild without the ordinary
runner's Cargo profile override and both broker hashes changed. The
`-profile-aligned` attempts are queued behind those launchers without polling;
they set the same build override before taking the manifest. Use the evidence-side `r3-audit/ledger-records.py`
with `ledger.py` and `provenance.py` to generate a new snapshot after completion.
No production defect was established in the old run failures described here.

### Integration controls

Passed locally: Ada deep-pack preservation (23), PR smoke router/execution
controls (44), mandatory workflow contracts and Actionlint 1.7.12, qualification
Cargo cold/offline positive and negative controls, provenance negative controls
(60), ledger acceptance (7), and the CPP-OMS-011 Close mutation cases. The
missing `strace` was supplied from the Debian package in a user-owned tool
directory; all 5 `test_perf005_profile.py` tests pass unmodified.

Failures found and corrected during this task. The failed evidence is kept in
the external evidence tree:

| Evidence | Failure | Cause | Correction |
| --- | --- | --- | --- |
| `rust-ordinary-5` | RUST-OMS-006 | padded `xs:time` is collapsed and accepted by the corrected broker | `02815644` |
| `cpp008-r1-failed` | CPP-OMS-008 receiver | `"000"` now `BROKER_REJECTED` | `c42e37ad` |
| `rust-ordinary-6` | `py005` | interpreter without `websockets` on `PATH` (environment) | launcher `PATH` |
| `script-tests` | `test_python_qualification` (44) | unconditional selector import in isolated copies | `22b5ab1d` |
| `final/rust-ordinary-corrected` | PY-OMS-020…023, PY-012 | impossible date / malformed sequences now `BROKER_REJECTED` | `08a25a9e` |
| `final/cpp-*-corrected` | every C++ stage | launcher cleared the Boost `CPLUS_INCLUDE_PATH` (environment) | `final-resume.sh` |
| `ada/task10{1..6}/14.2.0` | all 60 replay cells | drivers required broker admission of invalid documents | `a0589dea`, `0a3fa48a` |
| (not runnable) | Task109–115 | harnesses hard-wired to `e38f61d8` | `0f4db77d`, `9a89eea6` |
| (not runnable) | Task100 | `real_sleet.py` asserted `e38f61d8` | `267844d`, `4c7495b` |
| `gate-*` (2026-12-07) | provenance | recorded `dc89a867`, which lacks the acceptance module that produced it | fresh R3 admission runs |

## Security and hosted CI (Sleet)

GitLab pipeline
[3167559092](https://gitlab.com/zackboll/sleet/-/pipelines/3167559092) is for
SHA `53393423…` on `bugfixes`. Its status is **`failed`**:

| Job | Status | Note |
| --- | --- | --- |
| build-builder-amd64 | success | |
| validate-amd64 | failed | `failure_reason: ci_quota_exceeded`; its trace ends with `cargo audit` (1627 advisories), `cargo deny` "advisories ok, bans ok, licenses ok, sources ok" and "gate passed" |
| build-builder-arm64 | failed | `ci_quota_exceeded` |
| validate-arm64, build-runtime-{amd64,arm64}, manifest-{builder,runtime} | skipped | |
| semgrep-sast, kics-iac-sast (allow_failure) | skipped | did not execute: **no scanner result exists for this SHA** |

The pipeline is not a pass and is not reported as one. Previous findings
(pipeline 3130059981 for `8c2dd454`, artifacts inspected): KICS — 25 findings
in `compose*.yaml` (8 "Security Opt Not Set", 8 "Container Capabilities
Unrestricted", 6 "Healthcheck Not Set", 3 "Container Traffic Not Bound To Host
Interface", 3 Info "Shared Volumes"); Semgrep — 1 Medium "Improper restriction
of XML external entity reference" in `scripts/generate_uci_types.py:705`. Between
`8c2dd454` and `53393423` only `Cargo.lock` and `sleet/src/validator.rs`
changed, so none of those files changed; they are neither new nor resolved,
and none is in the broker executable's request path. They remain open.

Local, recorded advisory database `b5747e8b3a855e37e7667a550df07110e553de13`
(2026-12-06): `cargo audit --no-fetch` exit 0 (244 crates, 1627 advisories),
`cargo deny --offline check` exit 0. No Sleet source or dependency was changed.

## Remaining blockers before adoption

1. **Local qualification incomplete.** The ledger, with provenance, exits
   nonzero until all 54 mandatory campaigns are `PASS` for the reviewed head.
   The engineering merge hold stays in place until then.
2. **`HOSTED_CI_BLOCKED_BY_COMPUTE_QUOTA`.** Sleet GitLab pipeline 3167559092
   (`53393423`) failed with `ci_quota_exceeded`. It was not re-triggered, and no
   minutes, runner or CI policy were changed. The candidate's hosted
   qualification, including Semgrep and KICS for this SHA, remains incomplete
   even when every local test passes.
   The read-only namespace check still reported 554 monthly compute minutes
   consumed on the Free plan and zero purchased minutes used. No restoration
   is demonstrated; no pipeline was triggered.
3. **OMS hosted CI for this PR**: require PR smoke and the OMS Trusted PR
   Signal on the exact pushed head. Older green runs do not count. The
   main-only Deep CI does not run on a PR.
4. Independent technical review and approval are still required. Auto-merge is
   disabled; do not lift the engineering merge hold while a gate is unmet.
5. Adoption of the candidate (moving the default pin, `sleet-client`) is a
   separate task. PR #198 and PR #208 are untouched.

## Reproduction

```bash
S=$(mktemp -d)   # external scratch
git clone https://gitlab.com/zackboll/sleet.git "$S/sleet"
git -C "$S/sleet" checkout --detach 53393423af7078000b07176a24bf4b838fbe8e48
git clone https://github.com/open-arsenal/ams-gra-hello-world-sk-infra-sleet "$S/baseline"
git -C "$S/baseline" checkout --detach e38f61d8ce0d75c8508434a52f2ed77c69cf6a3b
export AMS_GRA_UCI_2_5_ROOT=$(scripts/fetch-pinned-uci-2.5.sh "$S/uci25")
export AMS_GRA_UCI_2_6_ROOT=$(scripts/fetch-pinned-uci-2.6.sh "$S/uci26")

for p in corrected-53393423:sleet baseline:baseline; do
  python3 -B scripts/cpp_oms_014/admission_probe.py run "${p%%:*}" --checkout "$S/${p#*:}" \
    --target "$S/target-${p#*:}" --schema25 "$AMS_GRA_UCI_2_5_ROOT" \
    --schema26 "$AMS_GRA_UCI_2_6_ROOT" --out "$S/gate-${p%%:*}"   # nonzero unless 400+8 verified
done

export AMS_GRA_QUALIFICATION_BROKER=corrected-53393423
export AMS_GRA_QUALIFICATION_BROKER_REPOSITORY=https://gitlab.com/zackboll/sleet.git
export AMS_GRA_QUALIFICATION_BROKER_REVISION=53393423af7078000b07176a24bf4b838fbe8e48
export AMS_GRA_QUALIFICATION_BROKER_TREE=20fc993bd5860c53c5cc1edd2063c6a3ac2bdd60
export AMS_GRA_QUALIFICATION_BROKER_LOCK_SHA256=be57e8d7934fced9cc04ebc9c34c0bdd525e18b597d44d9b012ce8d789e08437
export PY006_PYTHONS="python3.11 python3.13" RUNNER_TEMP="$S/tmp"; mkdir "$RUNNER_TEMP"
scripts/run-real-sleet-test.sh "$S/sleet"                 # complete ordinary runner
scripts/check-cpp-oms-003-real-log-sleet.sh "$S/c003" "$S/sleet"
scripts/check-cpp-oms-004-position-report.sh "$S/c004" "$S/sleet"
scripts/check-cpp-oms-005-amti-settings.sh "$S/c005" "$S/sleet"
scripts/check-cpp-oms-008-log-client.sh "$S/c008" "$S/sleet"
CPP_OMS_011_SANITIZERS=1 scripts/check-cpp-oms-011-verified-wss.sh "$S/c011"
for cxx in g++ clang++; do CXX=$cxx scripts/cpp_oms_014/cpp_client_campaign.sh "$S/client-$cxx" "$S/sleet"; done

# Baseline controls: unset "${!AMS_GRA_QUALIFICATION_BROKER@}" and repeat on "$S/baseline".
E="$HOME/cpp-oms-014r2-evidence"
python3 -B "$E/r3-audit/ledger-records.py" "$PWD" "$S/records.json"
runs=()
for run in "$E"/r3-integration-{gates,cpp,ada,ordinary-corrected-profile-aligned,ordinary-baseline-profile-aligned}; do
  runs+=(--run "$run")
done
python3 -B scripts/cpp_oms_014/ledger.py "$S/records.json" --json "$S/ledger.json" \
  --markdown "$S/ledger.md" "${runs[@]}" --head HEAD  # nonzero unless all 54 PASS with provenance
```