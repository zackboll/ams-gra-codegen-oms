# CPP-OMS-018 — Finite-inhabitance analysis and recursive dependency diagnostics

**Result:** the shared code generator core can now tell apart finite recursive
values, proven noninhabitable recursion and cases it cannot decide. This is
analysis only. No planner, backend, capability or readiness decision calls it,
no recursive model or codec is generated, and no public generated API changes.

Design references: [ADR 0006](adr/0006-finite-recursive-cpp-model-values.md)
and the [CPP-OMS-017 assessment](task-cpp-oms-017-recursive-schema-feasibility.md).

## Baseline

`origin/main` at `05627d745ad231bf0573972c2cff83b64f83c6aa` (tree
`c676817156c64488e2f967762c86f082fca12f98`), the merge of
[PR #238](https://github.com/zackboll/ams-gra-codegen-oms/pull/238).

## Entry point

`analyze_value_inhabitance(schema, world)` in
[`inhabitance.rs`](../crates/codegen-core/src/inhabitance.rs) returns a
`ValueInhabitanceReport`, or an error if the IR is invalid. It reuses
`project_with_index`, `lossless_structural_with_index`, the effective Record
and Choice shape rules, the base-chain descendancy rule of
`project_abstract_value`, `direct_named_dependencies`, and the scalar profile
classifiers the backends use. The only change to existing production code is
that the two effective-member shape rules in `structure.rs` are now callable
with an already computed projection.

## Dependency graph

Two graphs are reported separately and neither is a C++ complete-type graph.

* `dependencies` — every semantic value reference. Each `ValueDependency`
  carries owner, target, role, field name, the declaring type (differs from the
  owner for inherited members), cardinality, nillability, whether it is locally
  constrained, and source document and line.
* `structural_dependencies` — `base_type` links between structural
  declarations. Cycles here are invalid schema and are rejected by IR
  validation before any value analysis. A valid base chain that introduces a
  recursive *member* is a value cycle.

| Role | Owner | Occurrence |
| --- | --- | --- |
| `RecordMember` | concrete Record, one edge per effective member | from cardinality |
| `ChoiceAlternative` | concrete Choice | from cardinality |
| `AbstractAlternative` | abstract Record or Choice, one edge per concrete transitive descendant | none |
| `AliasTarget`, `ListItem` | alias or list declaration | none / list bounds |

Occurrence categories: `RequiredSingleton` (`1..1`), `OptionalSingleton`
(`0..1`), `ZeroMinimumRepeated` (`0..n`, n > 1 or unbounded),
`PositiveMinimumRepeated` (`m..n`, m >= 1, n > 1 or unbounded) and `Prohibited`
(`0..0`). No edge is removed because it is optional, repeated, or might later
be stored indirectly. A field typed as a concrete base denotes exactly that
type, as in the existing generators.

## Fixed-point rules

A Record is a product (all members), a Choice or abstract value a sum (any
alternative). Two **least** fixed points are computed over the same equations:

* **justified** counts only values the schema is shown to admit;
* **optimistic** additionally assumes every unknown could terminate.

| Justified | Optimistic | Outcome |
| --- | --- | --- |
| yes | yes | `FINITE_WITNESS_EXISTS` |
| no | yes | `INDETERMINATE_UNSUPPORTED` |
| no | no | `PROVEN_NONINHABITABLE` |

So an unknown never proves existence or impossibility. Because the fixed point
is least, a cycle can never justify itself.

| Occurrence | Term |
| --- | --- |
| Optional singleton, zero-minimum collection | holds (absent or empty), whatever the target is |
| Required singleton, positive-minimum collection | needs one target or scalar witness; `min <= max` is already validated |
| `maxOccurs=0` Record member | holds |
| Choice | at least one alternative holds |
| Abstract value, closed schema | at least one concrete descendant holds; none known means noninhabitable |

What stays undecided:

| Case | Treatment |
| --- | --- |
| `open-extensions` abstract value | Unknown descendants: never proven empty. A **known** finite descendant is still a witness, since it remains a value in any larger universe. The extension point itself is never a witness. |
| Scalar facets no shared classifier accepts, `Boolean`/`Decimal` facets | unknown |
| Floating range admitting no representable number (e.g. both ends exclusive on adjacent floats) | unknown, although the shared domain classifier accepts it |
| Constraints on a Record, Choice, enumeration or ancestry | unknown |
| Local constraints on a mandatory member of a named type | unknown; an empty target stays empty because constraints only narrow |
| Mandatory nillable member | a finite non-nil target is a witness; otherwise unknown, because nil is not modelled |
| `maxOccurs=0` Choice alternative | unknown |
| Alias and List declarations | unknown; their references stay in the graph |
| Enumeration with a base other than the built-in `string` | unknown; validation does not check the base, so the variants are not shown to be values |
| Primitive whose restriction ancestry ends in a built-in of another kind | unknown, for that declaration and every one restricting it |
| Shapes the structural projection refuses (mixed compositors, inherited name collision) | unknown; references come from the lossless ancestry |
| Unresolved reference, Record or Choice inheritance cycle, restriction cycle between primitive simple types, any other IR that validation rejects | error, no classification |

IR validation does **not** reject a `base_type` cycle between enumeration,
alias or list declarations, and does not check what an enumeration restricts.
The analysis therefore accepts an enumeration only with no base, or with the
built-in `string` base that the XSD frontend records. Any other base is
indeterminate, including an acyclic one. Alias and list declarations are always
indeterminate. A restriction `base_type` is never a value dependency, and
`dependency_closure` terminates on every such cycle.
[`value_inhabitance.rs`](../crates/codegen-core/tests/value_inhabitance.rs)
covers self and mutual cycles of all three kinds, unsupported enumeration and
primitive bases, supported controls and primitive cycle rejection, in both
worlds and every declaration order. `enumeration.xsd` and `restriction.xsd`
under `tests/fixtures/cpp-oms-018/` cover the frontend forms.

IR validation makes each named primitive restriction link acyclic and of one
kind, but accepts any built-in as the base of the root. The analysis follows the
ancestry and requires it to end in no base or in the built-in of that kind.
Otherwise the root and every declaration restricting it are indeterminate
(`unsupported primitive base restriction`). An optional or zero-minimum member
of such a type can still be left out, so its owner can be finite. Shared IR
validation and generation do not change.

The frontend rejects the XSD forms it cannot normalize, including ambiguous or
unknown constructs, before analysis. Those are errors, not outcomes.

### What a finite witness does not mean

It says one finite value exists. It does not say that every alternative,
occurrence or reachable declaration is supported by a model or codec backend,
and it ignores resource limits (a very large `minOccurs` is still finite). A
Choice with one scalar branch and one nonterminating branch is finite while the
nonterminating type stays noninhabitable and stays in the closure.

## Strongly connected components

Tarjan's algorithm with an explicit stack. A component is reported if it has
more than one member or a self edge. Each carries its sorted members, internal,
incoming and outgoing edges, and one shortest cycle through its first member.
`dependency_closure(name)` returns every declaration needed to describe a type:
value edges plus every `direct_named_dependencies` reference, including base
ancestry, without expanding a base as a value. It is a superset of
declaration-level selection.

Nothing recurses over the graph.

## Complexity

Cost is not bounded by the size of the report. Name comparisons and the
classification of one scalar domain are counted as constant time. A member's
domain is classified again for each declaration that inherits it, and the real
cost of that grows with the size of its facets.

| Symbol | Meaning |
| --- | --- |
| `V` | type declarations |
| `S` | size of the whole IR: namespaces, messages, declarations, local members, enumeration variants and constraint facets |
| `H` | sum over concrete Records and Choices of the levels in each base chain; `O(V^2)` |
| `R` | sum over primitive declarations of the levels in each named restriction chain; `O(V^2)` |
| `A` | abstract alternatives: pairs of an abstract Record or Choice and a concrete transitive descendant; `A <= H` |
| `E` | equation operands: effective members of concrete Records and Choices (an inherited member counts once per inheriting declaration) plus `A` |
| `N` | value dependencies: operands with a named target, plus alias and list references; `N <= E + V` |

| Phase | Time | Retained in the report |
| --- | --- | --- |
| Input validation (`SchemaIr::validate`) | `O((S + R) log S)` | nothing |
| Primitive base check | `O(R log V)` | nothing |
| Structural ancestry projection | `O((H + E) log S)` | member operands, within `E` |
| Abstract-descendant collection | `O(H log V)` | `A` operands |
| Fixed-point evaluation (both) | `O(V + E)` | `O(V)` |
| SCC discovery and component assembly | `O((V + N) log V)` | `O(V + N)` |
| Index, dependencies and witnesses | `O((V + E) log V)` | `O(V + E)` |

In total, time is `O((S + R + H + E) log S)` and retained storage is `O(V + E)`
besides the borrowed IR. A memberless inheritance chain has `E = 0` but
quadratic `H`; a primitive restriction chain has no operands but quadratic `R`.
An invalid schema also costs a second validation, of a sorted copy.

Diagnostics are built on demand. `explain` follows one chain of at most `V`
declarations and reads the operands of the declarations on it. One
`dependency_closure` query is `O((S + N) log S)`.

## Determinism and provenance

Declarations, edges and components are ordered by qualified name; members of
one owner keep base-to-derived schema order. Abstract alternatives are in name
order here, not the declaration order the closed-sum renderers use. Results,
witnesses, explanations and invalid-schema diagnostics are identical for any
ordering of `SchemaIr::types`.

* A finite type records its minimal witness height and one immediate step:
  each member as absent, empty, scalar or a named value, or the one selected
  alternative. Referenced heights are strictly smaller, so following the
  witness always terminates.
* `explain(name)` gives one chain of owner, field, declaring type, target and
  source for the other two outcomes, ending in a nonterminating cycle, a value
  domain with no alternatives, or a named unsupported reason. A sum may have
  further failing alternatives than the one shown.

## Pinned UCI observations

`cargo run --release -p ams-gra-codegen-oms --example value_inhabitance_report
-- schema ROOT.xsd WORLD` on the hash-pinned roots:

| | 2.5 closed | 2.5 open | 2.6 closed | 2.6 open |
| --- | ---: | ---: | ---: | ---: |
| Declarations | 5,557 | 5,557 | 5,570 | 5,570 |
| Value dependencies | 19,201 | 19,201 | 19,462 | 19,462 |
| Finite | 5,544 | 5,544 | 5,557 | 5,557 |
| Proven noninhabitable | 13 | 0 | 13 | 0 |
| Indeterminate | 0 | 13 | 0 | 13 |
| Recursive components | 7 | 7 | 7 | 7 |
| Message payloads with a finite witness | 722/722 | 722/722 | 725/725 | 725/725 |
| Messages whose values reach a component | 46 | 46 | 46 | 46 |

* The 13 are abstract `...EXT` types with no concrete descendant in the
  release. Under `open-extensions` they are open extension points.
* All 26 declarations in the 7 components are finite.
* The 46 messages are the 40 that the generator refuses as cyclic plus the 6 it
  refuses for a type with no concrete descendant. A finite witness changes
  neither refusal.
* The whole-schema planner stops at its first refusal, so it does not show the
  cycles itself.

These are analysis observations, not support or interoperability claims.

## Prerequisites for CPP-OMS-019

**The proposed slice needs rescoping.** CPP-OMS-017 recommended starting with
vector-backed **concrete Record** cycles. On both releases no component is made
of concrete Records only: each passes through a closed abstract sum (the `PET`
types and `MessageType`). A Record-only slice is a sound first step for
synthetic schemas but would unblock no authentic message.

The example tool also probes which components become acyclic if repeated (and
optional) edges are assumed to be out of line. This is a graph observation, not
a C++ result:

| Component (first witness) | Acyclic without repeated edges |
| --- | --- |
| `ComponentConfiguration...` | yes |
| `MessageType` / data request status | yes |
| `QueryPET` / `QueryType` / `QueryMatchType` | **no**, also not without optional edges |
| `StoreLoadout...` | yes |
| `SubsystemMaintenanceTest...` (three components) | yes |

* 9 of the 40 cyclic-refused messages per release reach only components that
  repeated edges break. That is an upper bound on what vector-backed storage
  could unblock, and only if it covers closed abstract sums and Choices.
* The other 31 reach the `Query` component, where the required `Test`, `Not`,
  `AnyMatch` and `AllMatch` members and abstract alternatives form a cycle on
  their own. Vector storage cannot break it; it needs boxed payloads
  (CPP-OMS-017 step 4).

The revised proposed sequence is:

1. Feasibility of a vector-backed recursive layout, including closed abstract
   sums and Choices. It can unblock at most 9 of the 40 cyclic messages.
2. A separate design for boxed-payload ownership and lifetime, which the other
   31 need.
3. Recursive model generation, then codec work.

Still required before any generation:

1. Decide the scope above.
2. Define the C++ complete-type graph separately from this one, and prove for
   the chosen toolchains that each vector carrier and `std::variant` wrapper
   tolerates the incomplete element where the plan needs it.
3. Agree ownership, mutation, moved-from and resource-limit contracts.
4. Require every declaration in a supported closure to be supported; a finite
   witness alone is not admission.
5. Keep codec and readiness work separate, with acyclic byte identity.

## Qualification

Three campaigns, newest first. R2 is a focused one and did not repeat every R1
gate.

## R2 campaign

Qualified commit `2800c339ca4612ff3fce91f5250b567fb74922d4`, tree
`188580c38396fe8051d2810fac84b4612b463f68`, which includes the primitive base
correction. A later commit changes only this document. All 23 gates exited 0 in
one run.

| Area | Result |
| --- | --- |
| IR, core and frontend crate tests, CLI inhabitance tests | 688 passed, 0 failed |
| Mutation controls | 10 of 10 mutants detected, including both restorations of the permissive primitive rule |
| Format, strict Clippy on the IR, core, frontend and CLI packages | passed |
| Generation parity with the baseline CLI | 2336 and 472 runs, 0 mismatches |
| Readiness compared with the CPP-OMS-016 inventory | 28,940 evaluations, 0 changed |
| Pinned analysis in both worlds | the four reports are byte-identical to the first campaign |
| Recursive prototypes, restriction chain scaling | passed |
| Document links, `git diff --check`, `git fsck`, clean unchanged source | passed |
| Evidence of both earlier campaigns | unchanged |

Not repeated: authentic parity; the CI `rust` job steps, including workspace
tests and workspace Clippy; the Rust 1.95.0 check; the Python regressions and
the 9 tests they skip; CI router unit tests; local PR smoke; actionlint; and the
other scaling shapes. The R1 results for these describe `ffdc29eb`. The baseline
CLI is the R1 build, checked by its SHA-256.

A first R2 run at `f18c4ebc` failed 2 of 15 gates. `focused-tests`: a new
fixture restricted a string by `maxLength`, which the analysis did not support
before this correction either; the fixture was changed. `cli-identity`: it
required the generator executable to be byte-identical to R1's, which it is not.
With symbols stripped, the build ID and `.gcc_except_table` differ; why the table
differs was not established. The second run replaces that check with generation
parity and a full readiness run. Its routing gate passed `HEAD` rather than a
full commit ID, so the router fell back to selecting every suite, as did the
documentation recheck after R1. Routing was rerun with full IDs on the final
commit.

On the qualification machine: `/home/zboll/cpp-oms-018-r2-scratch/`
(`qualification.log` and `qualification/` for the first run, `requalify.sh`,
`requalification.log` and `qualification-2/` for the second).

## R1 campaign

Qualified commit `ffdc29eb3fdacbf112f60baf15b1ec1af6ab39f6`, tree
`2c20290fd70d12ccff840e4437d812720996f5e7`, against the baseline above, on a
local Debian 13 machine. It includes the enumeration correction. All 56 gates
exited 0 in one run.

| Area | Result |
| --- | --- |
| IR, core and frontend crate tests, CLI inhabitance tests | 686 passed, 0 failed |
| Mutation controls | 8 of 8 mutants detected, including restoration of the unchecked enumeration rule |
| The `run` steps of the CI `rust` job, except the `sudo` package install | passed, including format, strict workspace Clippy and `cargo test --workspace` (1629 passed, 0 failed, 9 ignored) |
| Rust 1.95.0 `check --workspace --all-targets` | passed |
| Generation parity with the baseline CLI | 2328 runs, 472 runs and 328 authentic runs, 0 mismatches |
| Readiness compared with the CPP-OMS-016 inventory | 28,940 evaluations, 0 changed |
| Pinned analysis in both worlds | the four reports are byte-identical to the first campaign |
| Recursive prototypes, scaling shapes | passed |
| The Python tests the suite skips | run as their own gates: 4 and 5 passed |
| CI router unit tests, routing, four PR smoke lanes, actionlint | passed |
| Document links, `git diff --check`, `git fsck`, clean unchanged source | passed |

C++ codec readiness is unchanged: 676 (2.5) and 679 (2.6) messages under the
closed schema, 571 and 574 under open extensions. The coverage reconciliation
gate reports 66 changed evaluations against the older OMS-COVERAGE-001 baseline;
those are the CPP-OMS-016 changes it expects.

The ignored Rust tests each state a requirement this campaign does not provide
(pinned UCI roots for named tasks, a broker, a Sleet binary) or a historical or
preparation-only purpose. The branch adds none. Other CI jobs, including Deep
CI, were not run locally.

### Inputs and evidence

No gate result was carried over from the first campaign. The baseline CLI was
rebuilt from a `git archive` of the baseline commit; its SHA-256,
`d7e7c37ac449b59f774d4a7001223226a3a0212e2a34b6989a3bf23d2524e341`, equals the
generator executable recorded in the CPP-OMS-016 inventory. That inventory's
SHA-256 is `d7bdc847d24abf0d8d535ff1d24f7d0036ab2d89a994e0542ceaaf1e1a5bf34c`.
The authentic parity, pinned analysis and readiness identity scripts are the
first campaign's.

On the qualification machine:

* R1: `/home/zboll/cpp-oms-018-r1-scratch/` (`qualify.sh`, `qualification.log`,
  and one log and exit code per gate in `qualification/`).
* First campaign: `/home/zboll/cpp-oms-018-scratch/`. A gate checked its 5,819
  recorded files, build output excluded, as unchanged.

## First campaign

It qualified commit `00fb79859b2b85c8c1edbd663e2ef7e384f3f067`, before the
enumeration correction, with 50 gates.

### Infrastructure failure and recovery

The first attempt of the Python regression step ran 341 tests with 2 errors,
`test_absolute_compiler_and_failure_propagation` and
`test_sampling_avoids_cumulative_child_cpu`, both `FileNotFoundError: 'strace'`.
The local campaign omits the CI step that installs `strace` with `sudo`. The
step was rerun in full with `strace` 6.13 extracted, not installed, from Debian's
`strace_6.13+ds-1_amd64.deb` (SHA-256
`cae290b67cf835350a2cde58ca332256fba475784b3e02a9a8677d73eaf47511`, matching the
APT index) on `PATH`: 341 tests, OK, 9 skipped. Both tests also passed when run
by name. No test or source changed, the failed log was kept, and the other 49
gates were not rerun.

### Skipped Python tests

| Skipped | Condition | Disposition |
| --- | --- | --- |
| 4 `test_oms_coverage.ProductionControls` tests | `OMS_COVERAGE_CLI` unset; no workflow sets it | run separately with the candidate CLI |
| 5 `test_git_trust_boundary_different_owner` tests (Tasks 101 to 105) | opt-in `TASK10x_OWNERSHIP_FIXTURE=podman`; no workflow sets it, and the portable variant runs in the suite | run separately with rootless podman |

## Resource measurements

From the R1 campaign, except the restriction chains, measured in R2: release build, one analysis per process, on a shared
machine with other work running, so times are indicative. Analysis time includes
validation; the validation column times a separate `SchemaIr::validate` call.
Peak RSS covers the whole process, including the IR.

On the pinned UCI 2.5 and 2.6 roots (5,557 to 5,570 declarations, both worlds)
analysis took 49 to 69 ms with a peak of 51 to 57 MiB. The first campaign
measured 27 to 33 ms there.

| Synthetic input | Declarations | Validation | Analysis | Peak RSS |
| --- | ---: | ---: | ---: | ---: |
| Acyclic chain | 100,000 | 216 ms | 399 ms | 213 MiB |
| Optional ring | 100,000 | 237 ms | 596 ms | 232 MiB |
| Required ring | 100,000 | 228 ms | 563 ms | 224 MiB |
| Self loops (100,000 components) | 100,000 | 219 ms | 492 ms | 262 MiB |
| Dense component (800,000 dependencies) | 100,000 | 924 ms | 3,261 ms | 814 MiB |
| Inheritance chain, one member per level | 100 | <1 ms | 3 ms | 4 MiB |
| Inheritance chain, one member per level | 1,000 | 3 ms | 360 ms | 92 MiB |
| Inheritance chain, one member per level | 2,000 | 8 ms | 1,418 ms | 347 MiB |
| Inheritance chain, no members | 100 | <1 ms | 2 ms | 3 MiB |
| Inheritance chain, no members | 1,000 | 3 ms | 242 ms | 4 MiB |
| Inheritance chain, no members | 2,000 | 5 ms | 881 ms | 5 MiB |
| Inheritance chain, no members | 4,000 | 13 ms | 4,116 ms | 7 MiB |
| Primitive restriction chain | 100 | 1 ms | 2 ms | 3 MiB |
| Primitive restriction chain | 1,000 | 209 ms | 204 ms | 4 MiB |
| Primitive restriction chain | 2,000 | 810 ms | 1,085 ms | 5 MiB |
| Primitive restriction chain | 4,000 | 3,047 ms | 4,018 ms | 8 MiB |

Both memberless shapes take roughly four times as long each time the depth
doubles from 1,000, while peak memory stays small. With one member per
level, memory grows quadratically too. The primitive base check walks
restriction chains a second time, after validation. No optimization is
attempted here.
