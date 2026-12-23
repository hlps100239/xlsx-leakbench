#!/usr/bin/env bash
# Run from disposable copy of this directory: bash run_trials.sh <runtime-root> <synthetic-QA-root>
set -eu
BASE="$PWD"
RT="$1"; QA_ROOT="$2"
UPSTREAM="$BASE/competitors/pii-guard/src"
test "$(git -C "$(dirname "$UPSTREAM")" rev-parse HEAD)" = "988d75cc1fdcde987453e9ad015b18cc63f1d1c8"
mkdir -p "$BASE/results"
for script in run_pii_guard.py run_presidio_bounded.py run_pii_guard_formats.py run_presidio_formats.py run_presidio_default_threshold_formats.py; do
 case "$script" in
  *formats*) FIXTURES="$QA_ROOT/types" ;;
  *) FIXTURES="$QA_ROOT" ;;
 esac
 timeout 300 bwrap --die-with-parent --ro-bind /usr /usr --ro-bind /lib /lib --ro-bind /lib64 /lib64 --ro-bind "$RT" "$RT" --ro-bind "$BASE/deps" /deps --ro-bind "$FIXTURES/manifest.json" /qa/manifest.json --ro-bind "$FIXTURES/fixtures" /qa/fixtures --ro-bind "$BASE/scripts" /scripts --ro-bind "$UPSTREAM" /src --bind "$BASE/results" /out --tmpfs /tmp --proc /proc --dev /dev --clearenv --setenv HOME /tmp --setenv PATH /usr/bin --setenv PYTHONPATH /deps:/src --setenv PYTHONDONTWRITEBYTECODE 1 --setenv HF_HUB_OFFLINE 1 --setenv TRANSFORMERS_OFFLINE 1 --setenv OMP_NUM_THREADS 1 --setenv OPENBLAS_NUM_THREADS 1 --chdir /out "$RT/bin/python" -B -u "/scripts/$script"
done
