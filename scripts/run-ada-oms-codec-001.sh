#!/usr/bin/env bash
# ADA-OMS-CODEC-001: every generated-Ada gate of the cpp17-charconv-v1 runtime
# for one compiler on the current machine. Offline apart from Alire's pinned
# archives; synthetic fixtures only.
#
# Usage: scripts/run-ada-oms-codec-001.sh 14|16 NEW_SCRATCH_DIRECTORY GENERATOR
set -euo pipefail
if [[ $# -ne 3 ]]; then
  echo 'usage: scripts/run-ada-oms-codec-001.sh 14|16 NEW_SCRATCH_DIRECTORY GENERATOR' >&2
  exit 2
fi
compiler="$1"
mkdir "$2"
scratch="$(realpath "$2")"
generator="$(realpath "$3")"
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export PYTHONDONTWRITEBYTECODE=1
runtime=cpp17-charconv-v1
python3 scripts/ada_oms_codec_001_setup.py "$scratch/tools" --scratch "$scratch/setup" --compiler "$compiler"
python3 -I tests/cpp-codec/float64_oracle.py corpus "$scratch/corpus"
common=(--setup "$scratch/setup" --generator "$generator")
python3 scripts/check-ada-oms-codec-001.py float32 --scratch "$scratch/float32" "${common[@]}"
python3 scripts/task097/generated.py --scratch "$scratch/float64" "${common[@]}" \
  --corpus "$scratch/corpus/full" --namespace oam --runtime "$runtime"
python3 scripts/task097/conformance.py --scratch "$scratch/conformance" \
  --generated "$scratch/float64" --generator "$generator" --runtime "$runtime"
if [[ "$(uname -m)" == x86_64 ]]; then
  # Independent x87/MXCSR controls; AArch64 has one FPCR, covered by the bridge stage.
  python3 scripts/task097/environment.py --scratch "$scratch/environment" --generated "$scratch/float64"
fi
echo "ADA_OMS_CODEC_001_GENERATED_COMPLETE compiler=$compiler machine=$(uname -m) $(getconf GNU_LIBC_VERSION)"
