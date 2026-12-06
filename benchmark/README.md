# Benchmark: accuracy, reliability and cost

This folder reproduces every number reported in the accompanying SoftwareX paper.

| file | role |
|---|---|
| `data/fabricated_llm.json` | 60 references invented by a large language model (30 with invented DOIs) |
| `build_benchmark.py` | draws a random sample of real articles from Crossref (`/works?sample=`), freezes it in `data/real_sample.json`, and builds the 320 labeled items in `data/benchmark.json` (seed 20261206) |
| `run_benchmark.py` | runs the checker on every item with an empty cache; one JSON line per item in `results/<run>.jsonl` (resumable) |
| `baseline/verify_references_v2.py` | the unchanged previous release (v2.0, Crossref only), used as a baseline |
| `analyze.py` | computes precision, recall, specificity, F1 (Wilson and bootstrap 95% CIs), per-condition rates, correction accuracy, test-retest agreement (Cohen's kappa), inter-source agreement (pairwise Cohen's and Fleiss' kappa), and run-time cost; writes `results/summary.json` and `results/summary.md` |
| `run_all.sh` | runs everything in order |

## Conditions

| condition | label | n | construction |
|---|---|---|---|
| REAL_DOI | real | 50 | real article cited exactly, with DOI |
| REAL_NODOI | real | 50 | real article, DOI omitted |
| REAL_NOISY | real | 30 | student-style citation: sentence-case title, "et al.", no volume/pages, DOI omitted in half |
| FAB_NODOI | fabricated | 30 | invented reference, no DOI |
| FAB_FAKEDOI | fabricated | 30 | invented reference with an invented DOI |
| HIJACKED_DOI | fabricated | 30 | invented reference carrying a real but unrelated DOI |
| CHIMERA_DOI | fabricated | 25 | real title and DOI with another article's authors |
| CHIMERA_NODOI | fabricated | 25 | as above without DOI |
| WRONG_JOURNAL | erroneous | 25 | real article attributed to another real journal |
| CORRUPT_DOI | erroneous | 25 | real article with a typo in the DOI suffix |

A reference counts as *flagged* when the checker assigns ERROR severity.

## Caveats

* The invented references were written by an LLM to resemble AI-drafted student citations. `analyze.py` lists any invented item the checker accepted as real; each must be inspected by hand, because an invented title can coincide with a real paper.
* The real sample is random over Crossref's journal-article records (1990 to 2025, English metadata). It is not a sample of what students cite.
* Results depend on the live state of Crossref, OpenAlex and PubMed at run time; the run dates are logged in `results/*.env.json`.
