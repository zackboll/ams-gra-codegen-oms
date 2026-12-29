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
| Shapes the structural projection refuses (mixed compositors, inherited name collision) | unknown; references come from the lossless ancestry |
| Unresolved reference, inheritance or restriction cycle, any other invalid IR | error, no classification |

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

With `V` declarations and `E` effective members plus abstract alternatives,
time and memory are `O((V + E) log V)` (the logarithm is from ordered maps).
Inherited members are counted once per inheriting declaration, so `E` grows
quadratically with the depth of a single inheritance chain. Nothing recurses
over the graph.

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

Still required before any generation:

1. Decide the scope above.
2. Define the C++ complete-type graph separately from this one, and prove for
   the chosen toolchains that each vector carrier and `std::variant` wrapper
   tolerates the incomplete element where the plan needs it.
3. Agree ownership, mutation, moved-from and resource-limit contracts.
4. Require every declaration in a supported closure to be supported; a finite
   witness alone is not admission.
5. Keep codec and readiness work separate, with acyclic byte identity.
