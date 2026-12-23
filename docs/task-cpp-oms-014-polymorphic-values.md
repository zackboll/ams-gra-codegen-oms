# CPP-OMS-014 — closed-schema polymorphic values in C++ OMS JSON codecs

This qualifies the **offline C++ codec**, not broker acceptance or
interoperability. No Sleet source or pin, engineering hold, PR #198/#208/#228 or
canonical Sleet MR !2 was changed, and no live broker campaign was run. The
"CPP-OMS-014" Sleet documents and `scripts/cpp_oms_014*` belong to a separate,
earlier work item that used the same number.

**This is not full polymorphic schema conformance.** It covers the closed sums
the generated model already has for abstract types. It does not accept derived
types substituted for a concrete declared type, and the largest alternative sets
in the pinned schemas (722 and 725) have not been compiled or run.

## Baseline

[PR #232](https://github.com/zackboll/ams-gra-codegen-oms/pull/232) was merged;
`main` was `ba355929e4b5142ca4c4e95e601780da1260a681`. The open PRs were #198,
#208 and #228; none implements this codec. The whole-release sweep reproduced
571/722 and 574/725 codec READY, with an abstract `$type` first blocker on 84
messages in each release.

## Semantics

The authority is OMSC-SPC-013 Rev B §6.1.2 (see
[Task 051](task-051-member-qname-provenance.md)). The model is unchanged: an
abstract type used as a value is a `std::variant` over its concrete transitive
descendants.

| Topic | Behavior |
| --- | --- |
| Identity | The concrete complexType's own QName: bare in the OAM namespace, `{namespace}local` otherwise. |
| Decode | `$type` is required, even with one alternative. It must be a string naming an alternative of that variant. A type is never inferred from members. |
| Members | The selected type's effective (inherited and own) members, validated by its checked factories. |
| Encode | `$type` first, then members in schema order. |
| Diagnostics | A bad identity is reported at `….$type`, a missing one at the value; repeated values carry their index. |
| Failure | No partial value or text is returned. Duplicate members (after escape decoding) are syntax errors. |
| Shapes | Required, optional, bounded and unbounded members, Choice alternatives, message payloads and polymorphic values inside polymorphic values. |

Unsupported, failing closed:

- `--world open-extensions`.
- A derived type where the declared type is **concrete**. XSD permits this
  substitution, but the model stores exactly the declared type, so a derived
  `$type` is rejected there. The raw XSD audit counts 133 concrete types with
  derivations that are used as member types. READY does not mean every
  schema-valid document of a message is accepted.
- Abstract types with no concrete descendants, including optional members.
- Cyclic model dependencies.
- A concrete alternative with no target namespace, or two with the same
  identity.

The Rust codec uses the same required-`$type` contract. The Ada codec does not
support polymorphism.

## Schema audit

| | UCI 2.5 | UCI 2.6 |
| --- | ---: | ---: |
| Abstract complex types | 70 | 70 |
| Used as a value | 52 | 52 |
| … with concrete descendants | 39 | 39 |
| … with none | 13 | 13 |
| Not used as a value | 18 | 18 |
| Alternatives across inhabited types | 1014 | 1016 |
| Largest alternative set | 722 | 725 |

Derivation is by extension only; neither release declares `block`, `final` or a
substitution group. **The largest alternative set in any newly READY message is
22** (`RecordDRLE`), so sums of the largest schema size have not been compiled
or run.

## Whole-release readiness

| UCI | Codec before | Codec after | Newly READY |
| --- | ---: | ---: | ---: |
| 2.5 | 571/722 (79.09%) | 643/722 (89.06%) | 72 |
| 2.6 | 574/725 (79.17%) | 646/725 (89.10%) | 72 |

Model readiness is unchanged (676/722 and 679/725) and no message or renderable
declaration was lost. Of the 84 messages previously blocked first by `$type`,
12 in each release now stop at an uninhabited abstract member.

| First remaining codec blocker | UCI 2.5 | UCI 2.6 |
| --- | ---: | ---: |
| Uninhabited abstract member | 22 | 22 |
| Unicode 3.1 String profile | 11 | 11 |

A further 46 messages in each release are blocked at model projection (cyclic
value dependencies or a required type with no concrete descendants). The
**largest remaining codec boundary** is the uninhabited abstract member. This is
a first-blocker count, not a prediction of gains.

The per-message ledger is
[`evidence/cpp-oms-014-polymorphic/readiness.tsv`](evidence/cpp-oms-014-polymorphic/readiness.tsv).

## Qualification

The synthetic consumer
([`polymorphic_consumer.cpp`](../tests/cpp-codec/polymorphic_consumer.cpp)) holds
hand-authored documents and typed values. The authentic consumer
([`authentic_polymorphic_consumer.cpp`](../tests/cpp-codec/authentic_polymorphic_consumer.cpp))
covers `SystemMetadata`, `SubsystemStatus` and `OpZone` in both releases. The
offline C++ PR smoke lane requires the synthetic marker.

```sh
python3 -B scripts/check-cpp-oms-014-polymorphic.py \
  --cli "$CANDIDATE_CLI" --baseline "$BASELINE_CLI" \
  --uci-2-5 "$AMS_GRA_UCI_2_5_ROOT" --uci-2-6 "$AMS_GRA_UCI_2_6_ROOT" \
  --scratch "$(mktemp -d)/qualification"
```

### Six-configuration campaign

The campaign ran on commit `ff554bb39fd4bada1b05f820fcc39abc0301cf9e` (tree
`e35c6ea3968731bfc717ebb105fea73871664069`) with a clean worktree, using
candidate CLI SHA-256
`41a0b6071ebdded10c6e23e6c64a60ae3a43d60aded58ccabc8c3998130fad9e`. It exited
**0** with 378 recorded commands, not counting the baseline codec attempts.

| Configuration | Compiles | Runs | Exit |
| --- | ---: | ---: | ---: |
| GCC 14.2 strict C++17 | 20 | 25 | 0 |
| Clang 19.1.7 strict C++17 | 20 | 25 | 0 |
| GCC ASan+UBSan | 20 | 25 | 0 |
| Clang ASan+UBSan | 20 | 25 | 0 |
| GCC TSan | 20 | 25 | 0 |
| Clang TSan | 20 | 25 | 0 |

Each configuration ran the synthetic polymorphic consumer, the three authentic
polymorphic messages and `DLZ` / `DLZ_RequestStatus` in both releases, and the
Choice, temporal, TimeZulu, hexBinary, String, Float32 and Float64 controls.

### Test suites and gates

All of these exited 0 on the same source:

| Gate | Passed | Ignored |
| --- | ---: | ---: |
| Core, C++ backend and XSD frontend crates | 688 | 0 |
| `cpp_codec` and `service_codec` | 62 | 0 |
| Eight pinned-schema `uci_*` suites (release) | 28 | 0 |
| `uci_alternating_after` (release) | 3 | 0 |
| 23 further CLI suites | 205 | 2 |
| Task 061 fast helper (9 invocations) | 9 | 0 |
| 30 remaining CLI suites (`cargo test --workspace` remainder) | 100 | 4 |
| Remaining workspace crates | 1160 | 2 |

Ignored tests, reconciled against the workflows:

| Ignored test | Mandatory CI requirement | Local result |
| --- | --- | --- |
| Task 072 `pinned_data_record_list_management_request` | None; opt-in, no workflow reference | Run separately: passed on 2.5 and 2.6 |
| Task 073 `pinned_vertical_keeps_closed_admission_and_open_guard` | None; opt-in, no workflow reference | Run separately: passed on 2.5 and 2.6 |
| Task 069 `task069_real_uci_semantic_diff` | Deep CI `real-uci` | Not completed locally at delivery; not claimed |
| Task 078 `task078_pinned_static_impact` | None found | Not run |
| Task 079 `task079_pinned_service_impact`, `task079_prepare_pinned_evidence` | None found | Not run |
| Task 076 `task076_broker` | Explicit broker campaign | Not run (no live broker work) |
| Task 077 `task077_real_sleet_client_policy` | Deep CI `real-sleet` | Not run (needs a real Sleet build) |

Deep CI runs on `main` and manual dispatch, not on pull requests. It has **not**
been run for this branch, and the local results above do not replace it.

Also passing: the unchanged `ci.yml` blocks for Tasks 050–054, C++ PR smoke
(with external Boost 1.83 headers), 49 smoke router tests, the Task 060/061
wrapper checks and 472 no-codec and cross-backend parity runs with no
mismatches. `.github` and the CI qualification inventory are unchanged.

Seven baseline codec attempts exited **1** as expected negative controls (one
synthetic and six authentic selections): the baseline rejected each at the
`$type` discriminator and wrote no files. The other 17 baseline codec attempts
exited 0 with byte-identical output. Model and service API headers matched the
baseline, and repeated generation was byte-identical.
