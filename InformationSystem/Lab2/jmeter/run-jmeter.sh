#!/bin/sh
set -eu

project=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$project"

if [ ! -f jmeter/run-helios.py ]; then
    printf '%s\n' 'Place this script beside the jmeter/ directory from the Helios deployment archive.' >&2
    exit 1
fi

python_bin=
for candidate in python3 python /usr/local/bin/python3.[0-9]*; do
    if command -v "$candidate" >/dev/null 2>&1 &&
        "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2>/dev/null; then
        python_bin=$(command -v "$candidate")
        break
    fi
done
if [ -z "$python_bin" ]; then
    printf '%s\n' 'Python 3.8 or newer is required.' >&2
    exit 1
fi

jmeter_bin=$(command -v jmeter || :)
if [ -z "$jmeter_bin" ]; then
    distribution=apache-jmeter-5.6.3
    jmeter_bin="$HOME/.local/opt/$distribution/bin/jmeter"
    if [ ! -f "$jmeter_bin" ]; then
        archive="$project/$distribution.zip"
        if [ ! -f "$archive" ]; then
            archive="$HOME/$distribution.zip"
        fi
        if [ ! -f "$archive" ]; then
            printf 'Upload %s.zip to %s, then run this script again.\n' "$distribution" "$project" >&2
            exit 1
        fi
        mkdir -p "$HOME/.local/opt"
        tar -xf "$archive" -C "$HOME/.local/opt"
    fi
    if [ ! -x "$jmeter_bin" ]; then
        chmod u+x "$jmeter_bin"
    fi
fi

if [ "$#" -eq 0 ]; then
    set -- --scenario 03-uniqueness
fi
exec "$python_bin" jmeter/run-helios.py --jmeter "$jmeter_bin" "$@"
