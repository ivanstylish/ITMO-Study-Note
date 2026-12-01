#!/usr/bin/env bash
set -euo pipefail

project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
if [[ ${1:-} == --build-only ]]; then
    work="$HOME/.cache/vtpc-lru/vscode"
    mkdir -p -- "$work"
else
    work=$(mktemp -d "$HOME/vtpc-demo.XXXXXX")
    trap 'rm -rf -- "$work"' EXIT
fi
cc=${CC:-gcc}
flags=(-std=gnu11 -D_FILE_OFFSET_BITS=64 -Wall -Wextra -Wpedantic -g -I"$project/lib")

"$cc" "${flags[@]}" -fPIC -shared "$project/lib/vtpc.c" -o "$work/libvtpc.so"
"$cc" "${flags[@]}" "$project/tests/vtpc_checks.c" -L"$work" \
    -Wl,-rpath,'$ORIGIN' -lvtpc -o "$work/vtpc_checks"

if [[ ${1:-} == --build-only ]]; then
    exit 0
fi

# Keep the test files on the Linux filesystem even when VS Code opens D:.
cd "$work"
VTPC_CACHE_BLOCKS=3 ./vtpc_checks lru
VTPC_CACHE_BLOCKS=64 ./vtpc_checks api
