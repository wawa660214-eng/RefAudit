#!/usr/bin/env bash
# Full benchmark used in the paper. Needs network access to api.crossref.org, doi.org,
# api.openalex.org, eutils.ncbi.nlm.nih.gov and api.datacite.org.
# Usage: bash run_all.sh you@university.edu
# Optional: export OPENALEX_API_KEY=... (free key; the keyless OpenAlex budget is small)
#           export NCBI_API_KEY=...     (raises the PubMed rate limit)
set -euo pipefail
cd "$(dirname "$0")"
MAIL="${1:-}"
[ -f data/benchmark.json ] || python3 build_benchmark.py --mailto "$MAIL"
python3 run_benchmark.py --run v3_run1     --mailto "$MAIL"
python3 run_benchmark.py --run v2_baseline --mailto "$MAIL"
python3 run_benchmark.py --run v3_crossref --mailto "$MAIL"
python3 run_benchmark.py --run sources     --mailto "$MAIL"
python3 run_benchmark.py --run v3_run2     --mailto "$MAIL"   # test-retest, last so runs are hours apart
python3 analyze.py
