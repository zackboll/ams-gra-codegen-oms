#!/usr/bin/env bash
# CPP-OMS-014 (test-only): execute every stage of scripts/run-real-sleet-test.sh
# INDEPENDENTLY against one explicitly identified broker and record each real
# exit status. The ordinary runner is fail-closed and stops at its first failing
# stage; this driver exists only so later, unrelated stages are still observed.
#
# It is NOT the ordinary runner and never reports it as passed: a stage that
# passes here does not qualify a complete runner that exited non-zero.
# Commands, packages, test binaries and expected markers are the runner's own;
# no expectation, fixture or dependency is changed. `--no-fail-fast` is added so
# every test binary of a stage executes and is counted.
#
# Usage: (set AMS_GRA_QUALIFICATION_BROKER* and both AMS_GRA_UCI_2_{5,6}_ROOT)
#   scripts/cpp_oms_014/independent_rust_python.sh EXISTING_BROKER_CHECKOUT NEW_EVIDENCE_DIR [stage-regex]
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
checkout="$(realpath -- "${1:?existing broker checkout required}")"
out="$(realpath -m -- "${2:?external evidence directory required}")"
only="${3:-.}"
case "$out/" in "$ROOT"/*) echo 'write evidence outside the repository' >&2; exit 2 ;; esac
: "${AMS_GRA_UCI_2_5_ROOT:?pinned UCI 2.5 root required}" "${AMS_GRA_UCI_2_6_ROOT:?pinned UCI 2.6 root required}"
selection="$(python3 "$ROOT/scripts/qualification_broker.py" shell)" || exit 2
eval "$selection"
# Same source-integrity checks as the runner, on the explicitly selected identity.
[[ "$(git -C "$checkout" rev-parse HEAD)" == "$SLEET_REV" ]] || { echo 'wrong broker revision' >&2; exit 2; }
[[ "$(git -C "$checkout" rev-parse 'HEAD^{tree}')" == "$SLEET_TREE" ]] || { echo 'wrong broker tree' >&2; exit 2; }
[[ -z "$(git -C "$checkout" status --porcelain)" ]] || { echo 'broker checkout is modified' >&2; exit 2; }
AMS_GRA_SLEET_BIN="$(python3 "$ROOT/scripts/qualification_broker.py" "$AMS_GRA_QUALIFICATION_BROKER" \
  "$checkout" "$checkout/target" --installed --path-only)" || exit "$?"
export AMS_GRA_SLEET_BIN
mkdir "$out" || { echo 'use a new evidence directory: stages keep per-run receipts' >&2; exit 2; }
{ echo "broker $SLEET_REPO $SLEET_REV $SLEET_TREE"; sha256sum "$AMS_GRA_SLEET_BIN"
  echo "oms $(git -C "$ROOT" rev-parse HEAD) $(git -C "$ROOT" rev-parse 'HEAD^{tree}')"
  grep -A2 'name = "sleet-client"' "$ROOT/Cargo.lock"; rustc +1.95.0 --version; } > "$out/identity.txt"
export AMS_GRA_REQUIRE_REAL_UCI_LOG=1 AMS_GRA_REQUIRE_REAL_UCI_RDMA=1 AMS_GRA_REQUIRE_REAL_UCI_MULTIMESSAGE=1
export AMS_GRA_REQUIRE_REAL_UCI_SURVIVABILITY=1 AMS_GRA_REQUIRE_REAL_UCI_DLZ=1
export AMS_GRA_REQUIRE_REAL_UCI_FILE_METADATA=1 AMS_GRA_REQUIRE_REAL_UCI_ORDERS_METADATA=1
export CARGO_PROFILE_RELEASE_BUILD_OVERRIDE_OPT_LEVEL=3 CARGO_PROFILE_DEV_OPT_LEVEL=3 PYTHONDONTWRITEBYTECODE=1
export RUNNER_TEMP="$out/runner-temp" TMPDIR="$out/runner-temp"
mkdir -p "$RUNNER_TEMP"
cd "$ROOT"
python3 "$ROOT/scripts/qualification_cargo.py" fetch --toolchain 1.95.0 || exit "$?"

stage() { # label command...
  local label="$1" status=0; shift
  [[ "$label" =~ $only ]] || return 0
  "$@" > "$out/$label.log" 2>&1 || status=$?
  echo "$status" > "$out/$label.exit"
  printf 'STAGE %s exit=%s\n' "$label" "$status"
}
facade() { # label tests...
  local label="$1" tests=(); shift
  for name in "$@"; do tests+=(--test "$name"); done
  stage "$label" cargo +1.95.0 test --release --locked --no-fail-fast -p ams-gra-oms-runtime-rust-facade-tests \
    "${tests[@]}" -- --show-output --test-threads=1
}
one() { # label test-binary exact-test [--ignored]
  stage "$1" cargo test --locked -p ams-gra-oms-runtime-rust-facade-tests --test "$2" -- ${4:-} --exact "$3" --nocapture
}

facade rust-oms-012-orders-metadata real_orders_metadata real_orders_metadata_consumer
stage rust-worker-lifecycle-controls bash scripts/check-rust-task-workers.sh
manifest="$ROOT/examples/rust-uci-client/Cargo.toml"
for release in 2.5 2.6; do
  export AMS_GRA_UCI_RELEASE="$release"
  if [[ "$release" == 2.5 ]]; then export AMS_GRA_UCI_ROOT="$AMS_GRA_UCI_2_5_ROOT"; else export AMS_GRA_UCI_ROOT="$AMS_GRA_UCI_2_6_ROOT"; fi
  stage "rust-standalone-$release-clippy" cargo +1.95.0 clippy --locked --all-targets --manifest-path "$manifest" -- -D warnings
  stage "rust-standalone-$release" cargo +1.95.0 test --locked --no-fail-fast --manifest-path "$manifest" -- \
    --include-ignored --nocapture --test-threads=1
done
unset AMS_GRA_UCI_RELEASE AMS_GRA_UCI_ROOT
facade rust-oms-010-file-metadata real_file_metadata real_file_metadata_consumer
facade rust-oms-006-dlz real_uci_dlz real_dlz_consumer
facade rust-oms-001-log real_uci_log
facade rust-oms-002-rdma real_uci_rdma real_rdma_consumer
facade rust-oms-003-multimessage real_uci_multimessage
facade rust-oms-004-survivability real_uci_survivability
facade rust-runtime-lifecycle runtime_lifecycle
one task049-facade real_sleet task049_generated_facade_round_trips_through_real_sleet
one task050-generated-codec generated_codec_sleet task050_generated_codec_round_trips_through_real_sleet
one task051-non-oam generated_codec_sleet_non_oam task051_non_oam_generated_codec_probe_against_real_sleet
one task052-hexbinary generated_codec_sleet_hexbinary task052_hex_binary_generated_codec_round_trips_through_real_sleet
one task053-constrained-binary generated_codec_sleet_constrained_binary task053_constrained_binary_generated_codec_round_trips_through_real_sleet
one task071-route-policy service_route_policy task071_real_sleet_policy
one task077-client-policy task077_sleet task077_real_sleet_client_policy --ignored
one task050-position-report real_uci_position_report real::task050_real_position_report_round_trips_through_real_sleet
one task052-subsystem-stream real_uci_subsystem_stream real::task052_real_subsystem_stream_round_trips_through_real_sleet

# Python: the runner's own stages, per supported interpreter, normal and optimized.
stage python-generator cargo +1.95.0 build --locked -p ams-gra-codegen-oms
export AMS_GRA_GENERATOR="$ROOT/target/debug/ams-gra-codegen-oms"
export AMS_GRA_PY016_GENERATION_CACHE="$RUNNER_TEMP/py016-generation"
mkdir -p "$AMS_GRA_PY016_GENERATION_CACHE"
for interpreter in ${PY006_PYTHONS:-${PYTHON:-python3}}; do
  version="$("$interpreter" -c 'import sys; print(str(sys.version_info.major) + "." + str(sys.version_info.minor))')"
  for check in 005 006 007 008 009 010 011 012; do
    PYTHON="$interpreter" stage "py$check-$version" bash "scripts/check-py$check-sleet.sh"
  done
  for policy in normal optimized; do
    options=(); [[ "$policy" == normal ]] || options=(-O)
    export AMS_GRA_PY016_FULL_SLEET_EVIDENCE="$RUNNER_TEMP/py010-sleet/py016/$version-$policy/registered"
    stage "python-registered-$version-$policy" "$interpreter" "${options[@]}" python/qualification/run.py sleet
    export AMS_GRA_PY016_FULL_SLEET_EVIDENCE="$RUNNER_TEMP/py010-sleet/py016/$version-$policy/owned"
    stage "python-owned-$version-$policy" "$interpreter" "${options[@]}" scripts/run-owned-python.py sleet
  done
done
echo 'CPP-OMS-014 independent stages recorded; see each *.exit (this is not the ordinary runner result)'