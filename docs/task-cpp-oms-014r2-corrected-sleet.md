# CPP-OMS-014R2 — qualification against the corrected cumulative Sleet broker

**Disposition: `QUALIFICATION_RUNNING` (local final campaign in progress),
`HOSTED_CI_BLOCKED_BY_COMPUTE_QUOTA` (Sleet), `ENGINEERING_MERGE_HOLD`.**
The candidate is **not** adopted. Every production pin is unchanged.
This record is updated from `ledger.py` output only. A campaign counts as
passed when the ledger shows it as `PASS`, and not before.

This branch changes test and qualification infrastructure only. A later, focused
adoption task can move the default broker without also reconciling tests.

## Source identities

| Item | Commit | Tree |
| --- | --- | --- |
| OMS base `origin/main` (PR #226 merge, PR #225 is an ancestor) | `dc89a8677d8240e1bb103e093a7379dd4ae1f537` | `9b149d40a8966d0246102365dbacd7caa265b40e` |
| Candidate Sleet `https://gitlab.com/zackboll/sleet.git` | `53393423af7078000b07176a24bf4b838fbe8e48` | `20fc993bd5860c53c5cc1edd2063c6a3ac2bdd60` |
| Default (original) Sleet, unchanged | `e38f61d8ce0d75c8508434a52f2ed77c69cf6a3b` | `7e705f4eb5f658957bd414b4abc8207311f3c1e4` |
| PR #208 head, inspected only | `7fee8ebe9b182d2d3a0482047b70e1aaaceb2388` | — |
| PR #198 head, untouched | `00b4d0ffec54b37f85fadd01a291989308df66c3` | — |

| Broker | `Cargo.lock` SHA-256 | Executable SHA-256 (`cargo +1.95.0 build --release --locked -p sleet`) |
| --- | --- | --- |
| `corrected-53393423` | `be57e8d7934fced9cc04ebc9c34c0bdd525e18b597d44d9b012ce8d789e08437` | `08a348b44c4d3205704f8b6384d6568ae5fd7d3f9e95066bcf01935312c15982` |
| `baseline` | `744f8610779d47502092d08e2cfe3e59b72deeb36199042b990db36195f090ac` | `4a2e9ee872d1deaa1a6ce1a1494a2f601660eb57c0df28a447b28a08eba21c94` |

The candidate executable was built in two independent target directories from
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

`test_ada_deep_pack.py`: 21/22 pass. The one failure,
`test_unrelated_deep_jobs_remain_exactly_current_main`
(`real-uci-regressions-alternating`), **reproduces identically on unmodified
`origin/main` `dc89a867`**. Its cause is commit `2963479` (PR #226), which added
`python3 scripts/qualification_cargo.py fetch` to that Deep CI job without a
reviewed exception in the test. It is unrelated to this task, so it is
not changed here. A separate corrective task should add the reviewed exception
or update `incorporated_main`.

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
recovery sentinel on the original subscription. The baseline run is gated
against its own recorded responses. `acceptance.json`: `passed: true` for both.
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

Executed OMS sources:
- `final-r2`: `9a89eea693ff252c528e8be2dda810bbc31a2df6`.
- `final-r3`: `4c7495bfa0958dd2220d28d64396ec6d16639d54`, from its own clean
  worktree. This adds the Task100 identity selector.

The launchers refuse a dirty tree and record `oms-source.txt`. Later commits on
this branch change only the ledger/provenance verifier, its tests, the deep-pack
reconciliation records and documentation. Provenance checks this path by path:
a later change to an executed input of a campaign fails that campaign. Executables:
the OMS generator `79f082ba…` (`oms-release-target`), the corrected broker
`08a348b4…5982`, and the baseline broker `4a2e9ee8…1c94`. Dependency identities
are unchanged:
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

**Interim ledger at publication:** 0 of 54 are `PASS`. The `final-r2`
sequence is still running. Its first stage, the corrected Rust/Python runner,
had passed every registered and owned Python stage that had finished. No exit
file had been written yet.

The previous `admission-400+8` evidence (400/400 and 8/8 on the corrected
broker) is **no longer accepted**, for the following reason:
- The evidence was produced at 2026-12-07T23:14Z.
- It records OMS source `dc89a867`.
- `dc89a867` does not contain `admission_acceptance.py`, which was first
  committed 37 minutes later.
- So the evidence came from uncommitted source and cannot be bound to a commit.

The evidence is preserved, and the gate is rerun from committed source in
`final-r3`.

`final-r3` waits for `final-r2` to finish, then runs, strictly sequentially:
- both gates, from fresh broker clones and targets;
- baseline CPP-OMS-011;
- Task100 on GNAT 14 and 16, against both brokers.

See [`evidence/cpp-oms-014r2/ledger.md`](evidence/cpp-oms-014r2/ledger.md).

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
| `gate-*` (2026-12-07) | provenance | recorded `dc89a867`, which lacks the acceptance module that produced it | rerun in `final-r3` |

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
3. **OMS hosted CI for this PR**: exact-head PR smoke and the OMS Trusted PR
   Signal are reported on the PR. The main-only Deep CI does not run on a PR.
4. **`test_ada_deep_pack.py` failure inherited from `origin/main`.**
   `test_unrelated_deep_jobs_remain_exactly_current_main`
   (`real-uci-regressions-alternating`) fails identically on unmodified `dc89a867`
   (cause: `2963479`, PR #226). Open PR #227 (OMS-CI-004) edits that test. It
   has not merged, so nothing was reconciled here. Recommended: complete PR
   #227 or a separate corrective task.
5. **`test_perf005_profile.py`** requires `strace`, which this host lacks. That
   is an environment limitation, unrelated to this task.
6. Adoption of the candidate (moving the default pin, `sleet-client`) is a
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
python3 -B scripts/cpp_oms_014/ledger.py RECORDS.json --json L.json --markdown L.md \
  --run "$E/final-r2" --run "$E/final-r3" --head HEAD   # nonzero unless all 54 PASS with provenance
```