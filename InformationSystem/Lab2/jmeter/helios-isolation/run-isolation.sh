#!/bin/sh
set -eu

base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
for candidate in python3 python /usr/local/bin/python3.[0-9]*; do
    if command -v "$candidate" >/dev/null 2>&1 &&
        "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2>/dev/null; then
        exec "$candidate" "$base/compare-on-helios.py" "$@"
    fi
done

printf '%s\n' 'Python 3.8 or newer is required.' >&2
exit 1
