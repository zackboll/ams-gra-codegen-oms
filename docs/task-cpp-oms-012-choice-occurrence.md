# CPP-OMS-012 — C++ Choice alternative occurrence codecs

This is **offline codec qualification**, not broker interoperability. No Sleet
pin, live broker test, engineering hold, PR #198, #208 or #228, or canonical
Sleet MR !2 was changed. Stop for independent manual technical review in ChatGPT.

## Baseline and sources

PR [#230](https://github.com/zackboll/ams-gra-codegen-oms/pull/230) merged into
`main` at `02191078466912451a90e6585c7d34210c5f1ded` (tree
`4b3c47661322024c1bf0397ef8ade8f797348f90`). There were no subsequent main
commits at baseline refresh; the merge tree matches the PR head `65e754f`.
The inherited Task 059 legacy structured-ASCII gate completed successfully
on [the preceding main run](https://github.com/zackboll/ams-gra-codegen-oms/actions/runs/50703801019/job/156458533652)
at `65c67935b615d7f08f99fbe3663602e2accbd346`, with the exact three-test
count and both releases' inventory and impact markers enforced by the job.
That is distinct from [the post-merge rerun](https://github.com/zackboll/ams-gra-codegen-oms/actions/runs/50724170766/job/156523052481).
The #230 hosted rerun was still pending at handoff. The complete local
release-mode legacy replay on the CPP-OMS-012 candidate passed both pinned
releases' inventory and message-impact markers, plus C++ readiness.
The three open PRs at refresh were #198 (constrained hexBinary; shared C++
generator and smoke files, but no Choice occurrence implementation), #208
(Sleet pin/interoperability), and #228 (Sleet qualification on hold).

Both authentic roots and their SecurityMarkings includes were verified against
the repository's pins from [the UCI standards repository](https://gitlab.com/open-arsenal/uci/standard):

| Release | Revision | MessageDefinitions SHA-256 | SecurityMarkings SHA-256 |
| --- | --- | --- | --- |
| 2.5 | `093610b7753944059360d3236770ab446d039556` | `ac9430499e1107371345e04430895c8c9f18578c1a6b022958ca43ae8aa7bf27` | `4a8056f1503234d423a0c2495844ab65387febced62bea58b87d4f343e9e7a0b` |
| 2.6 | `78eb61b6112c8bffa40820c33124b57787fc5bd9` | `af54ce724c4fe869c8208c86985c0b768d74d581691e21d66c88bb6cfe59955b` | `ee6e58d5db9fd80d526bc964b8244ec296d106301640d34c3cb2c5c00b710b88` |

## Wire and storage contract

OMSC-SPC-013 Rev B, §§6.1.2–6.1.3 and table 6.1-2, was checked against the
[official document](https://gitlab.com/open-arsenal/oms/standard/-/raw/726272bd0390982a759c91a9cf4e13b81c2b510b/docs_official/20_OMSC-SPC-013_RevB_LanguageAgnostic_CAL_Specification_DandD_v2_5.docx)
at `726272bd0390982a759c91a9cf4e13b81c2b510b` (SHA-256
`b1c3c07872570fb4f2c84fd819076b1b588148ef28225f5a8e23433efe94b1a7`). The
Choice supplies the text for **one** particle. An element is a member whose
name follows its own QName; its value is an array if `maxOccurs > 1` or
unbounded. Array items map back in order. The example allowing omission of an
empty zero-minimum **record** member does not preserve a Choice branch's identity.

| Selected alternative | Existing C++ storage (inside variant wrapper) | JSON member |
| --- | --- | --- |
| Required single | `T` | `{"Branch":value}` |
| Optional single, engaged | `std::optional<T>` | `{"Branch":value}` (not an array) |
| Optional single, disengaged | `std::optional<T>` | No lossless representation; encode fails at `Branch` |
| Bounded repetition | `BoundedVector<T,Min,Max>` | `{"Branch":[...]}` in source value order |
| Unbounded repetition | `UnboundedVector<T,Min>` | `{"Branch":[...]}` in source value order |

`{"Branch":[]}` is valid for a zero-minimum repeated branch and remains
explicit on encode. `{}` does not select a branch; `null` is not absence or a
sentinel. If a Record's *field* of Choice type is optional, that whole field may
be omitted. A repeated field of Choice type is an array of Choice **objects**,
each independently selecting a branch. Neither is the same as repeating the
`xs:choice` compositor itself, which is still rejected by the frontend.

The Rust codec already uses one selected key and explicit arrays for repeated
alternatives. It rejects optional alternatives entirely because an absent
payload has no unambiguous wire form. C++ admits the **present** state only.
The qualified Ada [Task 092](task-092-ada-repeated-choice-codec.md) concerns
repeated enclosing fields with required-single alternatives; it is not evidence
for optional or repeated alternatives. Python's generated Choice codec is a
required-single control, not a precedent for those occurrence extensions.

No model or public service API names or types changed. The shared readiness
analyzer admits only the existing qualified member/value shapes; the renderer
uses the existing scalar/record codecs, wrapper types, and their checked
factories. Invalid items report zero-based paths (e.g.
`ChoiceReportType.Pick.Items[1].Selection.Digits[1]`); bad counts report the
array member path. Public failure results hold no decoded value or partial
JSON. A moved-from positive-minimum selected vector that has lost items is
rejected before writing the branch. Missing, conflicting, unknown or duplicate
members are rejected. The existing concrete `$type` check is unchanged; there
is no new discriminator or polymorphic support. Nillable/unqualified members,
duplicate/reserved wire names, invalid or zero-only bounds, mixed compositor
shapes, uninhabited/polymorphic references, unsupported value profiles, and
cyclic dependencies remain outside the relevant frontend/model/codec subset.

## Authentic inventory and readiness

These are authored sites in MessageDefinitions **plus** SecurityMarkings, not
counts of messages or counts multiplied by inheritance:

| Site or occurrence | UCI 2.5 | UCI 2.6 |
| --- | ---: | ---: |
| Choice compositors (all `1..1`) | 420 | 424 |
| Required-single alternatives | 1,375 | 1,388 |
| Optional-single alternatives (`0..1`) | 0 | 0 |
| Bounded repeated alternatives (all min 1) | 9 | 9 |
| Unbounded alternatives with min 1 | 80 | 81 |
| Unbounded alternatives with min 2 | 3 | 3 |
| Unbounded alternatives with min 3 | 1 | 1 |
| Choice types with at least one non-single alternative | 55 | 55 |

No repeated alternative starts at zero in either authentic release, so
empty-array cases and optional alternatives are synthetic qualifications.
The bounded sites are `NavigationCapabilityOptionsChoiceType` (six branches:
max 4, 12, 14, 5, 4, 2 in declaration order), `PlanActivationAutonomyType.BySubPlan`
(10), `PlanningByResultTriggerType.ReplanRequired` (12), and
`ResolvedCharacterizationAspectCoverageType.BodyReference` (8). The campaign
writes the full non-single inventory, with owner, branch, type and counts.

| Release | Model READY (same) | Codec READY before | Codec READY after | Newly READY |
| --- | ---: | ---: | ---: | ---: |
| UCI 2.5 | 676/722 | 431/722 (59.70%) | 545/722 (75.48%) | 114 |
| UCI 2.6 | 679/725 | 431/725 (59.45%) | 545/725 (75.17%) | 114 |

The lists of newly READY messages are identical. See [the per-message
ledger](evidence/cpp-oms-012/readiness.tsv) for every newly READY message and
every remaining first blocker (including model-blocked selections). The
campaign's raw batch responses also retain full diagnostics. No model
selection changed; no codec-ready message or renderable declaration was lost
(2,894 message checks total). Of the original 164/151 Choice-first-blocked
messages, 50/37 reveal another blocker after Choice admission.

| First blocker after CPP-OMS-012 | UCI 2.5 | UCI 2.6 |
| --- | ---: | ---: |
| Named `Time` (`TimeType`) | 72 | 75 |
| Abstract structural value requiring `$type` | 40 | 40 |
| Unicode 3.1 String profile | 11 | 11 |
| Uninhabited abstract member | 8 | 8 |
| **Model READY but codec NOT READY** | **131** | **134** |
| Model projection: cyclic value dependencies | 40 | 40 |
| Model projection: `SourceCommandEXT` has no concrete descendants | 6 | 6 |

**Next highest-impact codec boundary:** named `TimeType` (72/75 first
blockers). These counts measure first blockers, not projected gains.

## Reproduction

The extended campaign needs explicit baseline and candidate release CLIs and
the two pinned roots. It is separate from PR smoke, which runs the bounded
synthetic consumer using GCC and requires its exact summary. No existing CI
gate is weakened and the extended campaign starts no broker.

```sh
python3 -B scripts/check-cpp-oms-012-choice-occurrence.py \
  --cli "$CANDIDATE_CLI" --baseline "$BASELINE_CLI" \
  --uci-2-5 "$AMS_GRA_UCI_2_5_ROOT" --uci-2-6 "$AMS_GRA_UCI_2_6_ROOT" \
  --scratch "$(mktemp -d)/qualification"
```

The synthetic consumer constructs typed values and compares their encoding
with canonical JSON; it separately decodes hand-written documents and checks
minimum, maximum, empty, ordering, invalid values, indexed paths, recovery,
and concurrent independent calls. The authentic witnesses are
`NavigationCapability` (`MissionPlanNavigation`, bounded `1..4`) and
`ServiceConfigurationParams` (`Enumeration`, unbounded `1..∞`) in both
releases. They check hand-written wire inputs, reconstructed enum/checked
String values, canonical re-encoding, and rejection/recovery. Authentic
`PositionReport` and `FileMetadata` also serve as generated-byte controls.

## Qualification evidence

Qualified code and test sources: `1ecc65c1fa5b17ab688c771625ec735e4a37d125`
(tree `7d0f0ad4a9487260436bd170660a634985b136f0`). The release CLI rebuilt
from that tree was byte-identical to the matrix CLI. Baseline and candidate
CLI SHA-256, respectively:

```text
b7b9e92ca5dd485fc541b3f19b7897187ea726158ab83ad1b0d19474fba43166
f2160a83b6f00959d73f73ff9c956c262ef3319faea83308440f2ed91987bebe
```

Local toolchain: Debian 13 x86-64, GCC 14.2.0 (`14.2.0-19`), Clang 19.1.7
(`3+b1`), libstdc++ 14.2.0, Rust 1.98.1, and Python 3.13.5. All compiler
configurations use strict C++17 warnings as errors. The sanitizer runs use
non-PIE binaries and halt on a finding. The extended campaign compares
all 45 generated files from 15 selections with a deterministic repeat;
10 newly admitted model/API files match the baseline and 30 unaffected
files (including both authentic controls) match byte-for-byte. Five baseline
codec generations reject with exit 1 and do not create an output directory.

| Compiler/configuration | Compiles | Native executions | Float64 oracle |
| --- | ---: | ---: | ---: |
| GCC strict | 11 × 0 | 15 × 0 | 1 × 0 |
| GCC ASan+UBSan | 11 × 0 | 15 × 0 | 1 × 0 |
| GCC TSan | 11 × 0 | 15 × 0 | 1 × 0 |
| Clang strict | 11 × 0 | 15 × 0 | 1 × 0 |
| Clang ASan+UBSan | 11 × 0 | 15 × 0 | 1 × 0 |
| Clang TSan | 11 × 0 | 15 × 0 | 1 × 0 |

The driver exited 0: 66 successful compiles, 90 successful native executions
(24 authentic Choice executions), and six successful Float64 oracle checks.
Each cell included six synthetic Choice documents, 24 decode rejections,
24 recoveries and 64 concurrent iterations; each authentic execution tested
two documents and either six bounded or five unbounded rejections and
recoveries. The unchanged required-single Choice, hexBinary, bounded-ASCII,
structured-ASCII, Float32 and Float64 controls ran in every cell. Each cell
processed 16,968 Float32 decode rows and 10,758 Float32 encode rows;
the Float64 full corpus had 27,167 decode rows and 20,474 encode rows.

The broader C++ artifact comparison covered 67 fixture selections: 153
byte-identical files across 51 unaffected successes, 14 unchanged
atomic rejections, and 2 newly admitted deterministic outputs with unchanged
model/API files. The no-codec and cross-backend parity runner made 472
comparisons across 59 fixture pairs with no mismatches (exit 0).

The complete offline C++ PR smoke passed (exit 0): 5 Rust checks, 6,313
baseline codec checks with zero failures, the existing controls, and the new
Choice test. The machine initially lacked Boost headers; the rerun used Debian
`libboost1.83-dev` `1.83.0-4.2` extracted outside the repo, without bypassing
the runtime smoke. The 47 routing/runner tests passed (exit 0), including
nonzero and missing/wrong execution-marker controls for the new consumer.

| Rust/frontend/CLI campaign | Passed | Exit |
| --- | ---: | ---: |
| Shared codegen core and C++ backend | 602 | 0 |
| XSD frontend | 84 | 0 |
| CLI service check, batch, plan, schema session, codec, generate, API and facade | 168 | 0 |
| C++ codec suite (release; both authentic Log/RDMA controls executed) | 31 | 0 |
| Constrained Binary parity | 2 | 0 |
| Authentic UCI constrained Binary inventory and message impact | 3 | 0 |
| Legacy structured-ASCII inventory, message impact and C++ readiness (both pins) | 3 | 0 |

Formatting, scoped all-target Clippy and whitespace checks exited 0.

## CPP-OMS-012-R1 — Restore the mandatory Task 050 registration

[Main CI run 50724170766, job 156523052162](https://github.com/zackboll/ams-gra-codegen-oms/actions/runs/50724170766/job/156523052162)
failed in **Generated Rust OMS JSON codec (must execute)**. PR #230 renamed
`task050_ada_and_cpp_have_no_generated_codec` without updating its exact
selector. Cargo returned success for the zero-test selection; the workflow's
execution guard correctly returned 1. R1 restores the historical identifier
without changing the test body. The C++ check still requires the `ShapeBase`
polymorphic `$type` blocker, a READY model, and atomic rejection of codec
generation; generation with the codec disabled still succeeds.

The audit compared removed or renamed Rust functions across 17 merged C++ OMS
PRs (#164 through #230) and CPP-OMS-012, and reviewed selector changes in the
codec PRs. It cross-checked the identifiers against workflow selectors, the
qualification inventory, and script runners. Task 050 was the only stale
mandatory exact registration found in those changes. The workflow,
qualification inventory, and execution guards are byte-unchanged from the
pre-R1 PR head `dbee9efc8eef02b3536ea119948cf598a1d9fbc9`.

| Local R1 qualification | Observed result | Exit |
| --- | --- | ---: |
| Unchanged workflow helper and exact selector, pre-R1 PR head | 0 ran (28 filtered out); guard rejected | 1 |
| Same helper and selector, restored identifier | 1 passed, 0 failed, 0 ignored | 0 |
| Complete **Generated Rust OMS JSON codec (must execute)** workflow step, unmodified `run` block | 28 distinct exact selections each passed once; standalone dependency fetch ran | 0 |
| CLI `service_codec` and `cpp_codec` suites, release, with both authentic address controls required | 28 and 31 passed, respectively; 0 failed or ignored | 0 |
| Registered exact C++ PR smoke Rust selectors | 3 passed, 0 failed, 0 ignored | 0 |
| `cargo fmt --all -- --check` and all-target Clippy for codegen core, C++ backend and CLI (`-D warnings`) | Passed | 0 |

No production source changed. The rebuilt release CLI was byte-identical to
the pre-R1 qualification CLI (`f2160a83b6f00959d73f73ff9c956c262ef3319faea83308440f2ed91987bebe`,
SHA-256). Regenerating the same 15 selections (synthetic Choice, both pinned
releases' witnesses and authentic controls, and six synthetic controls)
produced 45 byte-identical model, service API, and codec headers.

A fresh four-worker, no-loss sweep of both pins against the original #230
baseline completed successfully (2,894 checks). All 114 ledger gains are
still READY in each release: 545/722 for UCI 2.5 and 545/725 for UCI 2.6. The
per-message candidate results were byte-identical to the prior qualification,
including model status, codec status, closure sizes, renderable-declaration
counts, and first blockers. The regenerated ledger and delta also matched
byte-for-byte.

No Sleet pins, engineering holds, or mandatory gates changed. Stop for
independent manual re-review in ChatGPT.