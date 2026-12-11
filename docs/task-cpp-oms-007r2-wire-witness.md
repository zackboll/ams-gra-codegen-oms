# CPP-OMS-007R2 — independent FileMetadata wire witness

Status: **OBSERVER_IMPLEMENTATION_COMPLETE**; focused qualification complete
(see ledger); full six-configuration matrix recorded separately when run;
**BLOCKED_BY_BROKER_ADOPTION**. The production Sleet pin stays
`e38f61d8ce0d75c8508434a52f2ed77c69cf6a3b`. The engineering merge hold on
PR #198 is unchanged. Nothing is approved, merged or set to auto-merge.

## Gap closed

R1 already had a generated C++ publisher, a generated typed subscriber and an
independent raw publisher for negatives. Nothing independent checked the
generated publisher's **actual routed wire text**, because the typed subscriber
decodes with the same generated codec. R2 adds an independent raw subscriber.

## Observer

`tests/cpp-lacal/real_file_metadata_sleet.cpp` opens a second
`raw::Client` (`raw_owp_client.hpp`, shared since CPP-OMS-003) to the real broker. It
performs its own WebSocket/`owp` handshake and verbose INIT, and requires
`+OK` and `INFO`. It then sends `SUB file-metadata-wire FileMetadata file.metadata`
and requires `+OK`. The SID is distinct from the runtime's generated `sub-N`.

Assertions live in `tests/cpp-lacal/file_metadata_wire.hpp`, which includes
only `check.hpp` and no generated, codec, service-API or LA-CAL header:

* `expect_msg` makes a byte-exact comparison of the whole frame:
  `MSG <sid> {"FileMetadata":<golden>}`. This covers the SID, the envelope, every
  populated field and every omitted optional field.
* `expect_hash` independently extracts `SHA_2_Hash` from the raw text and requires either
  absence or **exactly 64 characters, all in `[0-9A-F]`, equal to a literal**
  64-zero or 64-`F` string written in the header.
* `expect_silence` requires no frame within a bounded wait. It is used after
  every valid publication, so it detects duplicates.

Golden bodies come from `file_metadata::document()`, which is handwritten text and not codec output. A
filename suffix makes every publication distinct, so a stale or misrouted frame
cannot match.

## Test sequence (each release, hash-present and hash-absent tests)

1. Three generated publications: payload 0 (zero octets) and payload 1
   (maximum octets), with the hash present or absent according to the test, and a hash-absent
   document. Each requires generated publish `+OK`, exactly one exact observer
   MSG, the exact typed value (fields and hash octets via `fm::verify`) from a
   copy retained after the publisher's temporary is destroyed, no decoder
   event and observer silence.
2. Eleven raw negatives (31/33 octets, odd length, non-hex, interior space
   short and 64-character, JSON null/number/boolean/object/array). Each requires the **exact**
   corrected-broker `-ERR Invalid-Message ...` text at
   `FileMetadata.MessageData.SHA_2_Hash`.
3. After **each** rejection, a uniquely named valid recovery publication must
   be the very next frame on both original subscriptions. Sleet queues a PUB's
   deliveries before it sends that PUB's status, and per-connection delivery
   is FIFO. A routed rejected document would therefore appear before the
   recovery and fail the exact comparison. No sleep-only proof is used.
4. Typed UNSUB, which the runtime acknowledges as verbose `+OK`. A following publication reaches the
   observer exactly once. There is no typed callback and no `unknown_subscription` event.
5. Observer `UNSUB` with `+OK`, then a sentinel SID on the same raw connection and two
   publications. Exactly the two sentinel frames arrive, in order, and nothing
   for the removed SID arrives.
6. Raw connections closed, then runtime closed. Delivered count equals the
   observed typed values. Zero decode errors, handler exceptions, unknown SIDs,
   discarded or dropped events. The socket-descriptor count returns to its initial value,
   and no `ams-lacal` worker remains.

Exact summaries: hash-present **1 test / 170 checks**, hash-absent
**1 test / 142 checks**. Direct codec negatives (`file_metadata_consumer.cpp`,
2 tests / 42 checks), synthetic 272/67, boundaries 98 and the 5/5 codec mutants
are unchanged.

## Broker identity

`scripts/check-cpp-oms-007-file-metadata.sh` defaults to the original pin. A
corrected broker is selected only when
`CPP_OMS_007_SLEET_CANDIDATE_{REPOSITORY,REV,TREE,LOCK_SHA256}` all equal:

| | Repository | Commit | Tree | Cargo.lock SHA-256 |
|---|---|---|---|---|
| Original (default) | `https://github.com/open-arsenal/ams-gra-hello-world-sk-infra-sleet` | `e38f61d8ce0d75c8508434a52f2ed77c69cf6a3b` | `7e705f4eb5f658957bd414b4abc8207311f3c1e4` | `744f8610…f090ac` |
| Corrected | `https://gitlab.com/zackboll/sleet.git` | `53393423af7078000b07176a24bf4b838fbe8e48` | `20fc993bd5860c53c5cc1edd2063c6a3ac2bdd60` | `be57e8d7…e08437` |

These are the same values as the CPP-OMS-014 `corrected-53393423` descriptor
(PR #228). PR #228 is unmerged, so the identity is stated here, not imported.
The driver also requires a matching origin URL, a detached HEAD, a clean
checkout before and after the build, a lockfile digest match, and a build target
outside both trees. It builds with `cargo +1.95.0 build --release --locked`. A
branch name (`bugfixes`), a partial identity or a wrong tree fails closed with
exit 2 (verified). The corrected identity against the original checkout fails.

Observer mutation controls run only on the corrected broker (strict g++, once
per release). `CPP_OMS_007_CONFIGS` may narrow a **focused** run. The summary then
states `FOCUSED (n/6 ...)` and that it is not a full-matrix pass.

## Original broker (retained failure)

The original pin is still expected to fail and is reported as FAIL:

* hash-present: both generated hash publications are rejected with
  `length 64 != 32`, and the test fails (UCI 2.5 strict g++: 20/61 checks failed);
* hash-absent: valid routing passes, but six lexical/length negatives produce
  the original character-counting diagnostics (e.g. `length 62 != 32`,
  `length 5 != 32`), not the corrected octet/lexical ones (6/142 failed).

## Observer mutation controls

`tests/cpp-lacal/file_metadata_wire_mutations.py` follows the codec-mutant
convention. First the unmodified test must pass. Then each mutant must compile, run against the
real corrected broker, exit nonzero (not a timeout) and have at least one failed
assertion **inside `file_metadata_wire.hpp`**. Detection by the typed
subscriber alone does not count.

| Control | Weakening |
|---|---|
| hash-encoding | generated encoder emits lowercase hexadecimal (valid, routed) |
| optional-field | generated encoder omits a present optional hash (valid, routed) |
| wrong-sid | observer subscribes under the sentinel SID |
| missing-delivery | observer unsubscribes right after subscribing |
| duplicate-delivery | a second observer SID duplicates every delivery |
| rejected-delivered | the "negative" carries a valid hash, so Sleet routes it |
| missing-recovery | the recovery publication is not sent |

## Focused ledger

Evidence: `/home/zboll/cpp-oms-007r2-evidence` (logs, per-test stderr with
every observed frame, exit files, mutant sources/binaries).

Sleet binaries built from the clean exact checkouts with Rust 1.95.0, `--locked`:
corrected `sha256 08a348b44c4d3205704f8b6384d6568ae5fd7d3f9e95066bcf01935312c15982`,
original `sha256 4a2e9ee872d1deaa1a6ce1a1494a2f601660eb57c0df28a447b28a08eba21c94`.

| Check | Result |
|---|---|
| Corrected, UCI 2.5, g++ strict | PASS: with hash 170, without 142 |
| Corrected, UCI 2.6, g++ strict | PASS: with hash 170, without 142 |
| Corrected, UCI 2.5 and 2.6, clang++ strict | PASS: with hash 170, without 142 |
| Codec consumer, both releases, g++ strict | PASS 2 tests / 42 checks |
| Observer mutation controls, UCI 2.5 and 2.6 (g++ strict) | **7/7 detected per release** by observer assertions |
| Original pin, UCI 2.5, g++ strict | FAIL as expected (hash present 20/61; absent 6/142) |
| Identity fail-closed (branch, partial, wrong tree, wrong checkout) | all refused |
| PR smoke router/executor tests | 39 passed |

**Not yet run (full qualification pending):** ASan+UBSan and TSan for both
compilers, and the full source-rebuilt driver. They were deferred to avoid
competing with PR #228's timing-sensitive qualification. The focused cells above
reuse the same strict flags as the driver; runtime objects were rebuilt from
unchanged sources.

Observed wire hashes (corrected, both releases): `0000…0000` (64 digits) once
and `FFFF…FFFF` (64 digits) for the 13 maximum-octet publications in each
hash-present run. They equal the handwritten expectations exactly.
Hash-absent documents carry no `SHA_2_Hash` key.

## Remaining prerequisites

1. Full six-configuration matrix (g++/clang++ × strict/ASan+UBSan/TSan, both
   releases) on the corrected broker, including both-release mutation controls.
   This runs only when PR #228's timing-sensitive qualification is not
   competing for the host. An unavailable configuration is reported as
   QUALIFICATION_ENVIRONMENT_BLOCKED, never passed.
2. Independent review of this witness.
3. Corrected-broker adoption (an approved production pin update via CPP-OMS-014 /
   PR #228), then a mandatory acceptance rerun on the adopted pin.