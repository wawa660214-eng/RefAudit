# v3.0.1 partial run (2026-12-05, 22:36-23:17 UTC) -- superseded by v3.0.2

Runs completed with v3.0.1: v3_run1, v3_crossref, sources, case study. v3_run2 and analyze.py
were not run, because a bug was found and the writing thread chose to restart with v3.0.2.
v2_baseline.* are copies from results_v3.0 (v2 code unchanged).

## Real references flagged in v3_run1
None (0 of 130). The two v3.0 false positives (REAL_NODOI-44, REAL_NOISY-30) were no longer flagged.

## Bug found: journal-registry fallback for '&' did not work against the live Crossref API
v3.0.1 retried the /journals query with '&' replaced by 'and'. Measured on 2026-12-05:
- query "Assessment & Evaluation in Higher Education": 0 items
- query "assessment and evaluation in higher education": 0 items
- query "assessment evaluation higher education": 1 item (the journal); /journals/0260-2938 exists
- query "language learning technology": finds "Language Learning & Technology" (first of 5)
Effect in v3_run1: FAB_NODOI-02 (Assessment & Evaluation in Higher Education) and FAB_NODOI-29
(Language Learning & Technology) were flagged NOT_FOUND_ANYWHERE ("journal not in the Crossref
registry") instead of LIKELY_FABRICATED. The flag (ERROR) was correct, the stated reason was wrong.
The case study's ref 3 showed the same wrong reason. Offline tests mock the API and did not catch it.
Fixed in v3.0.2 (third query with function words dropped).
