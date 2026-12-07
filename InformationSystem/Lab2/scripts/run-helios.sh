#!/bin/sh
set -eu

DB_USER=${DB_USER:-$(id -un)}
DB_URL=${DB_URL:-jdbc:postgresql://pg:5432/studs}
DB_SCHEMA=${DB_SCHEMA:-${DB_USER}_lab2}
SERVER_ADDRESS=${SERVER_ADDRESS:-127.0.0.1}
PORT=${PORT:-18091}
export DB_USER DB_URL DB_SCHEMA SERVER_ADDRESS PORT

project=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$project"
jar=${LAB2_JAR:-"$project/build/libs/city-lab2.jar"}
[ -r "$jar" ] || { printf 'JAR not found: %s\n' "$jar" >&2; exit 1; }

if [ -z "${JAVA_BIN:-}" ]; then
    if [ -x /usr/local/openjdk17/bin/java ]; then
        JAVA_BIN=/usr/local/openjdk17/bin/java
    else
        JAVA_BIN=java
    fi
fi
if [ -z "${DB_PASSWORD:-}" ]; then
    tty_settings=$(stty -g </dev/tty)
    trap 'stty "$tty_settings" </dev/tty; exit 1' HUP INT TERM
    printf 'Password for PostgreSQL role %s: ' "$DB_USER" >/dev/tty
    stty -echo </dev/tty
    if ! IFS= read -r DB_PASSWORD </dev/tty; then
        stty "$tty_settings" </dev/tty
        exit 1
    fi
    stty "$tty_settings" </dev/tty
    trap - HUP INT TERM
    printf '\n' >/dev/tty
fi
export DB_PASSWORD
exec "$JAVA_BIN" -Xms64m -Xmx256m -XX:+UseSerialGC \
    -XX:MaxMetaspaceSize=128m -XX:CompressedClassSpaceSize=48m -XX:ReservedCodeCacheSize=64m \
    -Duser.timezone=UTC -showversion -jar "$jar"
