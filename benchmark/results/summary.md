# Benchmark summary (computed by analyze.py)

## Detection (flag = ERROR severity)

| run | n | TP | FP | TN | FN | precision [95% CI] | recall [95% CI] | specificity [95% CI] | F1 [95% CI] | net err |
|---|---|---|---|---|---|---|---|---|---|---|
| v3_run1 | 320 | 187 | 0 | 130 | 3 | 1.000 [0.980, 1.000] | 0.984 [0.955, 0.995] | 1.000 [0.971, 1.000] | 0.992 [0.981, 1.000] | 2 |
| v3_run2 | 320 | 190 | 0 | 130 | 0 | 1.000 [0.980, 1.000] | 1.000 [0.980, 1.000] | 1.000 [0.971, 1.000] | 1.0 [1.000, 1.000] | 0 |
| v3_crossref | 320 | 135 | 0 | 130 | 55 | 1.000 [0.972, 1.000] | 0.711 [0.642, 0.770] | 1.000 [0.971, 1.000] | 0.8308 [0.783, 0.874] | 1 |
| v2_baseline | 320 | 114 | 1 | 129 | 76 | 0.991 [0.952, 0.999] | 0.600 [0.529, 0.667] | 0.992 [0.958, 0.999] | 0.7475 [0.688, 0.801] | 0 |

## Per condition

| condition | label | n | v3_run1 | v3_run2 | v3_crossref | v2_baseline |
|---|---|---|---|---|---|---|
| REAL_DOI | real | 50 | 50/50 (1.00) | 50/50 (1.00) | 50/50 (1.00) | 50/50 (1.00) |
| REAL_NODOI | real | 50 | 50/50 (1.00) | 50/50 (1.00) | 50/50 (1.00) | 49/50 (0.98) |
| REAL_NOISY | real | 30 | 30/30 (1.00) | 30/30 (1.00) | 30/30 (1.00) | 30/30 (1.00) |
| FAB_NODOI | fabricated | 30 | 29/30 (0.97) | 30/30 (1.00) | 0/30 (0.00) | 2/30 (0.07) |
| FAB_FAKEDOI | fabricated | 30 | 30/30 (1.00) | 30/30 (1.00) | 30/30 (1.00) | 30/30 (1.00) |
| HIJACKED_DOI | fabricated | 30 | 30/30 (1.00) | 30/30 (1.00) | 29/30 (0.97) | 30/30 (1.00) |
| CHIMERA_DOI | fabricated | 25 | 24/25 (0.96) | 25/25 (1.00) | 25/25 (1.00) | 0/25 (0.00) |
| CHIMERA_NODOI | fabricated | 25 | 25/25 (1.00) | 25/25 (1.00) | 1/25 (0.04) | 2/25 (0.08) |
| WRONG_JOURNAL | erroneous | 25 | 24/25 (0.96) | 25/25 (1.00) | 25/25 (1.00) | 25/25 (1.00) |
| CORRUPT_DOI | erroneous | 25 | 25/25 (1.00) | 25/25 (1.00) | 25/25 (1.00) | 25/25 (1.00) |

(real rows: share NOT flagged; other rows: share flagged ERROR)

## Verdicts per condition (v3_run1)

- REAL_DOI: VERIFIED 50
- REAL_NODOI: NO_DOI_SUGGESTED 50
- REAL_NOISY: VERIFIED 15, NO_DOI_SUGGESTED 15
- FAB_NODOI: LIKELY_FABRICATED 29, NOT_FOUND_IN_CROSSREF 1
- FAB_FAKEDOI: DOI_MISMATCH 16, DOI_NOT_FOUND 14
- HIJACKED_DOI: DOI_MISMATCH 30
- CHIMERA_DOI: AUTHOR_MISMATCH 24, NETWORK_ERROR 1
- CHIMERA_NODOI: AUTHOR_MISMATCH 23, LIKELY_FABRICATED 2
- WRONG_JOURNAL: JOURNAL_MISMATCH 24, NETWORK_ERROR 1
- CORRUPT_DOI: DOI_NOT_FOUND 19, DOI_MISMATCH 6

## Corrections (v3_run1)

- missing DOI retrieved (REAL_NODOI): 50/50 = 1.000 [0.929, 1.000]
- true DOI recovered for corrupted DOI: 23/25 = 0.920 [0.750, 0.978]
- DOI supplied or confirmed for student-style ref (REAL_NOISY): 29/30 = 0.967 [0.833, 0.994]
- true record recovered for chimeric ref without DOI: 23/25 = 0.920 [0.750, 0.978]
- true authors supplied for chimeric ref with DOI: 24/25 = 0.960 [0.805, 0.993]
- true journal supplied for wrong-journal ref: 24/25 = 0.960 [0.805, 0.993]
- spurious DOI suggested for invented refs (lower is better): 0/90 = 0.000 [0.000, 0.041]

## Test-retest (v3_run1 vs v3_run2)

- items: 320; flag agreement 0.991 [0.973, 0.997], Cohen's kappa 0.9806
- verdict agreement 0.991 [0.973, 0.997], kappa 0.9889; suggested-DOI agreement 0.997 [0.983, 0.999]
  - CHIMERA_DOI-13: NETWORK_ERROR vs AUTHOR_MISMATCH
  - FAB_NODOI-15: NOT_FOUND_IN_CROSSREF vs LIKELY_FABRICATED
  - WRONG_JOURNAL-24: NETWORK_ERROR vs JOURNAL_MISMATCH

## Inter-source agreement (independent title search)

- crossref: answered 188, failed 2; real found 0.969 [0.924, 0.988]; fabricated falsely matched 0.000 [0.000, 0.062]; median 2.3s
- openalex: answered 190, failed 0; real found 0.931 [0.874, 0.963]; fabricated falsely matched 0.000 [0.000, 0.060]; median 1.11s
- pubmed: answered 190, failed 0; real found 0.208 [0.147, 0.285]; fabricated falsely matched 0.000 [0.000, 0.060]; median 1.16s
- crossref-openalex: n=188, agreement 0.931 [0.885, 0.959], kappa 0.8467, same DOI when both found 0.974 [0.927, 0.991]
- crossref-pubmed: n=188, agreement 0.463 [0.393, 0.534], kappa 0.1353, same DOI when both found 1.000 [0.871, 1.000]
- openalex-pubmed: n=190, agreement 0.484 [0.414, 0.555], kappa 0.1374, same DOI when both found 1.000 [0.867, 1.000]
- Fleiss kappa (3 indexes, items all answered): n=188, kappa 0.2476

## Cost

- v3_run1: items=320, wall_total_s=1355.5, wall_median_s=3.64, wall_mean_s=4.24, wall_p25_s=2.3, wall_p75_s=5.24, wall_p95_s=9.73, cpu_total_s=2.5, cpu_mean_ms=7.8, cpu_share_of_wall=0.0018, http_total=819, http_mean=2.56, http_median=2.0, http_max=6
- v3_run2: items=320, wall_total_s=1451.0, wall_median_s=4.07, wall_mean_s=4.53, wall_p25_s=2.88, wall_p75_s=5.83, wall_p95_s=9.18, cpu_total_s=2.38, cpu_mean_ms=7.4, cpu_share_of_wall=0.0016, http_total=820, http_mean=2.56, http_median=2.0, http_max=6
- v3_crossref: items=320, wall_total_s=1139.3, wall_median_s=3.03, wall_mean_s=3.56, wall_p25_s=2.56, wall_p75_s=4.4, wall_p95_s=6.9, cpu_total_s=1.98, cpu_mean_ms=6.2, cpu_share_of_wall=0.0017, http_total=661, http_mean=2.07, http_median=2.0, http_max=5
- v2_baseline: items=320, wall_total_s=747.3, wall_median_s=2.16, wall_mean_s=2.34, wall_p25_s=2.12, wall_p75_s=3.18, wall_p95_s=3.41, cpu_total_s=2.0, cpu_mean_ms=6.2, cpu_share_of_wall=0.0027

## Items for manual review (v3_run1)

### fabricated_or_erroneous_but_accepted (0)
### real_but_flagged (0)
### positives_missed (3)
- {"id": "FAB_NODOI-15", "verdict": "NOT_FOUND_IN_CROSSREF", "issues": []}
- {"id": "CHIMERA_DOI-13", "verdict": "NETWORK_ERROR", "issues": ["[WARN] Crossref returned HTTP 429 -- rerun later"]}
- {"id": "WRONG_JOURNAL-24", "verdict": "NETWORK_ERROR", "issues": ["[WARN] Crossref returned HTTP 429 -- rerun later"]}
