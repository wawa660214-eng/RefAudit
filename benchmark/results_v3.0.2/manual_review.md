# Manual review, RefAudit v3.0.2 (final benchmark run)

Runs: v3_run1 2026-12-05 23:21-23:37 UTC; v3_crossref 23:37-23:50 UTC; case study 23:51 UTC;
v3_run2 2026-12-06 00:55-01:12 UTC (test-retest gap between run starts: 1 h 34 min).
sources.jsonl was copied from the v3.0.1 run (results_v3.0.1/, 2026-12-05 23:04-23:16 UTC);
the sources run queries each index independently and does not use the journal registry changed
in v3.0.2. v2_baseline.* were copied from results_v3.0/ (v2 code unchanged).
Frozen data files (data/benchmark.json, data/real_sample.json) are byte-identical to those of
the v3.0 run. No code was changed between v3_run1 and v3_run2.

## Invented or erroneous references accepted as real (v3_run1)
None (0 of 190). No hand check was needed.

## Real references flagged (v3_run1)
None (0 of 130). The v3.0 false positives REAL_NODOI-44 (duplicate Crossref records after a
journal rename) and REAL_NOISY-30 (Crossref placeholder author "&NA;") are no longer flagged.

## Positives missed (v3_run1)
None.

## Checks of the v3.0.1 bug fix
FAB_NODOI-02 (Assessment & Evaluation in Higher Education) and FAB_NODOI-29 (Language Learning &
Technology) are now LIKELY_FABRICATED with the journal found in the registry. Case study ref 3 is
now LIKELY_FABRICATED (journal found, ISSN 0260-2938). Live check on 2026-12-05: the Crossref
/journals query "language learning technology" returns "Language Learning & Technology".

## Not done
Step 10 (Badalova & Mayr Zenodo dataset): zenodo.org is not reachable from the run environment.
See results_v3.0/manual_review.md and results_v3.0.1/manual_review.md for the earlier runs.
