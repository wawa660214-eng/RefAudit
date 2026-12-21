# Manual review, RefAudit v3.0.3 (final benchmark run)

Runs (all 2026-12-06 UTC, same frozen data as every earlier run): v3_run1 12:51-13:13;
v3_crossref 13:13-13:32; case study 13:32-13:33; sources 13:33-13:50; v3_run2 13:50-14:14
(test-retest gap between run starts: 59 min). v2_baseline.* were copied from results_v3.0.2/
(the v2 code is unchanged). No code was changed between v3_run1 and v3_run2.
The Crossref anonymous pool was throttling during these runs (HTTP 429); no --mailto was used.

Code changes since v3.0.2 (stress test, 2026-12-06; see refcheck/stress_test_v3.0.2/):
plain-text splitter keeps entries that start with a lower-case surname particle or a
non-Latin name; invisible characters are stripped from DOIs; a bare journal acronym that
spells the journal's initials (PNAS, PRL) is a loose match (WARN) instead of a mismatch;
a malformed HTTP 200 body is no longer cached; Ctrl-C saves the cache; unreadable input
gives a plain error (exit 2).

## Invented or erroneous references accepted as real (v3_run1)
None (0 of 190).

## Real references flagged (v3_run1)
None (0 of 130).

## Positives missed (v3_run1): 3, all during service failures
- CHIMERA_DOI-13: NETWORK_ERROR, "Crossref returned HTTP 429 -- rerun later" (13:06 UTC).
- WRONG_JOURNAL-24: NETWORK_ERROR, "Crossref returned HTTP 429 -- rerun later" (13:11 UTC).
- FAB_NODOI-15: NOT_FOUND_IN_CROSSREF (WARN) with no issue text: the article search was
  answered by all three indexes, but the Crossref journal-registry query returned no usable
  answer (code path `reg is None`), so the tool withheld judgement. Rerun by hand during the benchmark
  with v3.0.2 and v3.0.3: LIKELY_FABRICATED both times.
All three were flagged correctly in v3_run2; they are the only test-retest disagreements.
Known weakness (not changed in 3.0.3, to keep the code fixed between runs): an unanswered
registry query yields NOT_FOUND_IN_CROSSREF without a message; it should say that the
registry did not answer.

## Case study
Verdicts for all 11 references are identical to v3.0.2 (results_v3.0.2/case_study/).

See results_v3.0.2/, results_v3.0.1/ and results_v3.0/ for the earlier runs.
