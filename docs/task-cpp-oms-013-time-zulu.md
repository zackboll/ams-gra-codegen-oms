# CPP-OMS-013 — named TimeZulu in generated C++ OMS JSON codecs

This task qualifies the **offline C++ codec**, not broker acceptance or
interoperability. No Sleet source, dependency pin, hold, PR #198/#208/#228, or
canonical Sleet MR !2 was changed. No live broker campaign was run.

## Baseline and sources

[PR #231](https://github.com/zackboll/ams-gra-codegen-oms/pull/231) was merged and
refreshed `main` was `6a37fcca6c185b642beab67eea18572e73f90ed7` (tree
`b7e9140e15350ba7c865fa61e10c9d936f1f3303`), containing R1
`494d5de88d98dc90f8b3c4664ae451da22016a17`. The only open PRs at refresh were
#198 (constrained hexBinary work in some of the same C++ files), #208 (Sleet
pin/interoperability), and #228 (Sleet qualification on hold). No open PR
implemented this Time codec.

Both root schemas and SecurityMarkings includes were verified against the
repository pins; the public UCI source checkout revisions were verified too:

| UCI | Revision | MessageDefinitions SHA-256 | SecurityMarkings SHA-256 |
| --- | --- | --- | --- |
| 2.5 | `093610b7753944059360d3236770ab446d039556` | `ac9430499e1107371345e04430895c8c9f18578c1a6b022958ca43ae8aa7bf27` | `4a8056f1503234d423a0c2495844ab65387febced62bea58b87d4f343e9e7a0b` |
| 2.6 | `78eb61b6112c8bffa40820c33124b57787fc5bd9` | `af54ce724c4fe869c8208c86985c0b768d74d581691e21d66c88bb6cfe59955b` | `ee6e58d5db9fd80d526bc964b8244ec296d106301640d34c3cb2c5c00b710b88` |

Both releases contain exactly one named `xs:time` declaration, `TimeType`,
restricted directly from `xs:time` with the single pattern `.+Z` and no other
authored facet. The declaration starts at line 145152 in 2.5 and 145403 in 2.6.
Neither release has a derived Time declaration, a direct Time field, or a
repeated or nillable Time field. Each has 12 authored named references: five
required record fields, five optional record fields, and two required Choice
alternatives. See the [authored inventory](evidence/cpp-oms-013/time-inventory.json)
and the [Task 061 normalized inventory](../tests/fixtures/temporal/task061-pinned-inventory.tsv).

## Wire profile and boundary

The authority is [XML Schema 1.0 Part 2 (second edition)](https://www.w3.org/TR/2004/REC-xmlschema-2-20041028/)
§§3.2.7–3.2.8, §4.3.6 and Appendices D and F, as qualified by
[Task 061](task-061-time-zulu-support.md), the existing C++ and Rust carriers,
and [Ada Task 098](task-098-ada-time-zulu-codec.md). OMSC-SPC-013 Rev B §6.1.4
maps Time using case 5 (“Otherwise string”); §6.1.5.4 supplies the decoded
characters as the XML Schema lexical value. The reviewed contract artifact is
[the official CAL D&D document](https://gitlab.com/open-arsenal/oms/standard/-/raw/726272bd0390982a759c91a9cf4e13b81c2b510b/docs_official/20_OMSC-SPC-013_RevB_LanguageAgnostic_CAL_Specification_DandD_v2_5.docx)
at `726272bd0390982a759c91a9cf4e13b81c2b510b`, SHA-256
`b1c3c07872570fb4f2c84fd819076b1b588148ef28225f5a8e23433efe94b1a7`.

| Input or property | Qualified TimeZulu behavior |
| --- | --- |
| Wire value | JSON string only; a JSON number, Boolean, null, array or object is not a time. |
| Spelling | Exactly two ASCII digits each for hour, minute and whole second, colon separators, optional dot followed by one or more ASCII digits, and terminal uppercase `Z`. |
| Timezone | XML Schema `xs:time` also has timezone-less and numeric-offset spellings; this named profile excludes both, even `+00:00`. Lowercase `z` is rejected. No timezone conversion occurs. |
| Range and end of day | Hour 00–24, minute 00–59, second 00–60. Hour 24 requires zero minutes and seconds including every fractional digit. Both `24:00:00Z` and `24:00:00.000Z` are accepted and remain distinct spellings. |
| Leap seconds | The existing XML Schema 1.0 Appendix D–based profile accepts second 60, with or without a fraction, for hours below 24; no date, leap-second table, or time-of-day placement check is applied. Second 61 is rejected. |
| Precision and normalization | Fraction length is not capped by the temporal profile; digits are scanned, never rounded or converted to floating point. XML whitespace is collapsed (only TAB, LF, CR and SPACE); embedded whitespace then fails lexical validation. Encoding preserves the resulting validated spelling, including trailing zeros. It does not canonicalize the XML Schema time value. |

Readiness uses the shared `temporal_profile` classifier and requires effective
`TimeZulu` constraints (exactly one XML Schema pattern group with one `.+Z`
alternative, nothing else). A named restriction chain qualifies when its
**effective** profile is still identical. There is no name-based exception.
Direct `xs:time`, unconstrained named Time, extra/different patterns or facets,
and unsupported member shapes remain rejected. DateTime and Duration admission
and encoding are unchanged.

Generation passes through the same readiness analyzer. Decode uses the existing
checked-text path and model factory, and encode rechecks using that factory
before emitting the stored spelling. The carrier, public model and service API
are unchanged. The codec uses existing optional, repeated and Choice storage
rules; failure returns an error rather than a partial result, with zero-based
indices in nested repeated paths.

## Whole-release readiness

The closed-schema sweep submitted one production service-check request per
global message per CLI (2,894 checks). There was no model or codec readiness
regression, no declaration readiness loss, and no unrelated first-blocker
change. Percentages below use the full release size as denominator.

| UCI | Model READY before and after | Codec READY before | Codec READY after | Newly READY |
| --- | ---: | ---: | ---: | ---: |
| 2.5 | 676/722 (93.63%) | 545/722 (75.48%) | 571/722 (79.09%) | 26 |
| 2.6 | 679/725 (93.66%) | 545/725 (75.17%) | 574/725 (79.17%) | 29 |

The [per-message ledger](evidence/cpp-oms-013/readiness.tsv) includes all 1,447
messages, before/after codec status and first blocker, and model projection
failures. The baseline's 72/75 Time-first messages do **not** all become READY:
in each release 44 expose a polymorphic structural `$type` blocker and two
expose an uninhabited abstract member. First blockers after admission:

| First remaining blocker | UCI 2.5 | UCI 2.6 |
| --- | ---: | ---: |
| Abstract structural value requiring `$type` | 84 | 84 |
| Unicode 3.1 String profile | 11 | 11 |
| Uninhabited abstract member | 10 | 10 |
| Model projection: cyclic value dependencies | 40 | 40 |
| Model projection: `SourceCommandEXT` has no concrete descendants | 6 | 6 |

**Next highest-impact codec boundary:** abstract structural value dispatch
using `$type` (84 first blockers in each release). That is not a prediction of
84 readiness gains and does not include the separate model projection failures.
The 2.6 gains include all 26 gains in 2.5 plus `SystemSchedule`,
`SystemScheduleDataRequest`, and `SystemScheduleDataRequestStatus`.

## Reproduction

Build release CLIs from the baseline and candidate trees using
`cargo build --locked --release -p ams-gra-codegen-oms --bin ams-gra-codegen-oms`.
Run the offline campaign with each release's verified schema root:

```sh
python3 -B scripts/check-cpp-oms-013-time-zulu.py \
  --cli "$CANDIDATE_CLI" --baseline "$BASELINE_CLI" \
  --uci-2-5 "$AMS_GRA_UCI_2_5_ROOT" --uci-2-6 "$AMS_GRA_UCI_2_6_ROOT" \
  --scratch "$(mktemp -d)/qualification"
```

The synthetic witness exercises named restriction chains, an independently
constructed C++ value, independent JSON documents, required/optional fields,
bounded/unbounded nested values, required/optional/repeated Choice alternatives,
indexed diagnostics, atomic failure, recovery, and concurrent independent
calls. Authentic `DLZ` and `DLZ_RequestStatus` exercise required and optional
Time in the same nested payload directly and as part of a repeated record
array. The Time marker is required by the existing offline C++ PR smoke lane;
the full campaign is not part of that bounded smoke.

## Qualification results

Qualified code and test inputs: `970d25b0abaed570a09ce5cecf951fe9c392b16d`
(tree `6dbaf470a6397beeeaa63ad2b56f1b6af0088f09`). The follow-up changes only
documentation, final newlines and the ledger's empty-cell display. The candidate release CLI
rebuilt from the qualified source was byte-identical to the CLI used in the
campaign. Baseline and candidate executable SHA-256, respectively:

```text
f2160a83b6f00959d73f73ff9c956c262ef3319faea83308440f2ed91987bebe
fa3ad92140a954e54e4c11b664b3c63b605a2af791fa08f47b3279a2590200d2
```

Local toolchain: Debian 13 x86-64, GCC and GNAT 14.2.0 (`14.2.0-19`), Clang
19.1.7 (`3+b1`), libstdc++ 14.2.0, glibc 2.41, Rust and Cargo 1.98.1, and
Python 3.13.5. Every C++ cell uses strict C++17 with warnings as errors;
sanitizer cells use non-PIE and halt on findings.

| Compiler and configuration | Compile exits | Native run exits | Float64 encoding oracle exit |
| --- | ---: | ---: | ---: |
| GCC strict | 13 × 0 | 17 × 0 | 0 |
| Clang strict | 13 × 0 | 17 × 0 | 0 |
| GCC ASan+UBSan | 13 × 0 | 17 × 0 | 0 |
| Clang ASan+UBSan | 13 × 0 | 17 × 0 | 0 |
| GCC TSan | 13 × 0 | 17 × 0 | 0 |
| Clang TSan | 13 × 0 | 17 × 0 | 0 |

The campaign exited **0**: 78 compiles and 102 native runs, including 24
authentic executions. Each synthetic Time run checked nine accepted values,
three placement cases, 30 rejections with recovery, and 64 concurrent
iterations. Each authentic run checked two authored documents and eight
rejections with recovery. Every cell ran named/direct DateTime and Duration,
required and optional/repeated Choice, checked hexBinary, bounded and structured
ASCII, and the full Float32 (16,968 decode / 10,758 encode rows) and Float64
(27,167 decode / 20,474 encode rows) controls. The Float64 encoding oracle
passed in all six cells.

Deterministic regeneration compared all 51 outputs across 17 selections.
Ten newly READY model/API files matched the baseline, and 36 unaffected files
matched byte-for-byte, including authentic PositionReport and FileMetadata
in both releases. Five baseline codec attempts rejected atomically with
exit **1**. A separate 68-fixture C++ comparison found 159 byte-identical
files from 53 unaffected selections, nine unchanged rejections, one rejection
that exposed its next blocker, and five deterministic new successes with ten
unchanged model/API files (comparison exit **0**). The existing broader
no-codec and cross-backend parity runner matched all 472 comparisons across
59 fixture pairs (exit **0**).

| Other local verification | Executed result | Exit |
| --- | --- | ---: |
| Shared codegen core, C++ backend and XSD frontend | 687 passed, 0 failed/ignored | 0 |
| CLI C++ codec, service API/check/batch/codec/facade/generate/plan/session and Binary parity suites | 202 passed, 0 failed/ignored; includes 32 C++ codec tests and both authentic Log/RDMA controls | 0 |
| Pinned constrained Binary inventory and impact | 3 passed, with both releases exercised | 0 |
| C++ PR smoke | 5 Rust tests, 6,313 baseline consumer checks, existing controls and the exact Time marker | 0 |
| PR smoke routing, execution and negative reporting | 48 passed; nonzero, missing and inexact Time markers rejected | 0 |
| Task 050 complete unchanged workflow run block | 28 exact selections ran and passed once each, including the restored historical registration; dependency fetch ran | 0 |
| Task 051 complete unchanged workflow run block | 25 exact selections ran and passed once each | 0 |
| Tasks 052 and 053 unchanged hexBinary and constrained Binary workflow run blocks | 25 and 22 executions respectively, including Task 053's repeated Ada assertion-policy gate | 0 |
| Task 054 unchanged member remapping workflow run block | 20 exact executions, including the independently guarded Ada compile/run | 0 |
| Task 059 unchanged structured ASCII workflow run block | 3 passed, 0 failed/ignored/filtered; both inventory and impact markers plus C++ readiness, 928.16 s | 0 |
| Task 061 Fast workflow helper, GNAT required | 9 exact selections passed, including the Ada/Rust/C++ carrier corpus, Rust codec and mock delivery | 0 |
| Task 061 pinned workflow helper | 1 exact inventory/impact test (820.19 s) and 1 exact DLZ compiler/codec test (144.99 s); both release markers for each | 0 |
| Task 061 unique service impact workflow command | 609 world tuples, 444 unique release/backend/message tuples | 0 |
| Workflow layout and Task 061 failure-propagation controls | 9 layout tests, 1,264 layout cases, 4 Task 061 wrapper cases passed | 0 |
| `cargo fmt`, scoped all-target Clippy with `-D warnings`, `git diff --check` | Passed | 0 |

The final local PR smoke used Debian Boost 1.83 headers as system includes
from an external extraction; no compile flags or gates were relaxed. The
workflow definitions, qualification inventory, protected test names and
Task 050's complete execution guard were compared with refreshed `main` and
are unchanged. Full hosted qualification is separate from these local results.
