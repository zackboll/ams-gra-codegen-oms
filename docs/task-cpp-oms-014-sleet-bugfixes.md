# CPP-OMS-014 — qualification of the cumulative Sleet fork (`bugfixes`)

**Disposition: `BLOCKED_BY_BROKER_VALIDATION`.** The candidate broker cannot
replace the pinned broker today. It rejects valid, unchanged OMS temporal
fixtures (`24:00:00.000Z`, `23:59:60Z`, `2000-02-29T23:59:60+14:00`) that the
pinned broker admits. Its hexBinary and WebSocket Close corrections work as
intended, and most of the remaining red campaigns fail only because existing
tests assert the old broker's behavior.

**The default OMS broker pin is unchanged.** Every existing selector still
selects `e38f61d8ce0d75c8508434a52f2ed77c69cf6a3b`. This task changes test
harness and documentation only. Adoption is a separate decision.

This is a limited lexical-profile and interoperability campaign. It makes no
claim of general XML Schema conformance for either broker.

## Identities

| Item | Commit | Tree |
| --- | --- | --- |
| OMS base (`origin/main`) | `bba877236af1f02f181a258f58e33ddfa9b738fb` | `4cb32f0e329725455e983ebe5e1a70e5648ce8df` |
| OMS source the campaigns ran on | `a6615f61be056567e96b96ebba1a4312fbde2014` | `df532f4cfed1994b4e85b834f20d5f37097f5f1c` |
| Candidate Sleet, `https://gitlab.com/zackboll/sleet.git` | `8c2dd454d4d560959f2a707a2e0a28f95212bc75` | `4bdd8f050e027d9028bcdab08d10f46d6b0582cf` |
| Baseline Sleet, `https://github.com/open-arsenal/ams-gra-hello-world-sk-infra-sleet` | `e38f61d8ce0d75c8508434a52f2ed77c69cf6a3b` | `7e705f4eb5f658957bd414b4abc8207311f3c1e4` |
| PR #198 head evaluated (separate worktree, unchanged) | `00b4d0ffec54b37f85fadd01a291989308df66c3` | `f8fcdfa25fb5310f19fe12b67d44cb7ab13838be` |
| PR #208 head inspected (not executed) | `7fee8ebe9b182d2d3a0482047b70e1aaaceb2388` | `3d857880bc437e2bb91b9a5e27b96f371c788b9b` |

Commits after `a6615f61` on this branch add only this document, the evidence
summaries under `docs/evidence/cpp-oms-014/`, and
`scripts/cpp_oms_014/ada_candidate_cells.py`. That script was executed from a
detached scratch worktree of `a6615f61` with the same bytes (SHA-256
`6f6f9a178220941f7009e40f3690179eef8fd5e947f01a1b9188f07cd2a886a4`).

Separate dependency identities, none of which changed:

| Role | Identity |
| --- | --- |
| Sleet server under test | candidate above (controls: baseline above) |
| Rust `sleet-client` | `0.1.0`, `git+…/ams-gra-hello-world-sk-infra-sleet?rev=e38f61d8…` (unchanged `Cargo.lock`) |
| OMS runtimes | Rust, C++, Python and Ada runtimes at the OMS source above |
| Generated APIs and codecs | generated per campaign by the production CLI at the OMS source above (release build SHA-256 `97e7c0f93d1a0c8f78bee17b8542e5ab1070f910e88226b103d7d6f2cbade1c4`) |
| AHT / websocket-ada | `827b0c17dd964e935f8e88912ce0611ee92b6f16` / `765d9cd612838eb00645037977c8cc9af7171c3e` |

The candidate server was tested with the unchanged pinned `sleet-client`. No
`sleet-client` migration was performed or qualified. Between the pin and the
candidate, `sleet-client` differs only through upstream releases (the five fork
fixes do not touch it); a migration needs its own qualification.

Authentic UCI inputs came from the existing pinned fetchers and match the
repository pins:

| Release | MessageDefinitions SHA-256 | SecurityMarkings SHA-256 |
| --- | --- | --- |
| 2.5 / `002.5.0` | `ac9430499e1107371345e04430895c8c9f18578c1a6b022958ca43ae8aa7bf27` | `4a8056f1503234d423a0c2495844ab65387febced62bea58b87d4f343e9e7a0b` |
| 2.6 / `002.6.0` | `af54ce724c4fe869c8208c86985c0b768d74d581691e21d66c88bb6cfe59955b` | `ee6e58d5db9fd80d526bc964b8244ec296d106301640d34c3cb2c5c00b710b88` |

No schema, pin, contract, fixture or valid payload was changed.

## Broker build provenance

Both brokers were cloned into external scratch, checked out detached at the
exact commit, verified clean (`git status --porcelain=v1 --untracked-files=all`
empty before and after the build), and built with
`cargo +1.95.0 build --release --locked -p sleet`
(`rustc 1.95.0 (59807616e 2026-04-14)`), each with its own lockfile. The moving
`bugfixes` ref was never built; at the time of the campaign it resolved to the
same commit.

| Broker | `Cargo.lock` SHA-256 | Executable SHA-256 |
| --- | --- | --- |
| Candidate | `11dd83f9d0ad37e8fe49da360051ec9a61e5387806043fe346c609599368a0a8` | `9a7926e0a29c3cfe24cdef70f0d1133250d5645a0e5a79de74e2bbeb3b8029e6` |
| Baseline | `744f8610779d47502092d08e2cfe3e59b72deeb36199042b990db36195f090ac` | `4a2e9ee872d1deaa1a6ce1a1494a2f601660eb57c0df28a447b28a08eba21c94` |

Each executable hash was reproduced from a second independent clone on the
same host. Neither checkout was modified.

## Fork hosted CI

GitLab pipeline
[3130059981](https://gitlab.com/zackboll/sleet/-/pipelines/3130059981) reports
`status: success` for SHA `8c2dd454d4d560959f2a707a2e0a28f95212bc75` on ref
`bugfixes` (GitLab API, read during this task). All ten jobs succeeded:
`manifest-runtime`, `manifest-builder`, `semgrep-sast`, `kics-iac-sast`,
`build-runtime-{amd64,arm64}`, `validate-{amd64,arm64}` and
`build-builder-{amd64,arm64}`, each on that SHA.

## The five integrated fixes

The five fixes were identified as the five merges into `bugfixes` on top of
upstream `main` `71fbd39c48932832b9373a0b5d7ce5932e6779d5`
(release `v2026.10.02`). All five are ancestors of the candidate.

| # | Merge | Fix commit | Change | Evidence in this campaign |
| --- | --- | --- | --- | --- |
| 1 | `f758390` `fix/dependency-advisories` | `5ce582b` | `Cargo.lock` only | `cargo audit` below |
| 2 | `8e16e52` `fix/hex-binary-length-facets` | `94796da` (+ docs `cce5f8e`, `cef40cb`) | hexBinary `length`/`minLength`/`maxLength` counted in octets | probe groups A and B |
| 3 | `c6ea347` `fix/hex-binary-whitespace` | `00cb0fc` | XML whitespace collapse before hexBinary validation | probe group C |
| 4 | `fff3da3` `fix/websocket-close-handshake` | `3c7c9f4` | reciprocal WebSocket Close flushed before disconnect | probe group E, C++ WSS |
| 5 | `8c2dd45` `fix/url-dependency-advisory` | `a30ebac` | `url` 2.5.8 → 2.5.9 (RUSTSEC-2026-0592) | `cargo audit` below |

`cargo audit --no-fetch` against advisory database
`05e4504a7e156a2c313ce29dd5b4c15cd76ce1dc` (2026-11-29): the candidate lockfile
has no findings (244 crates, exit 0); the baseline lockfile has 5
vulnerabilities and 4 warnings (exit 1).

**The candidate is not "the pin plus five fixes".** It also contains upstream
releases `v2026.09.01`, `v2026.10.01` and `v2026.10.02`. Those releases, not
the fork fixes, introduced lexical validation of `xs:time`, `xs:dateTime` and
`xs:hexBinary` text and NaN/Infinity handling in range facets. The temporal
blocker below comes from that upstream code.

## Test-only broker selection

`scripts/qualification_broker.py` is the single shared descriptor holding the
reviewed baseline and candidate identities (repository, revision, tree,
lockfile SHA-256) and the two broker behaviors the harness may depend on.

A selector uses another broker only when `AMS_GRA_QUALIFICATION_BROKER` is set
**and** `AMS_GRA_QUALIFICATION_BROKER_REPOSITORY`, `_REVISION` and `_TREE` are
stated and equal the reviewed identity. Anything else fails closed. The
selector's existing revision, tree and clean-checkout checks then apply to the
selected identity; none is bypassed. The original commit was not
search-and-replaced anywhere, and the candidate commit appears only in the
descriptor.

Selectors given the opt-in: `scripts/run-real-sleet-test.sh`,
`scripts/check-cpp-oms-{003-real-log-sleet,004-position-report,005-amti-settings,008-log-client,011-verified-wss}.sh`,
the C++ client harness (`examples/cpp-uci-client/tests/check_*.py`), and the
Python Sleet tests (`python/oms-lacal-runtime/tests/`,
`examples/python-uci-client/tests/support.py`). These are test files only; no
`src/` directory changed.

Deliberately **not** modified:

- Ada Task100–115 drivers, their evidence verifiers and `scripts/ada_deep_pack/`.
  They are hash-pinned qualification inputs. The candidate is applied to
  Task101–106 by replaying completed cells (`ada_candidate_cells.py`).
- `scripts/run-owned-python.py`. Its receipts bind the production pin, so it
  refuses the candidate. It is recorded `NOT_RUN`, not bypassed.
- CI workflows and required checks. No runner lane was added.

`scripts/test_qualification_broker.py` (7 tests) checks that defaults are
unchanged, that wrong, partial, abbreviated or moving identities are rejected,
and that wrong-origin, wrong-revision and in-tree build targets are refused.

## Broker admission comparison

`scripts/cpp_oms_014/admission_probe.py` is an independent raw RFC 6455/OWP
peer (standard library only; no generated client, runtime or `sleet-client`).
It sends identical commands to each broker. After every case it publishes a
valid sentinel on the same observer subscription, so a rejection is shown to
deliver no `MSG` and the original subscription is shown to recover, without
relying on a timeout. Every admitted document was observed byte-exact.

Inputs are unchanged repository fixtures and frozen corpora: authentic
FileMetadata (`tests/fixtures/rust-oms-010`), authentic DLZ
(`tests/fixtures/task101`), the Task 053 constrained-binary schema, the PY-009
DateTime schema, and `tests/fixtures/temporal/*.txt` plus
`tests/fixtures/python-datetime/lexical.json` as the expectation oracle.

Cases where the broker's verdict equals the OMS expectation:

| Group | Cases | Baseline | Candidate |
| --- | --- | --- | --- |
| A — valid hexBinary (32 octets, exact/min/max facets, upper/lower case, hash present/absent) | 31 | 14 | 31 |
| B — invalid hexBinary (31/33 octets, odd length, non-hex, wrong JSON kind) | 46 | 39 | 46 |
| C — whitespace (leading/trailing XML, internal, non-XML) | 26 | 18 | 26 |
| D — `xs:dateTime` | 179 | 63 | 128 |
| D — `xs:time` (2.5 and 2.6) | 118 | 52 | 96 |
| **Total** | **400** | **186** | **327** |

Per-release detail and every differing response:
[`admission-comparison.md`](evidence/cpp-oms-014/admission-comparison.md).
Exact responses of both brokers to all 408 cases:
[`admission-responses.json`](evidence/cpp-oms-014/admission-responses.json).

### Corrected hexBinary behavior (A, B, C)

The candidate matches the expectation in all 103 hexBinary cases, for both
releases.

- A 32-octet `SHA_2_Hash` (64 digits, any case) is admitted. The baseline
  rejects it with `FacetViolation … facet: "length", detail: "length 64 != 32"`.
- 31 and 33 octets, odd digit counts, non-hex characters and non-string JSON
  are rejected. The baseline also rejected these, but only as a side effect of
  counting characters.
- Exact, minimum and maximum facets hold at each boundary on the Task 053
  schema (`length=4`, `2..6`, inherited `4..16`, `length=0`). The baseline
  admitted 7 invalid values there (for example 2 octets for `length=4`).
- Leading and trailing XML whitespace is collapsed and admitted. Internal
  whitespace, U+00A0, U+2003, U+000B, U+000C and U+FEFF are rejected.

### Temporal results (D) — the blocker

The candidate rejects valid values that the pinned broker admits. Exact
responses (identical for 2.5 and 2.6):

| Unchanged valid input | Candidate response |
| --- | --- |
| `tests/fixtures/task101/uci2{5,6}-full-dlz.json` | `-ERR Invalid-Message schema validation failed: FacetViolation { path: "DLZ.MessageData.DLZ_Data.TimeToRelease", facet: "lexicalRepresentation", detail: "value '24:00:00.000Z' is not a valid xs:time" }` |
| same fixture, only `TimeOfActivation` special | `… path: "DLZ.MessageData.DLZ_Data.TimeOfActivation", … detail: "value '23:59:60Z' is not a valid xs:time" }` |
| `tests/fixtures/python-datetime/positive.json` | `… path: "DateNotice.Direct", … detail: "value '2000-02-29T23:59:60+14:00' is not a valid xs:dateTime" }` |

Of the 73 candidate mismatches, all temporal:

| Class | `xs:time` | `xs:dateTime` | Baseline |
| --- | --- | --- | --- |
| Valid hour 24 (`24:00:00[.0…]`) rejected | 6 | 4 | admits |
| Valid second 60 rejected | 6 | 14 | admits |
| Unchanged fixtures and isolated fixture members rejected | 6 | 1 | admits |
| Valid value with XML whitespace padding rejected | 2 | 7 | admits 2, rejects 7 |
| Invalid value admitted (see below) | 2 | 25 | admits |

So 39 valid cases regress relative to the pin, and 34 cases are wrong on both
brokers.

- **Rejecting layer:** `sleet/src/validator.rs`, `validate_time` and
  `validate_date_time` (`TIME_REGEX`, `DATETIME_REGEX`). The patterns allow
  hours `00`–`23` and seconds `00`–`59` only, and are applied without
  whitespace collapse. This code arrived with upstream release `v2026.10.01`
  (`56a7903`), is present in upstream `main` `71fbd39`, is absent from the pin,
  and is untouched by the five fork fixes.
- **Unaffected:** long fractional seconds (50 digits) and the `+14:00` /
  `-14:00` timezone boundaries are admitted by both brokers.
- **Admitted but invalid on both brokers (not regressions):** impossible
  calendar dates (`2023-02-29`, `1900-02-29`, `2024-04-31`), year `0000`,
  leading-zero years, offsets beyond ±14:00 (`+14:01`, `-15:00`), and a
  fullwidth digit in a fraction. Client decoders reject these today.

### WebSocket Close (E)

Eight cases per broker (normal `1000`, `1000` with reason, empty payload, and
`1000` with an active subscription; both releases):

| Broker | Reciprocal Close frames | Payload echoed | Stream end |
| --- | --- | --- | --- |
| Baseline | 0 in all 8 | n/a | TCP EOF |
| Candidate | exactly 1 in all 8 | yes, byte-exact, including reason and empty payload | TCP EOF after the Close |

After a connection with a live subscription closed, an independent publisher
was acknowledged, an independent witness received its message byte-exact and
then unsubscribed with `+OK`, on both brokers. This shows the broker keeps
routing after the Close. It does not directly observe removal of the closed
connection's entry from the broker's routing table.

## Qualification ledger

Full ledger, one row per campaign with language, task, release,
compiler/interpreter, client dependency, broker revision and tree, expected
and observed behavior, test count, exit status and evidence path:
[`ledger.md`](evidence/cpp-oms-014/ledger.md) /
[`ledger.json`](evidence/cpp-oms-014/ledger.json). It was generated from the
recorded exit files by a scratch script that refuses to label a non-zero exit
`PASS`. That generator and the raw logs are not committed, so the exit
statuses can be re-derived only by re-running the campaigns.

| Broker | PASS | FAIL | BLOCKED_BY_BROKER_VALIDATION | BLOCKED_BY_ENVIRONMENT | NOT_RUN |
| --- | --- | --- | --- | --- | --- |
| Candidate (82 rows) | 36 | 27 | 11 | 0 | 8 |
| Baseline controls (22 rows) | 20 | 1 | 0 | 1 | 0 |

A skipped, blocked or unrun campaign is not counted as qualified. The two
admission-probe rows are `PASS` in the sense that the probe ran and recorded;
they are not a conformance verdict.

The 27 candidate `FAIL` rows share one cause. Each existing test asserts a
pinned-broker behavior that the candidate no longer has:

- **Changed error attribution (25 rows).** The test publishes a deliberately
  invalid document, requires the broker to admit it, and then requires the
  client decoder to reject it (`CLIENT_DECODER_REJECTED`). The candidate
  rejects the document itself (`BROKER_REJECTED`): odd-length or non-hex
  hexBinary (`"0"`, `"0G"`, `"000"`, `"00 80 FF"`), timestamp `not-a-dateZ`,
  time `not-a-timeZ`, and NaN/±Infinity in bounded Float64 members. This count
  includes the ordinary Rust runner, which stops at the first such stage, and
  Task106, whose cause is likely but not confirmed (see Ada).
- **Recorded old defect (2 rows).** Task 053 and RUST-OMS-010 assert the
  baseline's character-counting defect: that a legal 4-octet value is not
  routed, and that a valid 32-octet hash is rejected.

These tests were not weakened or edited. Direct generated-codec negative tests
are untouched and still pass wherever they ran. One real coverage consequence:
against the candidate, these documents no longer exercise "broker admits →
decoder rejects → recovery on the same subscription" end to end.

### C++

Strict GCC 14.2.0 and Clang 19.1.7, Boost 1.83, OpenSSL 3.5.9.

| Campaign | Candidate | Original-pin control |
| --- | --- | --- |
| CPP-OMS-003 real Log | FAIL — 10 of 395 checks, attribution; stopped at UCI 2.5 gcc-strict | PASS, 6 configurations |
| CPP-OMS-004 PositionReport | FAIL — 16 of 222 checks, NaN/Infinity attribution; stopped at UCI 2.5 gcc-strict | not run |
| CPP-OMS-005 AMTI_SettingsCommand | PASS — both releases, 12 configurations incl. ASan+UBSan and TSan | not run |
| CPP-OMS-006 structured ASCII | no broker in this script on `main`; PASS as a codec regression only | — |
| CPP-OMS-008 Log client | FAIL — attribution; typed delivery, UNSUB and `close=ok` otherwise observed | not run |
| CPP-OMS-009 Log + RDMA (profile B) | FAIL — attribution (`decode-bad-log`), both compilers | PASS, both releases, both compilers |
| CPP-OMS-010 + Survivability (profile C) | FAIL — attribution, both compilers | PASS, both releases, both compilers |
| CPP-OMS-011 native WSS | FAIL — offline matrix and unit/mock/shutdown suites complete; plaintext real-Log step fails as 003; the Sleet relay step, Clang and sanitizers were not reached | not run |
| CPP-OMS-012 verified WSS and Close | **PASS** — both releases, A/B/C, both compilers | PASS (exit 6 retained) |
| CPP-OMS-013 staged bundles | **PASS** — 12 bundles, 17 rejection controls, staged WSS, both compilers | not run |

Generated header hashes are identical across both compilers. Queue counters,
subscription ownership and cleanup were asserted by the existing harness in
every passing run. For 003, 004, 008, 009, 010 and 011 the candidate run
stopped at its first cell, so UCI 2.6 was not reached by those scripts.

### Genuine WSS Close evidence (CPP-OMS-012 / 013)

The existing relay harness now takes an explicitly identified corrected-broker
expectation. The original expectation is the default and is unchanged.

| Case (each: 2 releases × profiles A/B/C × 2 compilers = 12) | Exit | Broker Close | TLS shutdown |
| --- | --- | --- | --- |
| Candidate, complete TLS terminator | 0 | exactly one, last broker frame, echoes client payload | `close_notify` sent and received |
| Candidate, staged bundles, empty environment | 0 | exactly one | complete |
| Candidate, deliberately truncated TLS terminator (control) | 6 | exactly one | no `close_notify` |
| Original broker (control) | 6 | none | broker EOF only |

Per-run records: [`wss-close.json`](evidence/cpp-oms-014/wss-close.json).

Each exit-0 run also asserted verified TLS 1.3 with SNI `localhost`, exact
`owp` negotiation, `INIT`/`+OK`/`INFO`, acknowledged `SUB`s, 2/4/6 typed
messages, byte-exact observation by the independent raw peer, reverse `UNSUB`
acknowledgments, `CLOSED close=ok`, `runtime-threads=0`, and an unchanged
socket count.

The relay forwards bytes unchanged and never writes a WebSocket frame. TLS
shutdown waits are bounded to 5 s, and a missing or failed shutdown is recorded
and fails the run. The truncated-terminator control shows that a broker Close
alone does not produce exit 0. The production C++ close policy was not
modified.

In the candidate WSS runs the three decoder-negative documents of profile C
are expected `-ERR Invalid-Message` with no observer `MSG`, and the raw peer
verifies that for each one. Those runs therefore do not exercise the client
decoder; the original-broker control does (9 messages, 3 decoder rejections).

### FileMetadata acceptance (PR #198 implementation)

PR #198's own driver, `scripts/check-cpp-oms-007-file-metadata.sh`, was run
unchanged from a detached worktree of `00b4d0f`, using that script's existing
explicit candidate variables. Nothing from PR #198 was copied into this branch.

| Broker | Result |
| --- | --- |
| Candidate | `failures=0 unavailable configurations=0` — 24 executions × 75 checks: 2 releases × {hash absent, hash present} × {g++, clang++} × {strict, ASan+UBSan, TSan} |
| Baseline | `failures=24` — the 12 hash-present executions fail on the documented blocker (`length 64 != 32`, no delivery). The 12 hash-absent executions fail 3 of 75 checks each, only on the wording of the rejection diagnostic for odd, non-hex and spaced values |

| Requirement, per release | Status |
| --- | --- |
| 32-octet hash present; hash absent | met |
| Multiple distinct valid payloads | met (two payloads: 32 × `0x00`, 32 × `0xFF`) |
| Exact typed hash octets and canonical re-encoding | met (`verify` compares octets and the re-encoded JSON) |
| Invalid-length rejection (31, 33 octets; odd, non-hex, internal space) | met, by a raw publisher, with the facet named |
| Valid recovery on the original subscription | met, after every negative |
| Acknowledged unsubscribe; no post-unsubscribe callback | met |
| Runtime resource cleanup | met for close status and `ams-lacal` threads; that driver does not count sockets |
| Independent wire observation | **not met by that driver** — it has no independent observer of the C++-encoded publication. The raw probe observed the authentic hash-present fixtures byte-exact on the candidate, which is independent but is not the C++ codec's output |

**The original broker blocker for PR #198 is resolved on the candidate.** This
does not make PR #198 merge-ready: its hold, review and remaining acceptance
items are unchanged, and the independent-observer gap above is open.

### Ada

GNAT 14.2.0 only, on the host (Debian 13, glibc 2.41), not in the Deep CI
container. No hosted receipt was produced or verified.

| Campaign | Releases | Original pin (unchanged campaign) | Candidate (same built consumers replayed) |
| --- | --- | --- | --- |
| Task101 DLZ | 2.5, 2.6 | 12 of 12 cells | 0 of 12 |
| Task102 Log | 2.5, 2.6 | 12 of 12 | 0 of 12 |
| Task103 RDMA_InitializeSetup | 2.5, 2.6 | 12 of 12 | 0 of 12 |
| Task104 SurvivabilityRiskLevel | 2.5 | 6 of 6 | 0 of 6 |
| Task105 SurvivabilityRiskLevel | 2.6 | 6 of 6 | 0 of 6 |
| Task106 multimessage | 2.5 | 6 of 6 | 0 of 6 |

The 48 Task101–105 candidate cells stop at the first exchange where the
unchanged driver requires the broker to admit an invalid document
(`not-a-timeZ`, `not-a-dateZ`, `Data "000"`). Later steps of those cells,
including the unsubscribe witness and cleanup, were therefore not reached on
the candidate. Task101 is additionally blocked by broker validation: its
positive corpus is the full DLZ fixture that the candidate rejects.

The 6 Task106 cells behaved differently. The Ada consumer received all 36
typed messages on one connection, the candidate rejected one extra document
(`Log Data "000"`, 40 `-ERR` responses against 39 on the pin), and the driver
then reported each cell incomplete with "unexpected ownership/cleanup wire
unsubscribe count" and killed the consumer. The changed attribution is the
likely cause, but the cleanup accounting was not analyzed further.

Not run against the candidate: Task100, the Task102 constrained-hexBinary
broker control, Task109–115 verified WSS, and every campaign with GNAT 16.1.0.
The AHT and websocket-ada pins were used unchanged; no external dependency
blocker was encountered.

### Rust

`rustc 1.95.0` for the `+1.95.0` stages; stages that call bare `cargo` used
the workspace default (stable 1.98.1).

**The ordinary fail-closed runner exits 101 on the candidate.** It stops at its
first real-UCI stage (RUST-OMS-012, 3 passed / 2 failed). It is `FAIL`, and no
later stage is credited through it. To observe the later stages,
`scripts/cpp_oms_014/independent_rust_python.sh` ran each stage's own command
separately:

| Campaign | Result | Observed |
| --- | --- | --- |
| RUST-OMS-001 Log | FAIL | attribution (`Data "0"`); golden tests pass |
| RUST-OMS-002 RDMA | FAIL | attribution (`not-a-dateZ`); golden tests and independent consumer pass |
| RUST-OMS-003 multimessage | FAIL | attribution (`Data "0G"`) |
| RUST-OMS-004 Survivability | FAIL | attribution (`Data "0G"`); model/codec tests pass |
| RUST-OMS-006 DLZ | BLOCKED_BY_BROKER_VALIDATION | valid `24:00:00.000Z` rejected, both releases |
| RUST-OMS-007 standalone client | BLOCKED_BY_BROKER_VALIDATION | Log, RDMA and Survivability observed, then a timeout waiting for the fourth message (DLZ), both releases. The test log does not show the rejection itself; the attribution rests on the fixture it publishes (`task101/uci2N-full-dlz.json`), which the raw probe shows rejected |
| RUST-OMS-008 reconnection, RUST-OMS-009 WSS, 2,000-iteration join | BLOCKED_BY_BROKER_VALIDATION | not executed: same test function aborted in RUST-OMS-007 |
| RUST-OMS-010 FileMetadata | FAIL | test expects rejection of a valid hash; the candidate admits it |
| RUST-OMS-012 OrdersMetadata | FAIL | attribution (`not-a-dateZ`) |
| Worker-lifecycle procfs controls; runtime lifecycle | PASS | 8 and 7 tests |
| Tasks 049, 050, 051, 071, 077; real PositionReport; real SubsystemStream | PASS | 1 test each |
| Task 052 hexBinary; Task 053 constrained binary | FAIL | recorded pinned outcome changed |

### Python

CPython 3.11.17 and 3.13.16, `websockets` 17.2, normal and `-O`.

| Campaign | Result | Observed |
| --- | --- | --- |
| PY-005, 006, 007, 008, 010, 011, 012 | PASS | both interpreters, both policies |
| PY-009 DateTime | BLOCKED_BY_BROKER_VALIDATION | `ServerRejection: Invalid-Message` on the valid `2000-02-29T23:59:60+14:00` publication; `-O` not reached |
| Registered runner (`python/qualification/run.py sleet`) | FAIL | 12 of 13 pass in all four interpreter/policy runs. The hexBinary transport test fails its "at least one transport-to-decoder rejection" assertion because every invalid payload is now broker-rejected |
| Owned runner (`scripts/run-owned-python.py sleet`) | NOT_RUN | refuses a non-pinned broker checkout by design |

Inside the registered runner's passing tests: authentic Log, RDMA and
Survivability reception, choice, duration, network addresses, abstract values,
NATO special words, whitespace behavior, and the standalone client's
verified-WSS suites, for both releases. Because the runner as a whole failed,
these are reported as observations, not as a qualified runner. Broker-versus-
decoder attribution is printed per payload in each test's observation line.
No production Python code was changed.

## PR #198 and PR #208 blocker status

Neither PR was merged, retargeted, closed, edited or commented on. Both
engineering holds stand.

| Blocker | Source | Status on the candidate |
| --- | --- | --- |
| Valid 32-octet hash rejected (`length` counted in characters) | PR #198 | **Resolved** |
| hexBinary leading/trailing XML whitespace not normalized | PR #208 | **Resolved** |
| Valid `24:00:00.000Z` rejected | PR #208 | **Still present** |
| Valid `2000-02-29T23:59:60+14:00` rejected | PR #208 | **Still present** (as is `23:59:60Z`) |
| PR #208's updated OMS expectations (for example OrdersMetadata `BROKER_REJECTED`) | PR #208 | **Not yet qualified** — that branch was not executed against this candidate |
| Complete Ada, Deep CI and TLS matrix on a corrected broker | PR #208 | **Not yet qualified** |

PR #208 was tested against the earlier length-only correction `94796da`. Its
pin, lockfile change (it moves `sleet-client` to the fork) and acceptance
assertions were not copied. Its methodology was reused: explicit identity with
commit, tree and clean-source verification, a real broker build with compiler
and digest reporting, and broker-rejection-with-recovery assertions.

## Remaining failures and limits

1. **Broker (blocking):** valid hour-24 and second-60 `xs:time`/`xs:dateTime`
   values are rejected. Dependent campaigns: RUST-OMS-006/007/008/009 and the
   join test, PY-009, and Ada Task101.
2. **Broker (non-blocking today):** XML whitespace padding of temporal values
   is not collapsed. No existing fixture depends on it over the wire.
3. **OMS harness:** 27 campaigns assert pinned-broker behavior and need
   broker-aware expectations before they can qualify a corrected broker.
4. **Not executed on the candidate:** see `NOT_RUN` rows and the Ada section.
5. **Environment:**
   - Everything ran on one developer host; nothing ran in hosted CI.
   - Boost 1.83 headers came from a local extraction via `CPLUS_INCLUDE_PATH`
     because the host has no system Boost headers.
   - `scripts/test_*.py`: 306 run, 299 pass, 5 skipped, 2 errors in
     `test_perf005_profile` because `strace` is not installed
     (`BLOCKED_BY_ENVIRONMENT`, unrelated to this change).
6. **Evidence location:** raw logs are in local scratch
   (`/home/zboll/cpp-oms-014-scratch/final`, `final-ada`, `pr198-eval`). Only
   the summaries under `docs/evidence/cpp-oms-014/` are committed.

## Proposed next corrective work

1. **Sleet, own minimal fix branch merged into `bugfixes`:** admit
   `24:00:00` with zero minutes, seconds and fraction, admit second `60`, and
   collapse XML whitespace before temporal validation, while still rejecting
   `24:00:01`, `24:01:00` and second `61`. Report it upstream as well, since
   the code is upstream's.
2. **OMS, separate PR (PR #208 is the natural place):** broker-aware
   expectations that require `BROKER_REJECTED`, no observer `MSG` and recovery
   for the documents listed above when a corrected broker is explicitly
   identified. Keep end-to-end decoder coverage by adding transport negatives
   that a corrected broker still admits (the probe identifies impossible
   calendar dates and offsets beyond ±14:00). Update the Task 052/053 and
   RUST-OMS-010 recorded outcomes.
3. **Then requalify the new candidate commit:** ordinary runner to exit 0,
   both Ada compilers including the constrained-hexBinary control and
   Task109–115, the Python owned runner, and the CPP-OMS-011 relay step.
4. **`sleet-client`:** qualify and review any migration separately.
5. **PR #198:** add an independent observer of the C++-encoded FileMetadata
   publication to its driver.

## Reproduction

```bash
S=$(mktemp -d)   # external scratch
git clone --no-checkout https://gitlab.com/zackboll/sleet.git "$S/candidate"
git -C "$S/candidate" checkout --detach 8c2dd454d4d560959f2a707a2e0a28f95212bc75
(cd "$S/candidate" && cargo +1.95.0 build --release --locked -p sleet)
git clone --no-checkout https://github.com/open-arsenal/ams-gra-hello-world-sk-infra-sleet "$S/baseline"
git -C "$S/baseline" checkout --detach e38f61d8ce0d75c8508434a52f2ed77c69cf6a3b
(cd "$S/baseline" && cargo +1.95.0 build --release --locked -p sleet)
export AMS_GRA_UCI_2_5_ROOT=$(scripts/fetch-pinned-uci-2.5.sh "$S/uci25")
export AMS_GRA_UCI_2_6_ROOT=$(scripts/fetch-pinned-uci-2.6.sh "$S/uci26")

# Raw admission probes and comparison (needs only python3 and cargo)
for b in baseline candidate; do
  python3 -B scripts/cpp_oms_014/admission_probe.py run $b --checkout "$S/$b" \
    --target "$S/target-$b" --schema25 "$AMS_GRA_UCI_2_5_ROOT" \
    --schema26 "$AMS_GRA_UCI_2_6_ROOT" --out "$S/admission-$b"
done
python3 -B scripts/cpp_oms_014/admission_probe.py compare \
  "$S/admission-baseline/admission.json" "$S/admission-candidate/admission.json"

# Explicit candidate selection for the existing harnesses
export AMS_GRA_QUALIFICATION_BROKER=candidate
export AMS_GRA_QUALIFICATION_BROKER_REPOSITORY=https://gitlab.com/zackboll/sleet.git
export AMS_GRA_QUALIFICATION_BROKER_REVISION=8c2dd454d4d560959f2a707a2e0a28f95212bc75
export AMS_GRA_QUALIFICATION_BROKER_TREE=4bdd8f050e027d9028bcdab08d10f46d6b0582cf
export PY006_PYTHONS="python3.11 python3.13" RUNNER_TEMP="$S/tmp"; mkdir "$RUNNER_TEMP"

scripts/run-real-sleet-test.sh "$S/candidate"            # ordinary runner; exit 101 today
scripts/cpp_oms_014/independent_rust_python.sh "$S/candidate" "$S/stages"
scripts/check-cpp-oms-005-amti-settings.sh "$S/cpp005" "$S/candidate"
CXX=g++     scripts/cpp_oms_014/cpp_client_campaign.sh "$S/client-gcc"   "$S/candidate"
CXX=clang++ scripts/cpp_oms_014/cpp_client_campaign.sh "$S/client-clang" "$S/candidate"

# Original-broker controls on the same client binaries: unset the four variables
unset "${!AMS_GRA_QUALIFICATION_BROKER@}"
CXX=g++ scripts/cpp_oms_014/cpp_client_campaign.sh "$S/client-gcc" "$S/baseline" \
  'cpp-oms-0(09|10|12)$' -baseline
```

Ada: run `scripts/task096/setup.py` and the unchanged `scripts/task10N/qualify.py`
on the default pin, then, with the four variables set,
`scripts/cpp_oms_014/ada_candidate_cells.py --task 10N --campaign … --sleet "$S/candidate" …`.
Task102 needs the Ada deep-pack worker environment (`ADA_DEEP_REAL_ALR`,
`AMS_GRA_ADA_BUILD_JOBS=1`, the `alr` wrapper) for its constrained control.

PR #198: from a detached worktree of `00b4d0f`, with
`CPP_OMS_007_SLEET_CANDIDATE_REV` and `CPP_OMS_007_SLEET_CANDIDATE_TREE` set
to the candidate identity, run
`bash scripts/check-cpp-oms-007-file-metadata.sh SCRATCH "$S/candidate"`.

## Hosted CI

This PR requires exact-head `PR smoke` and `OMS Trusted PR Signal`. Neither
executes any candidate campaign: PR smoke never fetches real UCI or builds
Sleet. **Every candidate result in this document was produced locally and is
not covered by hosted CI.** PR smoke is not cross-language qualification.