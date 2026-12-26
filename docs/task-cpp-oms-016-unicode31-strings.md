# CPP-OMS-016 — Unicode 3.1 String profiles in the C++ OMS JSON codec

The C++ model has carried checked types for the three Task 066 profiles since
[Task 066](task-066-unicode-string-profiles.md). The codec did not admit them.
It now does, through the same checked factories. No validator, table, public
model type or service API signature is added or changed.

## Supported profiles

Exactly the three rows of the shared classifier, matched on the complete
effective facet set and never on a declaration name. In the pinned releases they
are:

| Pinned declaration | `length` | Alternatives |
|---|---:|---|
| `NITF_DateType` | 8 | `CCYYMMDD` shape, or eight spaces |
| `NITF_DateAndTimeType` | 12 | `CCYYMMDDhhmm` shape, or twelve spaces |
| `NITF_MSTGTA_TargetLocationType` | 21 | degrees-minutes-seconds, or signed decimal degrees |

- **Repertoire:** `\d` is Unicode **3.1.0** `General_Category=Nd` (248 code
  points, 21 ranges, including the supplementary U+1D7CE..U+1D7FF). Every other
  position is an authored ASCII set or literal. Digits assigned after 3.1 are
  rejected; U+1369..U+1371, `Nd` in 3.1 only, are accepted.
- **Authority:** `UnicodeData-3.1.0.txt`,
  <https://www.unicode.org/Public/3.1-Update/UnicodeData-3.1.0.txt>, SHA-256
  `8e57884da0da3a66782b8a6332a601fccbcae9ed0060e12501aca02fa56ffecd`. The ranges
  are compiled into the generated model. No host Unicode data or locale is read.
- **Length:** Unicode scalar values, not UTF-8 bytes or UTF-16 units.
- **Text:** no `whiteSpace` facet, so the String default `preserve` applies.
  Nothing is trimmed, collapsed, normalized or digit-folded.
- **JSON:** any JSON spelling of a value (raw UTF-8 or `\u` escapes, including
  surrogate pairs) decodes to the same scalar values. Encode writes raw UTF-8
  with only the mandatory escapes. Ill-formed UTF-8 and lone surrogates are
  rejected before validation.
- **Semantics:** these are lexical profiles. A date such as `20260230` is
  accepted; no calendar or coordinate interpretation is performed.

## Limitations

- Any neighbouring facet set stays `NOT READY` and writes nothing: a different
  `length`, `minLength`/`maxLength` instead of `length`, an explicit
  `whiteSpace`, or a changed, missing or extra alternative.
- This is not general `\d`, `\p{...}` or regular-expression support.
- The only XSD class escapes in either pinned release are in these three types.
- No broker, transport or interoperability claim is made.

## Generated output

`service_codec.hpp` gains, for these declarations, the ordinary checked-text
pair preceded by a three-line provenance comment. `oam.hpp` and
`service_api.hpp` are unchanged.

## Tests

- Synthetic fixture: `tests/fixtures/cpp-codec/unicode31/`. Its restrictions are
  the pinned ones under generic names, in required, optional, repeated and
  Choice placements.
- `tests/cpp-codec/unicode31_consumer.cpp`: authored documents and rejections,
  the frozen Task 066 corpus (560 rows), every Unicode scalar value in one `\d`
  slot of each profile, and concurrent use.
- `tests/cpp-codec/unicode31_oracle.py`: 43,768 reference verdicts derived from
  the XSD facets and the frozen `Nd` set with Python's regex engine.
- `tests/cpp-codec/authentic_unicode31_consumer.cpp`: hand-authored documents
  for four authentic messages.
- PR smoke runs the synthetic consumer and oracle offline with `g++`.

## Reproduce

```sh
python3 -B scripts/check-cpp-oms-016-unicode31.py \
  --cli "$CANDIDATE_CLI" --baseline "$BASELINE_CLI" \
  --uci-2-5 "$AMS_GRA_UCI_2_5_ROOT" --uci-2-6 "$AMS_GRA_UCI_2_6_ROOT" \
  --ucd UnicodeData-3.1.0.txt --scratch "$(mktemp -d)/qualification"
```

## Readiness

Offline, `--world closed-schema`, pinned releases, baseline `main` at `e9f11bc`.

| UCI | Messages | Model ready | Codec before | Codec after | Newly ready | Lost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2.5 | 722 | 676 | 665 | 676 (93.63%) | 11 | 0 |
| 2.6 | 725 | 679 | 668 | 679 (93.66%) | 11 | 0 |

Newly ready in each release: `AO_CapabilityStatus`, `AO_SettingsCommand`,
`PO_Activity`, `PO_Capability`, `PO_CapabilityStatus`, `PO_Command`,
`PO_SettingsCommand`, `SAR_CapabilityStatus`, `SAR_Command`,
`SAR_SettingsCommand` and `Task`.

**Remaining blockers.** No model-ready message has a C++ codec blocker. The other
46 globals per release fail at model projection: 40 cyclic by-value
dependencies and 6 with no concrete descendant. Under `open-extensions`, C++ is
unchanged at 571/722 and 574/725; 151 globals per release are blocked by open
abstract values.

Evidence: [`docs/evidence/cpp-oms-016-unicode31/`](evidence/cpp-oms-016-unicode31/).
The [dashboard reconciliation](oms-coverage.md) compares all 28,940 four-language
evaluations with the archived baseline. The 66 changed cells are closed-schema
C++ codec cells from CPP-OMS-015 (44) and this task (22).

## Qualification

| Identity | Value |
| --- | --- |
| Qualified commit | `89ce9b8c45852b5a156e6acaa6d4cf706a8d96e2` |
| Qualified tree | `a462a700d9fb13be17517b36804cc6505245958a` |
| Base commit | `e9f11bc4a7b4a2b34afb7cce85e051358888e477` |
| Candidate CLI SHA-256 | `d7e7c37ac449b59f774d4a7001223226a3a0212e2a34b6989a3bf23d2524e341` |
| Baseline CLI SHA-256 | `45842f15f098a2689e6a71a763b62376a9bbd4e53d7af8303f60724d7a94d54a` |

Local toolchain: rustc 1.98.1, GCC 14.2.0, Clang 19.1.7. Later commits on this
branch change documentation and evidence only. All 60 recorded gates exited 0
under one supervisor, with none skipped or resumed.

### Campaign

374 recorded commands, not counting the expected baseline codec rejections.

- All 22 newly ready authentic codecs compiled with GCC and Clang.
- The synthetic consumer and hand-authored documents for `AO_CapabilityStatus`,
  `SAR_CapabilityStatus`, `AO_SettingsCommand` and `SAR_SettingsCommand` in both
  releases ran under GCC and Clang strict C++17, ASan+UBSan and TSan.
  The other seven newly ready messages per release are compiled only.
- The reference oracle was re-derived from the hash-checked UCD file.
- Generated C++ and Rust codecs gave the same verdict and value for 43,768
  documents.
- Previously qualified behavior is controlled by byte identity with the
  baseline: 28 authentic services and 65 fixtures. Their runtime campaigns were
  not rerun.
- No-codec and Rust/Ada parity: 59 pairs, 472 runs, 0 mismatches. Model and
  service API headers are unchanged.

### Other gates

- `cargo fmt`, `clippy -D warnings`, a Rust 1.95.0 `cargo check`, and
  `cargo test --workspace`: 1600 passed, 0 failed, 9 ignored.
- All four PR smoke lanes, the router, Python unit tests, actionlint, the CI
  layout, wrapper and compiler placement scripts, the Task 050-054 blocks and
  the Task 061 fast helper.
- Task 066 fast and pinned gates, every `uci_*` suite in release mode with both
  pinned roots, the XSD binary provenance test, and the Task 072 and 073 pinned
  tests on both releases.

**Not run:** Deep CI (it does not run on pull requests), including the pinned
Task 069 diff and the real-Sleet Task 077 test; the opt-in Task 076, 078 and 079
tests. `uci_alternating_ascii` is an ignored historical baseline. No live broker
or interoperability claim is made.
