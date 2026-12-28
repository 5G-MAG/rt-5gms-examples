#!/bin/bash
# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
#
# Run the feature and standards tests of 5gms-conformance: the real Provider, Media AF, Media AS and Origin, without Docker, in one private
# network namespace. One command:
#
#     5gms-conformance/run.sh [--only step,step] [--keep-work] [--feature features/01-delivery-chain]
#     5gms-conformance/run.sh --all [--mutations]         every feature in turn (each in a namespace of its own); the status is 1 when one of them failed
#     5gms-conformance/run.sh --mutations [name,name]     make a component wrong on purpose and show that a test fails (the mutations of the feature given by --feature)
#     5gms-conformance/run.sh --selftest                  show that the checker for the OpenAPI files rejects wrong bodies
#
# The paths of the other repositories and tools come from the environment (README.md lists them with their defaults). E2E_ENV may name a
# shell file that sets them. The exit status is 0 when every step passed, 1 when a step failed, 2 when the environment is not complete.
set -u
here=$(cd "$(dirname "$0")" && pwd)
feature="features/01-delivery-chain"
only=""
keep=0
mutate=""
mutations=0
selftest=0
all=0
while [ $# -gt 0 ]; do
    case "$1" in
        --only) only="$2"; shift 2;;
        --keep-work) keep=1; shift;;
        --mutations) mutations=1; if [ $# -gt 1 ] && [ "${2#--}" = "$2" ]; then mutate="$2"; shift; fi; shift;;
        --selftest) selftest=1; shift;;
        --all) all=1; shift;;
        --feature) feature="$2"; shift 2;;
        -h|--help) sed -n '2,15p' "$0"; exit 0;;
        *) echo "unknown argument: $1" >&2; exit 2;;
    esac
done
[ -n "${E2E_ENV:-}" ] && . "$E2E_ENV"

if [ "$all" = 1 ]; then
    status=0
    for dir in "$here"/features/*/; do
        name=$(basename "$dir")
        echo "== $name"
        args=(--feature "features/$name")
        [ "$mutations" = 1 ] && args+=(--mutations)
        [ "$keep" = 1 ] && args+=(--keep-work)
        E2E_WORK=${E2E_WORK:+$E2E_WORK/$name} "$0" "${args[@]}" || status=1
    done
    exit $status
fi

python=python3
[ -n "${ASVENV:-}" ] && python="$ASVENV/bin/python"
repos=${REPOS:-$(cd "$here/../.." && pwd)}
origin_dir=${ORIGIN_DIR:-$repos/rt-media-origin}

work=${E2E_WORK:-$(mktemp -d "${TMPDIR:-/tmp}/5gms-conformance.XXXXXX")}
mkdir -p "$work"
cleanup() { [ "$keep" = 1 ] || [ -n "${E2E_WORK:-}" ] || rm -rf "$work"; }
trap cleanup EXIT

# Python packages for the validation of the bodies (jsonschema and PyYAML); installed into the scratch directory only if the Python has none
if ! "$python" -c 'import jsonschema, referencing, yaml' 2>/dev/null; then
    if [ -z "${E2E_PYDEPS:-}" ]; then
        echo "installing jsonschema and PyYAML into $work/pydeps (set E2E_PYDEPS to a directory that has them to skip this)"
        timeout 300 "$python" -m pip install --quiet --disable-pip-version-check --target "$work/pydeps" jsonschema pyyaml || { echo "pip install failed" >&2; exit 2; }
        export E2E_PYDEPS="$work/pydeps"
    fi
fi

# The Origin is a Node.js program: its declared dependencies (package-lock.json) go into the scratch directory, the repository is not touched
if [ -z "${ORIGIN_NODE_MODULES:-}" ]; then
    if [ -d "$origin_dir/node_modules" ]; then
        export ORIGIN_NODE_MODULES="$origin_dir/node_modules"
    elif [ -f "$origin_dir/package-lock.json" ]; then
        echo "installing the dependencies of the Origin into $work/origin-deps"
        mkdir -p "$work/origin-deps" && cp "$origin_dir/package.json" "$origin_dir/package-lock.json" "$work/origin-deps/" \
            && (cd "$work/origin-deps" && timeout 300 npm ci --no-audit --no-fund --ignore-scripts --silent) || { echo "npm ci failed" >&2; exit 2; }
        export ORIGIN_NODE_MODULES="$work/origin-deps/node_modules"
    fi
fi

# Everything runs in one private network namespace (user and network): the loopback addresses and the ports cannot clash with anything else.
# The whole run has a time limit; the program stops every process it started, by pid.
export E2E_WORK="$work" E2E_REAL_UID="$(id -u)" E2E_REAL_GID="$(id -g)" REPOS="$repos"
if [ "$selftest" = 1 ]; then
    PYTHONPATH="${E2E_PYDEPS:-}" "$python" "$here/lib/selftest.py"
    exit $?
fi
if [ "$mutations" = 1 ]; then
    [ -n "$mutate" ] || mutate=$("$python" -c 'import sys; sys.path.insert(0, sys.argv[1]); import mutations; print(",".join(mutations.names(sys.argv[2])))' "$here/lib" "$(basename "$feature")")
    status=0
    for name in ${mutate//,/ }; do
        export E2E_WORK="$work/mutation-$name"
        mkdir -p "$E2E_WORK"
        timeout --signal=TERM --kill-after=30 "${E2E_TIMEOUT:-900}" \
            unshare -Urn nice -n "${E2E_NICE:-5}" "$python" "$here/lib/run_chain.py" "$here/$feature" --mutation "$name" --results "$here/results" || status=1
    done
    "$python" "$here/lib/mutation_report.py"
    exit $status
fi
timeout --signal=TERM --kill-after=30 "${E2E_TIMEOUT:-900}" \
    unshare -Urn nice -n "${E2E_NICE:-5}" "$python" "$here/lib/run_chain.py" "$here/$feature" ${only:+--only "$only"} --results "$here/results"
status=$?
exit $status
