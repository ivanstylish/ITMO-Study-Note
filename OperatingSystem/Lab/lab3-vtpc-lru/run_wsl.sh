#!/usr/bin/env bash
set -euo pipefail

source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
stamp=$(date +%Y%m%d-%H%M%S)-$$
linux_dir=$(mktemp -d "$HOME/vtpc-lru-$stamp.XXXXXX")
windows_results="$source_dir/results/wsl-$stamp"
mkdir -p "$windows_results"
cp -R "$source_dir"/{CMakeLists.txt,lib,test,tests,benchmark} "$linux_dir"
cd "$linux_dir"

publish() {
    local status=$?
    trap - EXIT
    cp -R evidence/. "$windows_results/"
    printf '\nEvidence: %s\nWSL workspace: %s\n' "$windows_results" "$linux_dir"
    exit "$status"
}

mkdir evidence
trap publish EXIT
exec > >(tee evidence/run.log "$windows_results/run.log") 2>&1

if command -v clang >/dev/null && command -v clang++ >/dev/null; then
    cc=clang
    cxx=clang++
else
    cc=gcc
    cxx=g++
fi

check_options=()
if ! command -v cmake >/dev/null; then
    check_options=(--no-ctest)
    echo "Build backend: $cc and $cxx directly (CMake is optional and was not found on PATH)."
fi

build_project() {
    local out=$1 type=$2
    if (( ${#check_options[@]} == 0 )); then
        cmake -S . -B "$out" -DCMAKE_BUILD_TYPE="$type" \
            -DCMAKE_C_COMPILER="$cc" -DCMAKE_CXX_COMPILER="$cxx"
        cmake --build "$out" -j
        return
    fi

    local -a flags=(-D_FILE_OFFSET_BITS=64 -Wall -Wextra -Wpedantic -Ilib)
    if [[ $type == Asan ]]; then
        flags+=(-g -fsanitize=address,undefined -fno-omit-frame-pointer)
    else
        flags+=(-O3 -DNDEBUG)
    fi
    mkdir -p "$out"/{lib,test,tests,benchmark}
    "$cc" --version > "$out/compiler.txt"
    "$cc" -std=gnu11 "${flags[@]}" -fPIC -shared lib/vtpc.c -o "$out/lib/libvtpc.so"
    local -a library=(-L"$out/lib" -Wl,-rpath,'$ORIGIN/../lib' -lvtpc)
    "$cc" -std=gnu11 "${flags[@]}" tests/vtpc_checks.c "${library[@]}" -o "$out/tests/vtpc_checks"
    "$cc" -std=gnu11 "${flags[@]}" benchmark/graph_traverse.c -o "$out/benchmark/graph_traverse"
    "$cc" -std=gnu11 "${flags[@]}" benchmark/graph_traverse_vtpc.c "${library[@]}" \
        -o "$out/benchmark/graph_traverse_vtpc"
    local source
    for source in test/lib/*.cpp; do
        "$cxx" -std=c++2b "${flags[@]}" -Itest/lib -c "$source" \
            -o "$out/test/$(basename "${source%.cpp}").o"
    done
    for source in test/test_*.cpp; do
        "$cxx" -std=c++2b "${flags[@]}" -Itest/lib "$source" "$out"/test/*.o "${library[@]}" \
            -o "$out/test/$(basename "${source%.cpp}")"
    done
}

build_project build Release
python3 tests/run_checks.py --build build --output evidence/functional "${check_options[@]}"
cp -R evidence/functional "$windows_results/"
python3 benchmark/run_benchmark.py --build build --output evidence/performance --large-size 1M "$@"
cp -R evidence/performance "$windows_results/"

build_project build-asan Asan
python3 tests/run_checks.py --build build-asan --output evidence/asan --skip-trace "${check_options[@]}"
