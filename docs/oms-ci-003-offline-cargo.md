# OMS-CI-003: stand-alone Rust qualification dependencies

## Why workspace fetch passed when stand-alone compilation failed

`cargo fetch --locked` permits a previously locked yanked version. A new
manifest without its own lock must resolve again. In a fresh Cargo home seeded
only from the old workspace lock, 0.2.17 was the only downloaded
`pin-project-lite` candidate and fresh offline resolution rejected it. The
first and latest failing scheduled runs show this in Tasks 061/062/063 and
the FileMetadata stand-alone consumer; incomplete shard inventories and
missing Python Sleet receipts followed the initial failures.

The inverse dependency graph did not change except for the leaf version:

| Direct parent of `pin-project-lite` | Requirement | Incoming paths |
| --- | --- | --- |
| `tokio` 1.53.1 | `^0.2.11` | runtime, pinned `sleet-client`, `tokio-tungstenite` (including `tokio-rustls`), facade test dev dependency |
| `futures-util` 0.3.34 | `^0.2.6` | pinned `sleet-client`, `tokio-tungstenite`, runtime and facade test dev dependencies |

The hosted unlocked FileMetadata package picked `futures-util` 0.3.32,
which requires the same `^0.2.6`. The workspace and example lockfiles change
only `pin-project-lite` 0.2.17 → 0.2.19 and its checksum. The shared consumer
lock moves from `tests/fixtures/rust-oms-012/consumer.Cargo.lock`, with the same
two changes and a rename of the root package. The [crates.io index](https://index.crates.io/pi/n-/pin-project-lite)
marks 0.2.16, 0.2.17 and 0.2.18 yanked; 0.2.19 is not yanked, satisfies both
requirements and declares Rust 1.37. Its downloaded crate SHA-256 matches the
index: `f120c8d5021b34abd2f2ffd7ee96687cbcd6c54a3e68d86b6169f4a5cd480ffe`.
There is no toolchain, MSRV or Sleet revision change. The pinned Sleet
checkout builds using its own unmodified lock; it is not a fresh resolution.

## Preparation contract and consumer audit

Use `python3 scripts/qualification_cargo.py fetch` before the pinned
Tasks 060/061/062/063/066 consumer probes (the wrappers perform this for
061/062/063/066; the alternating ASCII lane performs it for 060). Before
the facade external consumers, the real-Sleet runner uses the same command
with `--toolchain 1.95.0`. When invoking a facade driver directly, perform
that fetch with the same Cargo home before the outer test command.

Preparation uses `cargo fetch --locked` on the matching stand-alone
manifest. The tests use `init` to install the same manifest/lock and then
compile actual generated source with `--locked --offline`. The manifest
defines its own workspace and links only the production runtime/API and
`serde_json`. Cargo validates the lock against that manifest; the dependency
identity check also verifies that it is a subset of the workspace lock.

| Consumer | Before | Now |
| --- | --- | --- |
| Task 060 alternating ASCII vertical | Unlocked online | Shared lock, explicit fetch, offline execution |
| Task 060 synthetic generated codec | Unlocked offline | Shared lock, explicit fetch in comprehensive CI, offline execution |
| Tasks 061/062/063/066 verticals | Unlocked offline | Shared lock, explicit fetch, offline execution |
| FileMetadata, DLZ, RDMA external consumers | Unlocked offline | Shared lock, explicit fetch, offline execution |
| OrdersMetadata external consumer | Own pruned lock, assumed populated cache | Shared pruned lock, explicit fetch, unchanged locked offline checks |
| `examples/rust-uci-client` | Checked-in lock, online locked commands | Same contract, corrected leaf version |
| Pinned Sleet server | Own upstream lock and toolchain | Unmodified |
| Historical Task 068/075 research probes | Independent online resolution | Outside scheduled qualification; unchanged |
| Historical Task 097 differential harness | Independent offline generator-only graph against caller-selected baseline/candidate source | Outside scheduled qualification; does not include the runtime or `pin-project-lite` |

The PR smoke job runs `python3 scripts/check-qualification-cargo.py` on the
same runner as the existing Rust smoke. The test starts with an empty Cargo
home and target directory, verifies preparation and execution fail clearly
without dependencies, fetches, then requires a successful locked offline
execution marker. It also verifies that a planted executable failure cannot
pass and that Cargo did not rewrite the lock. It uses no pinned UCI inputs,
broker or mutable registry yank state.

## Hosted admission

Deep CI accepts a manual dispatch at an exact feature-branch commit. This
does not admit `ada-deep-pack-b`: its two compiler cells are explicitly
main-only. The branch run cannot count as the complete 14-job campaign.
That policy and the existing artifact requirements are unchanged.