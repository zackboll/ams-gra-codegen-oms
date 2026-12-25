# CPP-OMS-015 — uninhabited abstract members in C++ OMS JSON codecs

This qualifies the **offline C++ codec**, not broker acceptance or
interoperability. No Sleet source or pin, engineering hold or live broker
campaign was touched.

## Baseline

[PR #233](https://github.com/zackboll/ams-gra-codegen-oms/pull/233)
(CPP-OMS-014) was merged before `main` was refreshed; `main` was
`c0457a9f1a853ec8283884a126f42294b0c01006`. The whole-release sweep reproduced
643/722 and 646/725 codec READY, with 22 messages per release blocked first by
an uninhabited abstract member and 11 by Unicode 3.1.

## Cause

The model already had a representation: under `--world closed-schema`, Task 026
generates **no storage** for an optional (`0..1`, non-nillable, unconstrained)
member whose abstract type has no concrete descendant. The C++ codec analyzer
rejected exactly those members. The Rust codec already skipped them.

## Semantics

| Occurrence of an uninhabited type | C++ codec |
| --- | --- |
| Optional `0..1` Record member | No model member. Never encoded. A present JSON member, including `null`, `{}` and `[]`, is rejected as `unknown member`. |
| Required member | Unsupported; nothing is generated. |
| Repeated member, `0..n` or `0..*` | Unsupported; nothing is generated. |
| Nillable member | Unsupported; nothing is generated. |
| Choice alternative | Unsupported; nothing is generated. |
| Message payload | Unsupported; nothing is generated. |
| Any of the above under `--world open-extensions` | Unsupported; nothing is generated. |

No concrete type, placeholder value or public API is added. Model and service
API headers are byte-identical to the baseline.

**This depends on the caller's closed-schema assertion.**
[ADR-0004](adr/0004-open-extension-points.md) records that UCI intends these
types as open extension points. A peer that sends a privately defined extension
is rejected with an error. The value is not silently dropped, but the message
cannot be received by this codec.

### Empty collections

An empty list is faithful wire data, but the generated model contract has no
representation for it: Task 026 and ADR-0004 deliberately do not lower a
repeated uninhabited member, so model projection itself fails. A codec cannot
add it without changing that contract. This is unchanged.

The pinned schemas have 13 uninhabited member sites per release: 12 are `0..1`
and one is `0..unbounded` (`DisseminationSubplanType.ExtensionCommand`, type
`SourceCommandEXT`). The last one is **not** among the 22 messages. It keeps six
messages per release projection-blocked: `ProductOrFileDisseminationPlan`,
`…Report`, `…Request`, `…Task`, `QueryDataRequestStatus` and
`ResendDataRequestStatus`.

## Whole-release readiness

| UCI | Codec before | Codec after | Newly READY | Lost |
| --- | ---: | ---: | ---: | ---: |
| 2.5 | 643/722 (89.06%) | 665/722 (92.11%) | 22 | 0 |
| 2.6 | 646/725 (89.10%) | 668/725 (92.14%) | 22 | 0 |

Model readiness is unchanged (676/722 and 679/725). The 22 gains are exactly
the messages blocked first by an uninhabited member. No other message changed
blocker. `Task` renders four more declarations and is still blocked by Unicode
3.1.

| Remaining blocker | UCI 2.5 | UCI 2.6 |
| --- | ---: | ---: |
| Unicode 3.1 String profile (codec) | 11 | 11 |
| Cyclic model dependencies (projection) | 40 | 40 |
| Repeated `SourceCommandEXT` (projection) | 6 | 6 |

The per-message ledger is
[`evidence/cpp-oms-015-uninhabited/readiness.tsv`](evidence/cpp-oms-015-uninhabited/readiness.tsv).
The CPP-OMS-014 limitation on derived types substituted for a concrete declared
type still applies: READY does not mean every schema-valid document is accepted.

## R1: historical Task 060 parent baseline

The first qualification of `04d32d70178287c0995428d3a61c145eb8b4e643` had one
failed gate, `pinned-uci_alternating_ascii` (exit 101), at
`uci_alternating_ascii.rs:139`: the unsupported String set was empty instead of
the 19 Task 060 names.

This was a stale expectation, not a codec regression. The target asserts the
unsupported baseline of its parent `263df8be`; Task 060 and its successors
implemented those names. It failed identically (exit 101) on main `c0457a9f`
and on refreshed main `8d3a544`. No workflow or script runs it, and without the
pinned roots it returns early. The local follow-on script had set the roots for
every `uci_*` target.

The correction marks it `#[ignore]` with that reason. Its assertions are
unchanged, and `uci_alternating_admission` and `uci_alternating_after` remain
the executable gates. The branch was also rebased onto `8d3a544`, so the
qualification was repeated on the new source identity.

At `263df8be` itself the target is not yet in the tree. With the unchanged file
from `8d3a544` copied in, it passed (1 passed, 19 exact names for each release).
An earlier attempt at that commit is recorded as exit 101. Its log was
overwritten; file timestamps indicate it ran before the file was copied in, but
that is an inference. The `ignored` result of this target on the candidate is not
evidence for the historical baseline.

## Reproduce

```sh
python3 -B scripts/check-cpp-oms-015-uninhabited.py \
  --cli "$CANDIDATE_CLI" --baseline "$BASELINE_CLI" \
  --uci-2-5 "$AMS_GRA_UCI_2_5_ROOT" --uci-2-6 "$AMS_GRA_UCI_2_6_ROOT" \
  --scratch "$(mktemp -d)/qualification"
```

## Qualification

| Identity | Value |
| --- | --- |
| Qualified commit | `b1fee0183e286b31cd253f7fa4d374fe5bc94996` |
| Qualified tree | `8ff25f013e3947a86c1d3a922fc67fcd4cd4c2c1` |
| Baseline commit | `8d3a544f4f26ebe60a7bcf9334375f9087ec9a49` |
| Candidate CLI SHA-256 | `45842f15f098a2689e6a71a763b62376a9bbd4e53d7af8303f60724d7a94d54a` |
| Baseline CLI SHA-256 | `87f485ad5db5945a3c3a6806b310ce843fe4a06ddf33ff16312ed834f6fd53cb` |

Local toolchain: rustc 1.98.1, GCC 14.2.0, Clang 19.1.7. Later commits on this
branch change documentation and evidence only.

All 52 recorded gates exited 0. The first supervisor stopped after starting the
Task 077B layout gate (the host's OOM killer ran about 90 seconds later, the
probable cause). A second supervisor ran that gate and the unexecuted ones on the
same clean commit; completed passing gates were not rerun.

### Campaign

The campaign recorded 736 commands, not counting the baseline codec attempts.

- All 44 newly READY codecs compiled with GCC and Clang. This is compilation only.
- The synthetic consumer (33 rejections) and authentic `CommSupportStatus`,
  `CommSupportCommandStatus` and `OpNotification` in both releases ran under GCC
  and Clang strict, ASan+UBSan and TSan.
- The CPP-OMS-014 polymorphic and control matrix ran in the same six
  configurations (20 compiles and 25 runs each).
- 45 baseline codec attempts exited 1 as expected negative controls; the other 24
  produced byte-identical output.
- No-codec and cross-backend parity: 59 pairs, 472 runs, 0 mismatches.

### Other gates

- `cargo fmt`, `clippy -D warnings`, and `cargo test --workspace`: 1597 passed,
  0 failed, 9 ignored.
- Python unit tests, C++ PR smoke, actionlint, the CI layout, wrapper and compiler
  placement scripts, the Task 050–054 blocks and the Task 061 fast helper.
- Every `uci_*` suite in release mode with both pinned roots, the XSD binary
  provenance test, and the Task 072 and 073 pinned tests on both releases.

**Not run:** Deep CI (it does not run on pull requests), including the pinned
Task 069 diff and the real-Sleet Task 077 test; the opt-in Task 076, 078 and 079
tests. No live broker or interoperability claim is made.

The [OMS coverage dashboard](oms-coverage.md) is not regenerated by this change;
its figures describe the source it recorded.
