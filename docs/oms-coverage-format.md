# `oms-coverage-v1` format

The [JSON Schema](evidence/oms-coverage/inventory-v1.schema.json) describes the
structure. The repository validator additionally enforces semantics and provenance.

The inventory is UTF-8 JSON, serialized with sorted object keys, compact
separators, and a terminal newline. JSON and TSV can be stored as deterministic
gzip (mtime 0). The inventory and performance metrics are separate, so reruns
with the same executable and schema bytes can be compared byte-for-byte even
with different sharding, scratch paths, or timings.

| Top-level key | Type and meaning |
|---|---|
| `format` | Literal `oms-coverage-v1` |
| `releases` | Ordered objects with `release`, `schema_version`, `root`, filename-to-SHA-256 `hashes`, integer `denominator`, sorted Clark-name `messages` |
| `generator` | `commit`, `tree`, `executable_sha256` (lowercase hex) |
| `configurations` | Exact world × valid `(language,runtime,mode)` manifest, independent of results |
| `evaluations` | Rows sorted by `(release,message,world,language,runtime,mode)`; no duplicate keys |
| `completeness` | Integer `expected`, `observed`, `errors`, plus boolean `complete` |
| `summary` | `matrices` and `parity` calculated solely from keyed evaluations |
| `qualification` | `default: NOT_MEASURED` plus independently sourced `receipts` |

`world` is `closed-schema` or `open-extensions`. `language` is `ada`, `rust`,
`cpp`, or `python`. `runtime` is `portable` for default Ada, `default` for
the other backends, or an exact named opt-in Ada runtime. `portable` is pure Ada;
`cpp17-charconv-v1` is the C++-backed profile and the two `glibc` profiles use C.
Only the archived OMS-COVERAGE-001 baseline, recognized by its generator commit,
may omit `cpp17-charconv-v1`. `mode` is `model-api`
or `codec`. The named Ada runtime rows exist only in `codec` mode. Primary model
and API totals use `model-api`, not the dependency status echoed by codec mode.

Each row has `exit_code`, `error`, and `details`. A successful evaluation or
known readiness boundary has `error: null` and structured `details`. An
`EVALUATION_ERROR` has `details: null` and `error: {stage,diagnostic}`; stages
are `configuration`, `analysis`, and `execution`. Infrastructure errors and
missing rows make a campaign incomplete and cannot be published as a baseline.

`details.{model,api,codec}` contain `state` and `blocker`. States:

| State | Meaning |
|---|---|
| `READY` | Production readiness path admitted this capability |
| `NOT_READY` | Production readiness path identified a capability limit |
| `BLOCKED_BY_MODEL` | Model did not pass, so downstream capability was not admitted |
| `BLOCKED_BY_DEPENDENCY` | Model passed, but another prerequisite such as the typed API blocked codec evaluation |
| `NOT_MEASURED` | Deliberately not requested or no qualified evidence |
| `NOT_APPLICABLE` | Not meaningful for this configuration (e.g. a no-OMS codec; not part of the pinned message inventory) |
| `EVALUATION_ERROR` | Evaluation unavailable or invalid, not an unsupported construct |

For `NOT_READY`, the blocker holds `kind` (production category where typed),
`location` (declaration/member, or `null` if the production path did not supply
one), and the exact `diagnostic`. `selected`, `renderable_selected`, `support`,
`renderable_support`, `codec_emitted`, and `codec_renderable` are integer counts
or `null` when the analyzer cannot establish the count. `unsupported_selected`
and `unsupported_support` are arrays of Clark names from the production analyzer;
fail-fast renderers do not fabricate lists. Aggregate `first_blockers` buckets
are documented reporting groups, not backend capability rules. `parity.exactly`
has five counts, indexed 0–4 languages; `patterns` counts exact readiness masks,
and `differences` maps each non-unanimous qualified global to its ready languages.
All matrix percentages are fixed two-decimal strings rounded half-up with integer
arithmetic against the release denominator.

Qualification is keyed by `(release,message,world,language,runtime)` and each
receipt must match exactly one codec-ready evaluation. It lists only
`demonstrated` capabilities plus tested source commit/tree,
generator executable hash, exact schema/contract/artifact identities, verifier
outcomes, and the pinned receipt archive path/hash. The `current_revalidation`
record binds the historical receipt ID and archive hash to the inventory
generator's commit, tree, and executable hash, the current contract hash, and
the actual regenerated artifact hashes. The latter must match the historical
hashes exactly. It does not use readiness as proof. Older receipt records without
current artifact evidence must be regenerated with `--recheck-cpp` before
publication. The TSV repeats the evaluation key and exit, then JSON-valued error and
capability cells, counts, unsupported-declaration arrays, separate qualification
states, and receipt ID. Evidence is included on codec rows; a blank receipt or
missing evidence label means `NOT_MEASURED`. Parse TSV using a CSV reader with
tab delimiter and standard double-quote escaping.

The renderer reuses the inventory validator. Offline publication checks archive
metadata (including release pins and denominators), every expected evaluation
identity from the archived global list and fixed configurations, completeness,
matrices, percentages, parity, and recorded qualification provenance. It does
not independently establish the XSD global list, rerun the executable, or
regenerate artifacts. `oms_coverage.py --validate` with the pinned XSD paths
also independently enumerates and compares the actual schema closures.
`--reconcile` additionally rebuilds the measurements from the raw batch shard
manifests and reports, checks their individual capability verdicts and exits,
and requires identical canonical JSON. Only generation (`--admit-cpp` during a
campaign or `--recheck-cpp` on an existing inventory) produces a fresh artifact
revalidation record. Static checks of the record are not execution attestation.