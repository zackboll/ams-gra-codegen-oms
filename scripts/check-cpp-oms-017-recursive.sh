#!/usr/bin/env bash
# Usage: bash scripts/check-cpp-oms-017-recursive.sh [absolute-path-to-baseline-cli]
set -euo pipefail
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fixtures="$repo/tests/fixtures/cpp-oms-017"
scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT
export LC_ALL=C

strict=(-std=c++17 -Wall -Wextra -Wpedantic -Werror -Wconversion -Wsign-conversion
        -Wshadow -Wold-style-cast -Wcast-align -Wnon-virtual-dtor -Woverloaded-virtual
        -Wnull-dereference -Wdouble-promotion -Wformat=2)
sanitize=(-O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all
          -fno-omit-frame-pointer -fno-pie -no-pie)

expect_failure() {
    local status="$1" diagnostic="$2" result=0
    shift 2
    "$@" >"$scratch/failure.log" 2>&1 || result=$?
    if [[ "$result" != "$status" ]] || ! grep -Fq -- "$diagnostic" "$scratch/failure.log"; then
        printf 'Expected exit %s with %s; got exit %s: %s\n' "$status" "$diagnostic" "$result" "$*" >&2
        cat "$scratch/failure.log" >&2
        return 1
    fi
}

for compiler in g++ clang++; do
    "$compiler" --version | sed -n '1p'
    for fixture in optional mutual collection tagged; do
        "$compiler" "${strict[@]}" "$fixtures/$fixture.cpp" -o "$scratch/strict"
        "$scratch/strict"
        "$compiler" "${strict[@]}" "${sanitize[@]}" "$fixtures/$fixture.cpp" -o "$scratch/sanitized"
        ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 "$scratch/sanitized"
        echo "PASS $compiler $fixture (strict, ASan+UBSan+leaks)"
    done
    expect_failure 1 'incomplete type' "$compiler" "${strict[@]}" -fsyntax-only "$fixtures/required.cpp"
    echo "PASS $compiler required (expected compile failure)"
done

if [[ $# == 0 ]]; then
    echo 'CLI checks not run (no baseline CLI supplied)'
    exit 0
fi
cli="$1"
ns='{urn:example:recursive}'

reject_generation() {
    local fixture="$1" world="$2" diagnostic="$3"
    local output="$scratch/$fixture-$world"
    expect_failure 1 "$diagnostic" "$cli" generate --schema "$fixtures/$fixture.xsd" \
        --language cpp --world "$world" --output "$output"
    if [[ -e "$output" ]]; then
        echo "Unexpected generation output at $output" >&2
        return 1
    fi
    echo "PASS baseline $world $fixture (expected refusal)"
}

for world in closed-schema open-extensions; do
    prefix='cyclic type declaration dependencies are unsupported:'
    reject_generation optional "$world" "$prefix ${ns}Node -> ${ns}Node"
    reject_generation mutual "$world" "$prefix ${ns}Alpha -> ${ns}Beta -> ${ns}Alpha"
    reject_generation collection "$world" "$prefix ${ns}Tree -> ${ns}Tree"
    reject_generation tagged "$world" "$prefix ${ns}Term -> ${ns}Term"
    reject_generation required "$world" "$prefix ${ns}Required -> ${ns}Required"
    reject_generation required-collection "$world" "$prefix ${ns}Tree -> ${ns}Tree"
    reject_generation required-choice "$world" "$prefix ${ns}Term -> ${ns}Term"
    reject_generation inheritance "$world" "complex-type inheritance cycle: ${ns}Alpha -> ${ns}Beta -> ${ns}Alpha"
done

reject_generation closed-sum closed-schema \
    "cyclic generated value dependencies are unsupported: ${ns}Value -> ${ns}Branch -> ${ns}Value"
reject_generation closed-sum open-extensions 'Value is not closed under open-extensions generation'
reject_generation empty-collection closed-schema 'NoPayload has no concrete structural descendants'
reject_generation empty-collection open-extensions 'NoPayload is not closed under open-extensions generation'
reject_generation absent-only open-extensions 'NoPayload is not closed under open-extensions generation'
"$cli" generate --schema "$fixtures/absent-only.xsd" --language cpp --world closed-schema \
    --output "$scratch/control"
printf 'struct Holder {\n};\n' >"$scratch/expected"
sed -n '/^struct Holder {$/,/^};$/p' "$scratch/control/recursive.hpp" >"$scratch/actual"
cmp "$scratch/expected" "$scratch/actual"
echo 'PASS baseline closed-schema absent-only (empty generated Holder)'

"$cli" docs --schema "$fixtures/mutual.xsd" --output "$scratch/docs-a"
"$cli" docs --schema "$fixtures/mutual.xsd" --output "$scratch/docs-b"
test -s "$scratch/docs-a/index.html"
grep -Fq 'Alpha' "$scratch/docs-a/index.html"
grep -Fq 'Beta' "$scratch/docs-a/index.html"
diff -r "$scratch/docs-a" "$scratch/docs-b"
echo 'PASS baseline schema docs (recursive types, deterministic output)'