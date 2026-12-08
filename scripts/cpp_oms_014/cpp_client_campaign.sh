#!/usr/bin/env bash
# CPP-OMS-014 (test-only): the documented CPP-OMS-009/010/012/013 standalone
# client reproductions, in one external scratch directory, for one strict
# compiler and one explicitly identified broker. It only sequences the existing
# build.sh, raw peers and check_*.py harnesses from the task documents; it adds
# no expectation and changes no production source. Every campaign's real exit
# status is recorded; a later campaign still runs after an earlier failure.
#
# Usage: (set AMS_GRA_QUALIFICATION_BROKER* for a non-default broker, and both
#         AMS_GRA_UCI_2_{5,6}_ROOT; CXX selects the compiler, default g++)
#   scripts/cpp_oms_014/cpp_client_campaign.sh NEW_SCRATCH_DIR CLEAN_BUILT_BROKER_CHECKOUT [campaign-regex]
# With a campaign-regex the existing build in SCRATCH_DIR is reused (the client
# binaries do not depend on the broker) and only matching campaigns run, each
# into a new evidence directory. Staged bundles go to the sibling SCRATCH_DIR.deploy.
set -uo pipefail
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
s="$(realpath -m -- "${1:?new external scratch directory required}")"
sleet="$(realpath -- "${2:?clean broker checkout with target/release/sleet required}")"
case "$s/" in "$repo"/*) echo 'use scratch outside the repository' >&2; exit 2 ;; esac
: "${AMS_GRA_UCI_2_5_ROOT:?pinned UCI 2.5 root required}" "${AMS_GRA_UCI_2_6_ROOT:?pinned UCI 2.6 root required}"
only="${3:-}"
tag="${4:-}"   # optional evidence suffix, e.g. -baseline, for a second broker on the same build
if [[ -z "$only" ]]; then mkdir "$s" || exit 2; else [[ -x "$s/wire_peer" ]] || { echo 'no existing build to reuse' >&2; exit 2; }; fi
deploy="$s.deploy$tag"
cd "$repo"
cxx="${CXX:-g++}"
client=examples/cpp-uci-client
strict=(-std=c++17 -Wall -Wextra -Wpedantic -Werror -Wconversion -Wsign-conversion
        -Wshadow -Wold-style-cast -Wcast-align -Wnon-virtual-dtor -Woverloaded-virtual
        -Wnull-dereference -Wdouble-promotion -Wformat=2 -O1 -pthread)
inc=(-I cpp/oms-lacal-runtime/include -I "$client/src" -I tests/cpp-lacal)
export PYTHONDONTWRITEBYTECODE=1

build() {
  set -e
  "$cxx" --version | head -1
  for peer in wire_peer negative_peer; do
    "$cxx" "${strict[@]}" "${inc[@]}" "$client/tests/$peer.cpp" -o "$s/$peer"
  done
  for v in 25 26; do
    root=$AMS_GRA_UCI_2_5_ROOT
    if [[ $v == 26 ]]; then root=$AMS_GRA_UCI_2_6_ROOT; fi
    base=("$client/build.sh" --release "2.${v:1}" --schema "$root" --out "$s")
    for tls in "" --with-tls; do
      CXX="$cxx" "${base[@]}" $tls
      CXX="$cxx" "${base[@]}" --with-rdma $tls
      CXX="$cxx" "${base[@]}" --with-rdma --with-survivability $tls
    done
    hash=$(sha256sum "$root" | cut -d' ' -f1)
    define=(-DCPP_UCI_CLIENT_UCI_RELEASE="$v" "-DCPP_UCI_CLIENT_SCHEMA_SHA256=\"$hash\"" -DCPP_UCI_CLIENT_WITH_RDMA=1)
    profile="uci$v-log-rdma"
    "$cxx" "${strict[@]}" "${inc[@]}" -I "$s/generated/$profile" "${define[@]}" "$client/tests/multimessage_test.cpp" \
      "$s/obj/$profile/owp.o" "$s/obj/$profile/runtime.o" -o "$s/receiver-$v"
    define+=(-DCPP_UCI_CLIENT_WITH_SURVIVABILITY=1)
    profile="uci$v-log-rdma-survivability"
    "$cxx" "${strict[@]}" "${inc[@]}" -I "$s/generated/$profile" "${define[@]}" "$client/tests/survivability_test.cpp" \
      "$s/obj/$profile/owp.o" "$s/obj/$profile/runtime.o" -o "$s/survivability-$v"
    "$cxx" "${strict[@]}" "${inc[@]}" -I "$s/generated/$profile-tls" -DAMS_GRA_LACAL_ENABLE_TLS=1 "${define[@]}" \
      "$client/tests/survivability_test.cpp" "$s/obj/$profile-tls/owp.o" "$s/obj/$profile-tls/runtime.o" \
      -lssl -lcrypto -o "$s/survivability-$v-tls"
  done
}

stage() {
  set -e
  mkdir "$deploy" "$deploy/bundles" "$deploy/empty-cwd"
  find "$s/bin" "$s/generated" -type f -print0 | sort -z | xargs -0 sha256sum > "$deploy/before"
  for r in 2.5 2.6; do
    for p in A B C; do
      for t in plain tls; do
        a=uci${r/./}
        case $p in B) a+=-log-rdma ;; C) a+=-log-rdma-survivability ;; esac
        [[ $t == plain ]] || a+=-tls
        b="$deploy/bundles/$a"
        python3 "$repo/$client/deploy/stage.py" --build "$s" --out "$b" --release "$r" --profile "$p" --variant "$t"
        cmp "$b/bin/cpp-uci-client-$a" "$s/bin/cpp-uci-client-$a"
        (cd "$deploy/empty-cwd" && env -i PATH=/usr/bin:/bin LC_ALL=C python3 "$b/check.py" --release "$r" --profile "$p" --variant "$t" "$b")
      done
    done
  done
  sha256sum --quiet -c "$deploy/before"
  missing=()
  if [[ -x /usr/bin/bwrap ]]; then missing=(--missing-libs); else echo 'NOT RUN: --missing-libs control (bubblewrap unavailable)'; fi
  python3 -B "$repo/$client/tests/check_deployment.py" --build "$s" --scratch "$deploy" "${missing[@]}"
}

record() { # label command...
  local label="$1" status=0; shift
  if [[ -n "$only" && ! "$label" =~ $only ]]; then return 0; fi
  label+="$tag"
  ( "$@" ) > "$s/$label.log" 2>&1 || status=$?
  echo "$status" > "$s/$label.exit"
  printf 'CAMPAIGN %s compiler=%s exit=%s\n' "$label" "$cxx" "$status"
  return "$status"
}

common=(--sleet "$sleet" --schema25 "$AMS_GRA_UCI_2_5_ROOT" --schema26 "$AMS_GRA_UCI_2_6_ROOT")
if [[ -z "$only" ]]; then record build build || exit 1; fi
record cpp-oms-009 python3 "$client/tests/check_log_rdma.py" --build "$s" --log-build "$s" --wire "$s/wire_peer" \
  --peer "$s/negative_peer" --out "$s/evidence-009$tag" "${common[@]}"
record cpp-oms-010 python3 "$client/tests/check_survivability.py" --build "$s" --wire "$s/wire_peer" \
  --peer "$s/negative_peer" --out "$s/evidence-010$tag" "${common[@]}"
record cpp-oms-012 python3 "$client/tests/check_verified_wss.py" --build "$s" --plain "$s" --wire "$s/wire_peer" \
  --out "$s/evidence-012$tag" "${common[@]}"
if record cpp-oms-013-stage stage; then
  # The staged application sees an empty environment; only the explicit broker
  # identity is passed through to the harness (absent for the default pin).
  passthrough=()
  for name in "${!AMS_GRA_QUALIFICATION_BROKER@}"; do passthrough+=("$name=${!name}"); done
  record cpp-oms-013 bash -c 'cd "$1" && shift && exec "$@"' _ "$deploy/empty-cwd" \
    env -i PATH=/usr/bin:/bin LC_ALL=C "${passthrough[@]}" python3 -B "$repo/$client/tests/check_verified_wss.py" \
    --bundles "$deploy/bundles" --build "$s" --out "$deploy/qualification" --wire "$s/wire_peer" "${common[@]}"
fi
echo "CPP-OMS-014 standalone client campaigns recorded in $s (see *.exit)"