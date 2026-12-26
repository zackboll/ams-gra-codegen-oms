# CPP-OMS-017 — Recursive C++ schema representation feasibility

**Result:** Finite recursive values are feasible with C++17 value semantics.
Storage indirection alone cannot make a nonterminating schema inhabitable.
The recommended first slice is concrete recursive Records whose cycles can
be broken using vector-backed or optional members, without boxing required
fields. No production code or readiness classifications change in this task.
See [proposed ADR 0006](adr/0006-finite-recursive-cpp-model-values.md).

## Baseline and scope

The assessment started from refreshed `origin/main` at
`e9f11bc4a7b4a2b34afb7cce85e051358888e477` (PR #236) while
[CPP-OMS-016 / PR #237](https://github.com/zackboll/ams-gra-codegen-oms/pull/237)
hosted checks were still pending. CPP-OMS-016 reports full codec readiness
among declarations whose model is ready. This assessment neither depends on
that Unicode implementation nor remeasures pinned-release readiness. All
schemas and C++ values here are synthetic. The
[CPP-OMS-015 ledger summary](task-cpp-oms-015-uninhabited-members.md#whole-release-readiness)
counts affected **messages**, not independent recursive components or the
number this design could promote.

## What the existing implementation detects

1. **Ancestry validity.** IR `validate_structural_inheritance` in
   [`ir/src/lib.rs`](../crates/ir/src/lib.rs) rejects cycles on structural
   `base_type` links. `lossless_structural_with_index` in
   [`structure.rs`](../crates/codegen-core/src/structure.rs) separately tracks
   visited positions, so projection of externally constructed IR is defensive.
   A valid base chain can introduce an inherited recursive *member* after
   flattening; that is a value cycle, not an inheritance cycle.
2. **Type emission.** `plan_type_emissions_detailed` in
   [`codegen-core/src/lib.rs`](../crates/codegen-core/src/lib.rs) uses the legacy
   declaration planner when there are no abstract value targets. Its named
   dependencies include base, alias, list item, field and Choice alternative
   references. The closed-sum path instead orders generated entities: edges
   from wrappers to concrete descendants, from concrete Records to effective
   stored fields (excluding Task 026 absent-only fields), and from Choices to
   effective alternatives. A structural base is not an inline member in this
   path. Neither planner distinguishes complete-type dependencies by field
   cardinality or treats a scalar Choice branch as a terminating value. Both
   use stable topological ordering with IR order as the ready-set tie-breaker.
   If nodes remain, a DFS of the unresolved graph reports a cycle witness,
   including `T -> T` for a self edge. It does not enumerate all components.
3. **Other consumers.** `classify_abstract_value_topology` in
   [`abstract_value.rs`](../crates/codegen-core/src/abstract_value.rs) separately
   detects recursive generated topology for abstract values; it is not a proof
   that there are no finite values. Raw dependency closure analysis in
   [`coverage.rs`](../crates/codegen-core/src/coverage.rs) has its own visiting
   guard. Service projection, naming and readiness must agree on any new
   emission plan; the
   [codec capability planner](../crates/codegen-core/src/service_codec.rs) also
   rejects cyclic codec dependencies today. Removing one emission failure
   would not make a recursive service ready.
4. **C++ rendering.** The [backend](../crates/backend-cpp/src/lib.rs) emits
   inline required fields, `std::optional<T>` for optional singletons,
   vector-backed `BoundedVector`/`UnboundedVector` for repeated members, and
   `std::variant` for choices and closed abstract sums. Today all these shapes
   go through the shared topological planner, even when their eventual C++
   storage does not require the element definition at the same point.

## Finite values are not a property of the cycle alone

For the supported structural subset, model Record as a product and Choice or
closed abstract sum as a tagged union. Compute the **least** fixed point of
finite inhabitance from justified primitive/leaf witnesses. A Record needs
all its mandatory occurrences to have witnesses; an optional occurrence can
be absent; a zero-minimum collection can be empty; a positive minimum needs
a finite element witness (and satisfiable bounds). A Choice needs at least
one legal terminating alternative. A closed abstract sum needs at least one
concrete finite alternative from its closed set. Respect constraints, nil
semantics and the asserted world; unknown or currently unsupported features
are not evidence of a leaf. This establishes existence for the supported
equations, not support for all declarations or all alternatives in a closure.
For example, a Choice with one leaf and another branch that can *never*
terminate may have finite values, but should stay unsupported in an initial
implementation rather than silently drop a declared branch. Likewise, an
optional edge to a separate uninhabited recursive type is not permission to
invent a new absence-only lowering.

| Schema shape | Finite witness | Assessment |
| --- | --- | --- |
| Optional self Record `Node = flag × optional<Node>` | `Next` absent | Box just the recursive optional field. |
| Mutual records `Alpha = Beta`, `Beta = flag × optional<Alpha>` | Inline `Beta` with `Next` absent | Break the back edge; the required `Alpha -> Beta` is valid. |
| Repeated self Record `Tree = flag × children<Tree>[0..2]` | Zero children | Keep ordered value elements and existing bounds behind vector storage. Same termination argument for `0..*`; only the bounded form was prototyped. |
| Choice `Term = Leaf(flag) \| Nested(Term)` | Selected `Leaf` | Keep both tags. `Nested` requires a payload and terminates through a later `Leaf`. |
| Closed abstract sum `Value = Leaf \| Branch(Value)` | Selected concrete `Leaf` | Candidate only in a closed world. The XSD probes the alternative planner; C++ shapes were prototyped using Choice, not an emitted abstract wrapper. |
| Direct required self `Required = Required` or a mutual cycle of required products | None | Explicit failure even if pointers would compile. No null terminator. |
| Positive-minimum self collection `Tree = children<Tree>[1..*]` | None | Explicit failure. Positive minimum is not globally disqualifying if the element can terminate through a different path. |
| Choice with only required recursive branches | None | Explicit failure. Two tags do not supply a base case. |
| Structural inheritance cycle | Invalid schema | Reject before value layout analysis in both worlds. |

During design, keep the semantic dependency graph (including full selection
closure) separate from the C++ complete-type graph. Use strongly connected
components to localize cyclic regions and produce deterministic diagnostics
with field/alternative provenance. Components alone do not decide
inhabitance. Once choosing storage for a supported cyclic region, the
complete-type dependencies must form a DAG; order definitions from that DAG.
Forward declare named structs and defer instantiation-sensitive methods until
their targets are complete. An initial rule can break the necessary layout
edges using collection storage and optional boxes, but not assume all mixed
product/sum components fit that rule. Preserve the existing path and byte
ordering for acyclic input. Aliases, XSD simple lists, mixed compositors,
nillable members and open polymorphic values do not become supported by this
reasoning.

## Representation comparison

| C++17 representation | Ownership, copy and move | Applicability and public API |
| --- | --- | --- |
| Inline `T`, `optional<T>`, `variant<…>` of inline payloads | Local value storage, no ownership overhead | Retain on acyclic layout edges. An incomplete `T` cannot close an inline layout cycle, even if optional/variant can omit or not select it at runtime. |
| `vector<T>` behind the existing occurrence carrier | Owns elements by value; copies clone elements; normal default-allocator container moves transfer storage | Best fit for repeated members. C++17 permits incomplete `T` with the default allocator, but `T` must be complete before members of that vector specialization are referenced. Check wrapper methods and special member instantiation points; do not weaken min/max. |
| Optional-like deep-copy box over `unique_ptr<T>` | One exclusive allocation per present edge, structural copy, cheap move; pointer is private | Use only where singleton optional storage must be cut. `has_value` and value access can look familiar, but this is not `std::optional<T>`; custom special members and complete-target instantiation points matter. |
| Checked boxed branch inside `variant` | Same exclusive ownership; tag and owned payload are distinct | A complete branch wrapper can store the incomplete payload indirectly. Enforce the required payload; no public null or fallback variant. The prototype rejects the moved-from nested branch on encode instead of inventing a leaf. |
| Exposed `unique_ptr<T>` or `shared_ptr<T>` | Exposed unique pointer is move-only; shared pointer copies alias by default | Not selected. Both expose pointer semantics; shared ownership and identity cycles are unnecessary. A raw owning pointer also offers no benefit over RAII. |
| Borrowed pointers, indices/arena, opaque serialized values | Borrowing adds external lifetime; arena owns a whole graph and needs explicit clone/access semantics; opaque bytes lose typed traversal | Not selected. Arena/index storage might be revisited if measured traversal or allocation costs require it. It is a different public ownership/API contract. |

### Compatibility risks and open questions

- **Public surface:** Recursive cases are currently ungenerated, but their
  eventual carrier type affects aggregate initialization, member access,
  traits, `noexcept`, ABI/layout, and source code using exact member types.
  Preserve existing headers, service signatures and naming on acyclic
  inputs. Resolve helper-name reservations and whether special member
  declarations or factories change aggregate construction in new types.
  Test headers in multiple TUs and toolchains/standard libraries; the
  prototypes are single-TU and were tested with libstdc++ only.
- **Invariants and lifetime:** Deep copy means allocation and potentially
  throwing payload copy. Define copy/assignment exception guarantees for the
  whole model, not just for the box. A moved-from optional can become absent;
  a moved-from required boxed branch cannot be a schema value merely because
  its tag remains. Define reassign/destruct, safe inspection, and encode
  behavior, including any possible `variant::valueless_by_exception` state.
  The prototype's mutable optional dereference demonstrates copy independence;
  it is not a production API. Moving an ancestor into its own descendant via
  such a reference can break the tree invariant despite exclusive ownership.
  Evaluate const access plus controlled value replacement/builders, including
  source/destination aliasing tests, before exposing mutation.
- **Equality and wire shape:** Compare presence, scalar values, ordered
  children and selected tags/payloads, never allocation addresses. These
  comparisons in the prototypes are fixture helpers, not a proposal for
  blanket generated `operator==`. Keep OMS member ordering, omission,
  discriminator spelling, error paths and repeated order independent of
  layout and declaration scheduling. Do not serialize graph references.
- **Resource policy:** Encoding/decoding must enforce depth, total nodes and
  bytes (including expansion on output), plus per-field bounds, before
  recursing or allocating beyond the policy. Decide how model depth maps to
  JSON depth, especially for arrays and sum wrappers. The existing
  [JSON parser](../crates/backend-cpp/src/codec_runtime.hpp) caps parse nesting;
  it does not bound caller-constructed encode trees, comparison, deep copy,
  assignment or destruction. Decide whether to enforce construction limits,
  use explicit iterative work stacks, or both, and how to keep partial-tree
  cleanup safe on allocation failures. Exact limits and exception contracts
  need measurements and review; fixture limits are not recommendations.

## Separate assessment: a permanently empty collection

For a truly uninhabited element domain `E`, a closed-schema non-nillable
repeated Record field with minimum zero and no other constraints has one
collection value: `[]`. It is **not** an optional-single field, a recursive
termination inference, or evidence that the element type is constructible.
At positive minimum it has no values. Nillable or constrained sites require
separate semantics. Under `open-extensions`, zero *known* descendants never
establishes `E` is empty. [ADR 0004](adr/0004-open-extension-points.md)
documents why a real extension point must not be treated as empty in an open
deployment; this task does not reopen that decision.

The current closed-schema rule (`abstract_value_occurrence_renderable` plus
`ensure_zero_descendant_target_only_used_as_absent_only`) elides exactly the
supported optional-single Record sites and refuses repeated sites. That
refusal is the observed baseline. A dedicated **empty-only occurrence** could
preserve the single collection value without inventing an element carrier:
project no per-instance storage with an explicit schema member descriptor,
or expose a field-specific read-only empty marker with no element API. Both
leave other occurrences and collection templates alone; neither can offer the
existing `std::vector<T>`-typed API for this field. Do not use `monostate`,
`nullptr`, a faux element, or `vector<Incomplete>` to fake this API, and do not
simply reuse the absent-only rule: it rejects an explicitly present `[]`.

For this narrow zero-minimum Record case the existing
[C++ codec pattern](../crates/backend-cpp/src/service_codec.rs) for inhabited
repeated members accepts omission or `[]` and emits omission for zero items.
A future empty-only projection could match that behavior, reject nonempty
arrays and wrong JSON types (including `null`) with the field path, and
perform no element dispatch. This preserves semantic value, not the original
wire spelling of `[]`. Require separate model, codec, naming and world-policy
review; do not lower or promote the production case in CPP-OMS-017.

## Synthetic evidence

The [fixture directory](../tests/fixtures/cpp-oms-017/) contains independent
XSDs and four standalone C++17 positive executables. The latter use a small
deterministic prefix format, **not** XML, OMS JSON or generated code. They
check construction, copy and move construction and assignment, copy
independence, destruction, structural equality, expected serialization and
decode round trips. Controls exercise malformed/truncated input, unknown
tags, missing required tagged payloads, cardinality, depth, node count and
input byte bounds. The C++ required-by-value source is deliberately an
expected compiler failure. The no-witness conclusion comes from the schema
equations, not from that compile failure alone.

| Check | Result |
| --- | --- |
| GCC 14.2.0 / Clang 19.1.7, libstdc++, Linux x86-64 | Each passed all four C++17 executables with strict warnings-as-errors and again under ASan + UBSan with leak detection (16 successful runs total); each rejected the incomplete required-by-value field with the expected diagnostic. |
| Unchanged CLI from the baseline, both worlds | 21 expected generation refusals, with diagnostics and no output directories: ordinary dependency cycles, generated closed-sum cycle, illegal ancestry, and abstract-value world/descendant restrictions. The closed-schema absent-only control produced an empty `Holder` struct. |
| Offline schema docs | Two runs on `mutual.xsd` produced byte-identical trees; the index contains both mutually recursive types. |
| Static and integrity checks | XSD well-formedness (`xmllint`), Bash syntax, Markdown parsing and local links, workspace `cargo fmt --check`, `git diff --check` and Git connectivity passed. |

Reproduce from the repository root with the local cached Rust dependencies,
GCC and Clang (including sanitizer runtimes):

```sh
cargo build --offline --locked -p ams-gra-codegen-oms --bin ams-gra-codegen-oms
bash scripts/check-cpp-oms-017-recursive.sh "$PWD/target/debug/ams-gra-codegen-oms"
```

Omit the CLI argument to run only the independent C++ tests. No external
schema, Sleet, service or network access is needed. The evidence is limited
to this fixture matrix; no UCI-wide campaign, OMS codec round trip, alternate
standard library, stack-scaling benchmark or runtime interoperability claim
is made.

## Recommended implementation sequence

1. **Analysis only:** Add occurrence-labelled effective value edges and a
   deterministic finite-witness/SCC report. Keep the existing planner and
   readiness decisions. Cover inherited effective members, mutually required
   products, multiple SCCs, mixed finite/nonfinite alternatives and both
   generation worlds. Prove selection still follows all semantic references.
2. **C++ Record model:** Add complete-type scheduling for a narrow subset,
   starting with vector-backed concrete Record cycles, then optional-single
   edges once the box API, resource and lifetime invariants are agreed.
   Compare acyclic golden headers and service signatures; compile standalone
   headers across TUs and supported standard libraries. Keep every other
   cyclic shape explicitly unsupported.
3. **Record codec and readiness:** Plan mutually callable helpers without
   flattening recursion, and enforce the traversal policy on encode, decode
   and cleanup. Add JSON fixture parity, limits, negative and allocation
   error tests. Promote only classifications backed by consistent model,
   service and codec checks, in that separately reviewed task.
4. **Tagged values:** Review the required-payload and moved-from contract;
   add recursive concrete Choices before considering closed abstract sums.
   Verify stable tags, explicit unusable states, and unchanged open-world
   failures. Keep previously unsupported unrelated schema features separate.
5. **Independent empty-only decision:** Review a distinct closed-schema
   occurrence kind and its public/wire semantics. Test absent-only versus
   empty-only, positive minimum, nillability, constraints, and an overlay that
   supplies a concrete descendant. This can proceed separately from steps
   1–4; it is not required to unlock recursive values.