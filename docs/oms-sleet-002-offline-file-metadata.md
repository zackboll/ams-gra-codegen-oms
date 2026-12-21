# OMS-SLEET-002 — offline C++ FileMetadata codec qualification

Scope: generated C++17 OMS JSON payloads only. This is not Sleet
interoperability, security acceptance, or authorization to adopt a broker.
Qualified implementation and test commit: `57635b76ecc68649a936393a304a1d28db8386da`
(tree `f14ca1762828ad4a882bb59c32f5186ce87ad52a`).

## Reconciliation with current main and PR #198

The refreshed baseline was `19ca8bb6acc1b51d28cf7546d2813f9086c2ba89`
(tree `2a3e336ea8448c71aaaf5672f894ceae59d8991e`). PR #198 was inspected
at `f47da6f039cde57698db6e90cb10220129b60c05`; its merge base with that
baseline was `da708ff342cd920014bc4ae35211f351be5fbcf3`.

| Area | Refreshed main | Reconciliation |
| --- | --- | --- |
| Model and service API | Already emit the checked `SHA2256HashType` and `std::optional<SHA2256HashType>` on `FileMetadataMDT`; CPP-OMS-006 already supports the checked `FileNameType` and has a model-only compatibility probe. | Retain those interfaces and run the existing probe. No model or API renderer changes. |
| C++ codec | Unconstrained hexBinary has an existing encoder/decoder. FileMetadata `service-check --with-codec` exited **1** on both releases, with 49/50 and 51/52 declarations renderable. | Reconcile the named length-only admission and checked renderer from #198, retaining main's newer alternating-ASCII and IPv6 support. They did not supersede checked hexBinary. |
| Offline tests | Existing C++ golden, unconstrained Binary, model, structured-ASCII, address and generator tests. | Reuse #198's synthetic boundary fixture, two consumers and mutation controls, integrate synthetic smoke on top of current main, and extend authentic offline coverage. Convert historical non-readiness assertions for admitted fixtures to positive readiness checks. |
| Broker and wire witness | Main's pinned Sleet and existing integration gates are unchanged. | Exclude #198's broker selector, live test/driver, raw OWP witness, observer mutations, and acceptance changes. Keep all of them for future broker acceptance, not as substitutes for offline tests. |

The codec writes the validated octets with the existing hexBinary writer.
It parses hex pairs before calling the same checked carrier factory used by
model consumers, so it never applies the length facet to the text. Canonical
output is a JSON string of uppercase ASCII hex pairs, with no prefix or
separators. Input accepts either hex case and the existing XML Schema
whitespace-collapse rules: leading and trailing XML whitespace is accepted;
embedded separators and non-XML whitespace are rejected. Absence omits the
member; a present `null` is not absence. Invalid input yields an error-only
`CodecResult` at the member path, not a partial payload. Base64Binary, unknown
Binary provenance, unsupported facets, and direct constrained Binary remain
outside the admitted codec subset.

## Authentic schema inputs

Both [UCI Standard](https://gitlab.com/open-arsenal/uci/standard.git) release
commits and both XSD hashes per release were verified against the existing
pins. No authentic schema or generated header is committed.

| UCI | Release commit | MessageDefinitions SHA-256 | SecurityMarkings SHA-256 |
| --- | --- | --- | --- |
| 2.5 | `093610b7753944059360d3236770ab446d039556` | `ac9430499e1107371345e04430895c8c9f18578c1a6b022958ca43ae8aa7bf27` | `4a8056f1503234d423a0c2495844ab65387febced62bea58b87d4f343e9e7a0b` |
| 2.6 | `78eb61b6112c8bffa40820c33124b57787fc5bd9` | `af54ce724c4fe869c8208c86985c0b768d74d581691e21d66c88bb6cfe59955b` | `ee6e58d5db9fd80d526bc964b8244ec296d106301640d34c3cb2c5c00b710b88` |

`SHA_2_256_HashType` restricts `xs:hexBinary` with `xs:length=32` in both
releases (2.5 lines 141247–141254; 2.6 lines 141523–141530).
`FileMetadataMDT.SHA_2_Hash` is optional (`minOccurs=0`, max defaults to 1;
lines 41868 and 41846, respectively). UCI 2.6 also declares optional
`FileSize`; the consumer covers its presence and absence in schema order.

## Checks and scope

The authentic consumer compares whole canonical documents against a handwritten
oracle, including eight 32-octet vectors spanning `00`–`FF`, leading zero
octets, and mixed-case/whitespace normalization. Its rejection cases cover
31 and 33 octets, empty/odd-length/non-hex strings, invalid whitespace,
a prefix, and non-string tokens. It verifies the field path, confirms no
successful partial result, re-encodes an unchanged retained payload, and
decodes a fresh payload after each rejection. Independent concurrent calls
exercise the codec under TSan. The old 20-check `FileNameType` probe remains
separate from the codec tests.

The full-release readiness comparison checked all 722 (2.5) and 725 (2.6)
global elements per CLI (2,894 total batch requests).
Model READY totals were unchanged at 676 and 679. C++ codec READY moved from
408 to 409 in each release, with only FileMetadata newly READY (50/50 and
52/52). No message lost readiness or renderable declarations. The only
other renderable-count increases were `IFF_Activity`, `IFF_Command`, and
`ProductMetadata`, which still have unrelated codec blockers. The sweep
exited 0.

Local platform: Debian 13 x86-64, GCC 14.2.0, Clang 19.1.7, Rust 1.98.1.
Compiler cells use strict C++17 warnings as errors; sanitizer cells add
ASan+UBSan or TSan, use non-PIE executables, and halt on findings.

| Compiler configuration | UCI 2.5 codec / model exits | UCI 2.6 codec / model exits |
| --- | :---: | :---: |
| GCC strict | 0 / 0 | 0 / 0 |
| Clang strict | 0 / 0 | 0 / 0 |
| GCC ASan+UBSan | 0 / 0 | 0 / 0 |
| Clang ASan+UBSan | 0 / 0 | 0 / 0 |
| GCC TSan | 0 / 0 | 0 / 0 |
| Clang TSan | 0 / 0 | 0 / 0 |

Each of the 12 cells compiled both consumers successfully and ran 4 codec
tests / 179 checks plus the 20 model checks (48 codec test executions,
2,148 codec checks, 240 model checks total). No sanitizer cell was skipped.

| Offline campaign | Exact completed scope | Exit |
| --- | --- | --: |
| Codegen core and C++ backend | 600 tests, 0 failed, 0 ignored | 0 |
| Focused CLI regressions (both pinned roots enabled) | 163 tests, 0 failed, 0 ignored: constrained Binary parity 2, C++ codec 29, service API 17, service codec 28, facade 13, service generation 68, authentic constrained Binary 3, authentic structured ASCII 3. The authentic C++ readiness test also passed in a separate exact-test rerun (1 test). | 0 |
| Smoke router/runner tests | 45 tests | 0 |
| C++ PR smoke | 5 Rust tests; 6,313 baseline codec checks; shape checks 23/15/36; runtime checks 101/364/217 (6/30/12 tests); client unit 141 checks; 2 loopback WSS cases; Float64 305 checks, 18 oracle self-tests and 6,693 decode/161 encode oracle rows; bounded/structured/hex checks 289/323/272 | 0 |
| Authentic FileMetadata and structured-ASCII driver | All 12 FileMetadata cells above, 12 additional authentic message compile smokes, and both structured-ASCII consumers in all 6 compiler configurations: 323 checks / 166 rejections and 828 checks / 259 rejections (27 rows), respectively; 21/21 structured-ASCII mutations detected | 0 |
| Synthetic constrained hexBinary matrix | Each of six GCC/Clang configurations: 272 checks (67 rejections) and 98 boundary checks; all 12 compiler exits and 12 consumer exits 0; all 5 codec mutants detected separately | 0 |
| Authentic Log codec controls | 8 executions (GCC/Clang strict and ASan+UBSan on both releases), 307 checks each, 189/192 rejections in UCI 2.5/2.6 | 0 |
| Authentic PositionReport and AMTI Settings codec controls | 8 GCC/Clang strict executions total. PositionReport: 253 checks / 35 rejections per execution. AMTI Settings: 68/47 (2.5), 70/46 (2.6). All build/run exits 0, with all 12 generated files for the 4 loop contracts identical to baseline. | 0 |
| Plain generator/API parity | 59 fixture pairs, 472 comparisons (C++/Rust/Ada); 0 mismatches | 0 |
| C++ codec generation parity | 59 unchanged selections / 177 identical files; 21 expected rejections (both CLIs exit 1 and write nothing); 4 newly admitted synthetic selections (1 → 0, all formerly blocked on named length-constrained hexBinary) | 0 |
| Authentic FileMetadata parity | 4 model/API files byte-identical to baseline; all 3 emitted files per release repeat byte-for-byte; model/API also identical with and without `--with-codec` | 0 |
| Whole-release C++ readiness | 2,894 report rows, 0 losses as detailed above | 0 |
| Formatting, scoped all-target Clippy, shell syntax, protected-path and whitespace diffs | All clean | 0 |

The first C++ smoke attempt exited 1 at runtime compilation (missing Boost
headers). The exit-0 rerun used the existing authenticated Debian Boost 1.83
headers via `CPLUS_INCLUDE_PATH`; no dependency settings were changed. The
first focused CLI run exited 101 on a stale expectation that a now-supported
hexBinary fixture must be rejected. That assertion was replaced with positive
readiness and generation checks for both shared fixtures, retaining all other
unsupported-construct controls.
The initial C++ parity harness exited 1 on an incomplete expected-impact
list; the final comparison checked the former named hexBinary diagnostic for
each of the four newly admitted synthetic selections.

Generated file SHA-256 values from the authentic driver (its measured
single-output FileMetadata contracts):

| Header | UCI 2.5 | UCI 2.6 |
| --- | --- | --- |
| `oam.hpp` | `ba63196aa43bd1884764cf6d444e0e88d56a725201302d04046e6054954456b5` | `596b15a97f3a90ca150032b7d437cbbc352023fe53a6a4abd2d45fd9c21bb8d7` |
| `service_api.hpp` | `3c35edb686284de06742cb260caedaf8969d4cc97e683ae22c6eb24e9c93b8d9` | `3c35edb686284de06742cb260caedaf8969d4cc97e683ae22c6eb24e9c93b8d9` |
| `service_codec.hpp` | `a57d9da469e8b259bdd258b695759bfed4fc8e0a9598f0c39d4dd369dfb1bec9` | `e3f4e14b736f69dfa07a1b01aa5f074156530a34ca7624bae9bdad476cec8d3c` |

Reproduce the authentic offline driver with the two pinned roots supplied via
`AMS_GRA_UCI_2_5_ROOT` and `AMS_GRA_UCI_2_6_ROOT` and the built release CLI via
`AMS_GRA_CLI`. Run `scripts/check-cpp-oms-006-file-metadata.sh` with a new scratch
directory. Confirm **all six** compiler configurations are listed for each
release: the historical driver can report unavailable configurations and a
skipped configuration is not qualified. The separate sweep uses
`scripts/check-cpp-oms-006-codec-sweep.py` with the baseline CLI and
`--require-no-loss`.

## Boundary and later integration

PR #198 remains **conditionally qualified** on its previously tested broker
candidate. PR #208 remains **unqualified**. The production Sleet revision
`e38f61d8ce0d75c8508434a52f2ed77c69cf6a3b`, the engineering holds, and all
authentic broker integration tests remain unchanged. No Sleet broker was
started or tested here. Local loopback smoke uses the repository's existing
mock peers and is not live Sleet evidence. PR #198's original-pin failure on
a valid hash (the broker compares 64 hex digits to an octet length of 32)
is not addressed by this PR.

After independent acceptance of an exact broker revision, start from then-current
`main`. Drop duplicate checked-Binary admission/rendering, synthetic fixtures,
and smoke changes from any #198 replay, keeping the newer main's codec work
and this offline coverage. Keep the live test and raw-wire witness independent:
retain their document helpers and assertions, and reconcile the old driver's
codec-only expectation with the new offline consumer (different test/check
counts), or run the offline driver separately. Do not drop any live assertions
or replace a wire witness with a codec round trip. Re-run the complete live
matrix, observer mutation controls, and the applicable integration gates on
the exact proposed pin. PR #208's outstanding gates remain separate. Stop
here for independent manual technical review; no automated Codex review,
approval, merge, or auto-merge.