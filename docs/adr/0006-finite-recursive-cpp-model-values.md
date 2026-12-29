# ADR 0006: Represent finite recursive C++ model values without shared ownership

## Status

Proposed (CPP-OMS-017). This records a design preference, not an implemented
representation or a change to readiness.

## Context

The shared planner currently requires an acyclic type emission order. This
rejects both schemas with no finite value and schemas whose finite values need
out-of-line storage. A forward declaration alone cannot make an inline record
member, `std::optional<T>` or a `std::variant` alternative containing `T` by
value work with incomplete `T`.

## Decision

Separate three concerns: valid schema ancestry, existence of a finite value,
and the order in which C++ definitions need complete types. Compute finite
inhabitance from the actual Record, Choice and closed-sum semantics, not by
removing optional edges from the only dependency graph. Plan storage around
the complete-type dependencies left after choosing representations. Retain
every semantic edge for selection, validation and codec traversal.

- Reuse the vector-backed collection carriers for recursive collection edges
  where C++17 incomplete-type checks permit it. Keep schema bounds and element
  values; do not add an allocation per element just to break type ordering.
- For optional singleton edges that must break a layout cycle, prefer an
  optional-like owning value box backed by `std::unique_ptr`, with deep copy.
  Leave required inline fields alone where the remaining layout permits it.
- When a tagged recursive branch needs indirection, box the payload, not the
  tag, and require a payload when forming the branch. Do not add a synthetic
  empty alternative. Design the moved-from and error states before exposing
  any public carrier. Scope recursive choices and abstract closed sums
  separately from the first Record implementation.
- Keep acyclic generated surfaces unchanged. Reject invalid ancestry,
  recursion with no finite witness, and recursion outside the explicitly
  supported subset. Do not treat graph identity, shared ownership, or a null
  required field as a schema value. Do not promote codec readiness without
  bounded traversal and matching model/codec checks.

## Consequences

Copies of recursive values own independent subtrees. There is heap and stack
cost to construction, copying and destruction, and a recursive field that
needs boxing is not literally `std::optional<T>` or `T` in the API. Even
without shared ownership, exposing unrestricted mutable references into an
owning subtree can permit a move of an ancestor into its own descendant.
Choose a mutation and lifetime contract that prevents this rather than
assuming unique ownership alone establishes a tree invariant.

The [feasibility assessment](../task-cpp-oms-017-recursive-schema-feasibility.md)
compares options, records the synthetic results, and identifies the remaining
review gates. The permanently empty collection question is separate and does
not revise [ADR 0004](0004-open-extension-points.md).
## Implementation status

[CPP-OMS-018](../task-cpp-oms-018-finite-inhabitance.md) implements the first
concern, existence of a finite value, together with deterministic recursive
component diagnostics, as backend-independent analysis. It does not change the
emission planner, any generated output or readiness, and it does not implement
any storage representation described above. This record stays Proposed. On the
pinned UCI releases every recursive component passes through a closed abstract
sum, which bears on the order in which the representations are implemented.
