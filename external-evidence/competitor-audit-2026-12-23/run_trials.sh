#!/usr/bin/env bash
# Requires previously verified dependencies and pinned Git checkouts described in README.md and REPRODUCE.md.
# Run from this evidence directory (a disposable copy is recommended).
set -eu
BASE="$PWD"
RT="${RT:?Set RT to the isolated Python runtime root}"
test -x "$RT/bin/python"
for mode in xlsx-tools-default xlsx-tools-max noirdoc-exact; do
 bwrap --die-with-parent --ro-bind /usr /usr --ro-bind /lib /lib --ro-bind /lib64 /lib64 --ro-bind "$RT" "$RT" --ro-bind "$BASE/deps" /deps --ro-bind "$BASE/inputs" /inputs --ro-bind "$BASE/scripts" /scripts --ro-bind "$BASE/baseline" /baseline --ro-bind "$BASE/competitors/xlsx-tools-mcp/src" /mcp-src --ro-bind "$BASE/competitors/mask-engine/src" /noirdocsrc --bind "$BASE/outputs" /out --tmpfs /tmp --proc /proc --dev /dev --clearenv --setenv HOME /tmp --setenv PATH /usr/bin --setenv PYTHONPATH /deps:/baseline:/mcp-src:/noirdocsrc --setenv PYTHONDONTWRITEBYTECODE 1 --chdir /out "$RT/bin/python" -B /scripts/runner.py "$mode"
done
for script in anonymizer_literal.py verify_performance.py; do
 bwrap --die-with-parent --ro-bind /usr /usr --ro-bind /lib /lib --ro-bind /lib64 /lib64 --ro-bind "$RT" "$RT" --ro-bind "$BASE/deps" /deps --ro-bind "$BASE/inputs" /inputs --ro-bind "$BASE/scripts" /scripts --ro-bind "$BASE/baseline" /baseline --ro-bind "$BASE/competitors/Anonymizer" /upstream --bind "$BASE/outputs" /out --tmpfs /tmp --proc /proc --dev /dev --clearenv --setenv HOME /tmp --setenv PATH /usr/bin --setenv PYTHONPATH /deps:/baseline --setenv PYTHONDONTWRITEBYTECODE 1 --chdir /out "$RT/bin/python" -B "/scripts/$script"
done
"$RT/bin/python" -B scripts/spotcheck.py
