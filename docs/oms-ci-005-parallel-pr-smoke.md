# OMS-CI-005: parallel PR smoke qualification

## Baseline

The base is `8d3a544f4f26ebe60a7bcf9334375f9087ec9a49`, the merge of
[OMS-COVERAGE-001 (#234)](https://github.com/zackboll/ams-gra-codegen-oms/pull/234).
The two successful #234 runs selected all four languages and ran the same
product smoke commands and inventory controls as the parallel workflow. The
final #234 run is the primary comparison: it qualified the product tree that
landed on main. The previous run is included to show timing variation.

| GitHub Actions timing (seconds) | [51246501753](https://github.com/zackboll/ams-gra-codegen-oms/actions/runs/51246501753) | [51240855026](https://github.com/zackboll/ams-gra-codegen-oms/actions/runs/51240855026) |
| --- | ---: | ---: |
| Workflow elapsed, run creation to final update | 605 | 623 |
| Single job execution / critical path | 600 | 545 |
| Run creation to job creation (orchestration) | 1 | 0 |
| Job creation to job start (queue/provision) | 3 | 78 |
| Set up job | 2 | 1 |
| Checkout | 2 | 2 |
| Route actual proposed merge diff | <1 | <1 |
| Router and execution regression tests | 1 | 1 |
| OMS completion inventory mutation controls | 1 | <1 |
| Validate mandatory workflow contracts | 192 | 200 |
| Download and verify actionlint | 1 | <1 |
| Validate workflow syntax | <1 | <1 |
| Rust 1.95.0 setup | 7 | 9 |
| Python 3.11 setup | <1 | <1 |
| Download and verify Alire 2.1.1 | 1 | 1 |
| Python smoke | 20 | 24 |
| Rust smoke | 50 | 59 |
| Standalone Cargo dependency preparation | 36 | 39 |
| Ada smoke (includes GNAT and gprbuild provisioning) | 54 | 58 |
| Install Boost.Beast and OpenSSL | 107 | 15 |
| C++ smoke | 123 | 132 |
| Python post step / checkout post step / complete job | <1 / 1 / <1 | <1 / <1 / <1 |
| Runner minutes (unrounded execution) | 10.00 | 9.08 |
| Peak concurrent runners in this workflow | 1 | 1 |

Times come from the Actions run and jobs APIs and have whole-second granularity
(`<1` indicates equal API timestamps). Job setup measures on-runner setup;
GitHub does not split scheduler wait from VM provisioning before job start in
these data. The primary run's Ada log puts GNAT and gprbuild selection and
installation at about 20 seconds within the Ada smoke step. The difference in
APT timing and the 78-second queue on the second run are reasons not to treat
either baseline as a repeatable fixed duration.

The old DAG was a single chain. Its largest portions were the contract block
and C++ setup/smoke. In the new DAG those two overlap; static checks also no
longer hold up language jobs. Each backend builds its own debug CLI, so the
new workflow trades some runner time for a shorter critical path. The 36–39
seconds of standalone Cargo preparation do not justify a new Rust runner:
Rust plus preparation was shorter than either likely critical lane. Keep the
contract commands together initially: the inherited Task 077B layout suite
took 168 of the primary run's 192 contract seconds. Moving the other contract
commands to an extra runner would save at most about 24 seconds if contracts
are the bottleneck, and nothing if C++ finishes last. No caching or
artifact-sharing changes are needed.

## Required check and coverage equivalence

At the baseline, main's strict branch protection required exactly `PR smoke`
from GitHub Actions (app ID `15368`); the separate `signal` job was not
required, and no additional main branch rules applied. The same name is
published by the final job, not by any qualification lane. The trusted
signal workflow, branch protection, and superseding-PR cancellation policy
are unchanged.

The router and backend runner are unchanged. Documentation and workflow-only
diffs select no languages; owned paths select their respective language;
mixed paths select the union; shared generator inputs and unknown changes
select all four. As before, both mandatory validation groups run even with
no languages selected. The Rust job owns standalone Cargo preparation, and
the static job retains the exact `-k InventoryTests` invocation (17 offline
controls, including transport and qualification receipt tests). The mandatory
contract block is unchanged. The aggregate treats missing or noncanonical
outputs as errors and compares every terminal result to the expected result
for its route. The gate uses `always()` so a non-success dependency cannot
silently turn the required check into a skip. Whole-run cancellation can
cancel the gate too; it cannot turn it green. The gate has no checkout or
artifact dependency, and reads context JSON from its environment as data.

## Technical review and qualification

A second-pass review used a YAML parser independently of the stdlib layout
tests. It compared inherited step payloads across all 16 language selection
masks, allowing only the intended changes to checkout, router source checks,
the number of Rust toolchain setups, ordering, and the added aggregate. It
also checked that all prerequisites are direct dependencies of the aggregate,
that only language runners depend on routing, and that the aggregate has no
source checkout. The route verifies both parents of the proposed merge so it
cannot accept a stale base or a wrong PR head. A disposable divergent-history
fixture proves that base-branch changes do not leak into route selection.
Tests execute the aggregate's actual inline command with synthetic job results
to exercise failed, cancelled, skipped, missing, or inconsistent inputs. The
separate YAML review also evaluated 704 gate cases spanning every language
mask, both workflow flags, and individual terminal-result mutations.

The first hosted attempt exposed a missing input in the new static job: the
OMS receipt controls resolve historical commits and consumer blobs, which are
unavailable in a depth-one checkout. Static validation now uses full history,
as it did in the sequential workflow. The layout test pins that input; no
checks were relaxed. Language runners still use shallow checkouts.