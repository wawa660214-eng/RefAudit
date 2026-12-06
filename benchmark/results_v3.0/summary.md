# Benchmark summary (computed by analyze.py)

## Detection (flag = ERROR severity)

| run | n | TP | FP | TN | FN | precision [95% CI] | recall [95% CI] | specificity [95% CI] | F1 [95% CI] | net err |
|---|---|---|---|---|---|---|---|---|---|---|
| v3_run1 | 320 | 190 | 2 | 128 | 0 | 0.990 [0.963, 0.997] | 1.000 [0.980, 1.000] | 0.985 [0.946, 0.996] | 0.9948 [0.987, 1.000] | 0 |
| v3_run2 | 320 | 190 | 2 | 128 | 0 | 0.990 [0.963, 0.997] | 1.000 [0.980, 1.000] | 0.985 [0.946, 0.996] | 0.9948 [0.987, 1.000] | 0 |
| v3_crossref | 320 | 140 | 2 | 128 | 50 | 0.986 [0.950, 0.996] | 0.737 [0.670, 0.794] | 0.985 [0.946, 0.996] | 0.8434 [0.797, 0.883] | 1 |
| v2_baseline | 320 | 114 | 1 | 129 | 76 | 0.991 [0.952, 0.999] | 0.600 [0.529, 0.667] | 0.992 [0.958, 0.999] | 0.7475 [0.688, 0.801] | 0 |

## Per condition

| condition | label | n | v3_run1 | v3_run2 | v3_crossref | v2_baseline |
|---|---|---|---|---|---|---|
| REAL_DOI | real | 50 | 50/50 (1.00) | 50/50 (1.00) | 50/50 (1.00) | 50/50 (1.00) |
| REAL_NODOI | real | 50 | 49/50 (0.98) | 49/50 (0.98) | 49/50 (0.98) | 49/50 (0.98) |
| REAL_NOISY | real | 30 | 29/30 (0.97) | 29/30 (0.97) | 29/30 (0.97) | 30/30 (1.00) |
| FAB_NODOI | fabricated | 30 | 30/30 (1.00) | 30/30 (1.00) | 2/30 (0.07) | 2/30 (0.07) |
| FAB_FAKEDOI | fabricated | 30 | 30/30 (1.00) | 30/30 (1.00) | 30/30 (1.00) | 30/30 (1.00) |
| HIJACKED_DOI | fabricated | 30 | 30/30 (1.00) | 30/30 (1.00) | 30/30 (1.00) | 30/30 (1.00) |
| CHIMERA_DOI | fabricated | 25 | 25/25 (1.00) | 25/25 (1.00) | 25/25 (1.00) | 0/25 (0.00) |
| CHIMERA_NODOI | fabricated | 25 | 25/25 (1.00) | 25/25 (1.00) | 3/25 (0.12) | 2/25 (0.08) |
| WRONG_JOURNAL | erroneous | 25 | 25/25 (1.00) | 25/25 (1.00) | 25/25 (1.00) | 25/25 (1.00) |
| CORRUPT_DOI | erroneous | 25 | 25/25 (1.00) | 25/25 (1.00) | 25/25 (1.00) | 25/25 (1.00) |

(real rows: share NOT flagged; other rows: share flagged ERROR)

## Verdicts per condition (v3_run1)

- REAL_DOI: VERIFIED 50
- REAL_NODOI: NO_DOI_SUGGESTED 49, JOURNAL_MISMATCH 1
- REAL_NOISY: VERIFIED 15, NO_DOI_SUGGESTED 14, AUTHOR_MISMATCH 1
- FAB_NODOI: LIKELY_FABRICATED 28, NOT_FOUND_ANYWHERE 2
- FAB_FAKEDOI: DOI_MISMATCH 16, DOI_NOT_FOUND 14
- HIJACKED_DOI: DOI_MISMATCH 30
- CHIMERA_DOI: AUTHOR_MISMATCH 25
- CHIMERA_NODOI: AUTHOR_MISMATCH 23, LIKELY_FABRICATED 2
- WRONG_JOURNAL: JOURNAL_MISMATCH 25
- CORRUPT_DOI: DOI_NOT_FOUND 19, DOI_MISMATCH 6

## Corrections (v3_run1)

- missing DOI retrieved (REAL_NODOI): 49/50 = 0.980 [0.895, 0.997]
- true DOI recovered for corrupted DOI: 23/25 = 0.920 [0.750, 0.978]
- DOI supplied or confirmed for student-style ref (REAL_NOISY): 29/30 = 0.967 [0.833, 0.994]
- true record recovered for chimeric ref without DOI: 23/25 = 0.920 [0.750, 0.978]
- true authors supplied for chimeric ref with DOI: 25/25 = 1.000 [0.867, 1.000]
- true journal supplied for wrong-journal ref: 25/25 = 1.000 [0.867, 1.000]
- spurious DOI suggested for invented refs (lower is better): 0/90 = 0.000 [0.000, 0.041]

## Test-retest (v3_run1 vs v3_run2)

- items: 320; flag agreement 1.000 [0.988, 1.000], Cohen's kappa 1.0
- verdict agreement 1.000 [0.988, 1.000], kappa 1.0; suggested-DOI agreement 1.000 [0.988, 1.000]

## Inter-source agreement (independent title search)

- crossref: answered 189, failed 1; real found 0.962 [0.913, 0.984]; fabricated falsely matched 0.000 [0.000, 0.061]; median 1.13s
- openalex: answered 190, failed 0; real found 0.923 [0.864, 0.958]; fabricated falsely matched 0.000 [0.000, 0.060]; median 1.11s
- pubmed: answered 190, failed 0; real found 0.208 [0.147, 0.285]; fabricated falsely matched 0.000 [0.000, 0.060]; median 1.16s
- crossref-openalex: n=189, agreement 0.931 [0.886, 0.959], kappa 0.8493, same DOI when both found 0.966 [0.915, 0.987]
- crossref-pubmed: n=189, agreement 0.471 [0.401, 0.542], kappa 0.14, same DOI when both found 1.000 [0.871, 1.000]
- openalex-pubmed: n=190, agreement 0.489 [0.419, 0.560], kappa 0.1408, same DOI when both found 1.000 [0.867, 1.000]
- Fleiss kappa (3 indexes, items all answered): n=189, kappa 0.258

## Cost

- v3_run1: items=320, wall_total_s=1020.2, wall_median_s=3.04, wall_mean_s=3.19, wall_p25_s=2.13, wall_p75_s=4.4, wall_p95_s=6.38, cpu_total_s=2.49, cpu_mean_ms=7.8, cpu_share_of_wall=0.0024, http_total=811, http_mean=2.53, http_median=2.0, http_max=5
- v3_run2: items=320, wall_total_s=942.9, wall_median_s=2.18, wall_mean_s=2.95, wall_p25_s=2.12, wall_p75_s=4.17, wall_p95_s=5.53, cpu_total_s=2.5, cpu_mean_ms=7.8, cpu_share_of_wall=0.0026, http_total=811, http_mean=2.53, http_median=2.0, http_max=5
- v3_crossref: items=320, wall_total_s=752.6, wall_median_s=2.15, wall_mean_s=2.35, wall_p25_s=2.11, wall_p75_s=3.19, wall_p95_s=3.62, cpu_total_s=2.0, cpu_mean_ms=6.2, cpu_share_of_wall=0.0027, http_total=650, http_mean=2.03, http_median=2.0, http_max=3
- v2_baseline: items=320, wall_total_s=747.3, wall_median_s=2.16, wall_mean_s=2.34, wall_p25_s=2.12, wall_p75_s=3.18, wall_p95_s=3.41, cpu_total_s=2.0, cpu_mean_ms=6.2, cpu_share_of_wall=0.0027

## Items for manual review (v3_run1)

### fabricated_or_erroneous_but_accepted (0)
### real_but_flagged (2)
- {"id": "REAL_NODOI-44", "verdict": "JOURNAL_MISMATCH", "issues": ["[ERROR] found the paper (10.1515/ijmr-2002-0172) but in journal 'International Journal of Materials Research', not the cited 'Zeitschrift für Metallkunde'"], "cited_title": "Magnetic domain structure and spin reorientation process", "doi": "10.3139/146.020991"}
- {"id": "REAL_NOISY-30", "verdict": "AUTHOR_MISMATCH", "issues": ["[ERROR] AUTHOR_MISMATCH: a work with this title exists (10.2165/00128413-199710970-00038) but none of the cited authors wrote it (actual: &NA;)"], "cited_title": "Benefits of finasteride in benign prostatic hypertrophy", "doi": "10.2165/00128413-199710970-00038"}
### positives_missed (0)
