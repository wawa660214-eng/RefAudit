#!/usr/bin/env bash
# The worked example in the paper: an AI-drafted student reference list (examples/case_study_refs.txt).
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p results/case_study
python3 ../src/verify_references.py ../examples/case_study_refs.txt --mailto "${1:-}" --no-cache \
  --csv results/case_study/report.csv --json results/case_study/report.json \
  --fix results/case_study/refs_corrected.json --apa results/case_study/references_corrected.md \
  | tee results/case_study/console.txt || true
