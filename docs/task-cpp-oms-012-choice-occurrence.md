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