# RefAudit

**Find and fix fabricated ("hallucinated") and erroneous references in scholarly manuscripts.**

RefAudit checks every entry of a reference list against the public scholarly
registries (Crossref, OpenAlex, PubMed, the doi.org handle system and DataCite),
tells you which entries do not exist, which are real but mis-cited, and which are
retracted, and writes a corrected reference list built from the registry records.
It needs no large language model and no paid service; every verdict comes with the
evidence that produced it.

It was written for instructors, editors and authors who receive manuscripts drafted
with generative AI, where a single paper may contain references that look perfect and
point to nothing.

## What it detects

| verdict | meaning | severity |
|---|---|---|
| `VERIFIED` | title, authors, year and journal agree with the registry | OK |
| `VERIFIED_WARN` | agrees, with minor issues (abbreviation, year off by one, missing field) | WARN |
| `NO_DOI_SUGGESTED` | real work found by search; the DOI to add is given | WARN |
| `VERIFIED_NO_DOI` | real work found in OpenAlex/PubMed, which records no DOI | WARN |
| `LIKELY_FABRICATED` | the journal exists but no index that answered (at least two of Crossref, OpenAlex, PubMed) holds an article with this title | ERROR |
| `NOT_FOUND_ANYWHERE` | article not found and the journal name is not in the Crossref journal registry | ERROR |
| `DOI_NOT_FOUND` | the DOI does not exist anywhere in the DOI system (invented DOI); the real DOI is suggested when the work exists | ERROR |
| `DOI_MISMATCH` | the DOI belongs to a different paper (borrowed or mistyped DOI) | ERROR |
| `AUTHOR_MISMATCH` | the title (and DOI) are real but none of the cited authors wrote it: a chimeric citation | ERROR |
| `JOURNAL_MISMATCH` | the paper is real but was not published in the cited journal | ERROR |
| `RETRACTED` | the work has been retracted or withdrawn (Crossref, incl. Retraction Watch data) | ERROR |
| `GHOST`, `BAD_DOI_SYNTAX` | entry too sparse to verify; malformed DOI | ERROR |
| `NOT_FOUND_IN_CROSSREF`, `UNVERIFIABLE_TYPE`, `PARTIAL_MATCH`, `DOI_NOT_IN_CROSSREF` | could not be decided automatically; check by hand | WARN |
| `NETWORK_ERROR` | the services could not be reached; rerun later | WARN |

A failed or rate-limited index is never counted as evidence that a work does not
exist: `LIKELY_FABRICATED` requires that at least two indexes actually answered.

## Installation

Python 3.9 or later.

```bash
git clone https://github.com/wawa660214-eng/RefAudit.git refaudit && cd refaudit
pip install -r requirements.txt        # only `requests` is needed for reference checking
python tests/test_verifier.py          # offline self-test: 128 checks, no network needed
python tests/test_run_audit.py         # offline self-test of the manuscript audit: 25 checks
```

## Quick start

```bash
# a pasted reference list (APA, Harvard, Vancouver or numbered), BibTeX, RIS, JSON or a .docx manuscript
python src/verify_references.py references.txt --mailto you@university.edu \
       --csv report.csv --fix refs_corrected.json --apa references_corrected.md
```

* `report.csv`: one row per reference, with the verdict, the evidence, the indexes
  consulted, the DOI to use and the corrected APA 7 citation.
* `refs_corrected.json`: your entries with every bibliographic field replaced by the
  registry value wherever a real record was confirmed; every change is listed in
  `_fix_note`. Entries that could not be confirmed are marked `REMOVE_OR_REPLACE`;
  nothing is invented to fill them.
* `references_corrected.md`: a clean APA 7 list of the confirmed works, followed by the
  list of entries that must be removed, replaced or checked by hand.

Other options: `--offline` (syntax, placeholder DOIs, duplicates and ghosts, no network),
`--sources crossref,openalex,pubmed` (order and choice of indexes), `--manuscript paper.docx`
(numbered citations without an entry, and entries never cited), `--only 3,7` and `--limit N`,
`--cache` (responses are cached so a rerun costs nothing).

Set `OPENALEX_API_KEY` (free) and `NCBI_API_KEY` (free) as environment variables for
larger jobs; both services work without keys at lower quotas.

### Full manuscript audit

```bash
python src/run_audit.py paper.docx --mailto you@university.edu --out audit_out
```

`run_audit.py` extracts the reference list from the .docx, runs the reference check,
compares year, volume, issue, pages and first author field by field, matches in-text
citations to entries (author-date and numeric styles), checks quoted text and numbers
against open-access full texts, and audits figures, tables, image metadata, prose and
file hygiene. It writes `audit_report.xlsx`, `audit_findings.csv`, `report_online.csv`,
`refs_corrected.json` and `references_corrected_APA7.md`.

## Repository layout

```
src/verify_references.py   core checker: loading, matching, verdict logic, outputs, CLI
src/sources.py             OpenAlex and PubMed adapters (uniform metadata, ok/error status)
src/refinput.py            input loaders: JSON, BibTeX, RIS, plain text, .docx
src/run_audit.py           full .docx manuscript audit built on the checker
src/check_clean.py         document hygiene (hidden text, tracked changes, metadata)
src/make_apa7.py           render a refs JSON as an APA 7 list
tests/                     offline self-tests with canned API responses
benchmark/                 labeled benchmark and analysis scripts used in the paper
examples/sample_refs.json  eight deliberately problematic references
```

## Network use

| host | purpose |
|---|---|
| api.crossref.org | DOI records, bibliographic search, journal registry, retractions |
| doi.org | whether a DOI exists at all |
| api.openalex.org | second index (all disciplines) |
| eutils.ncbi.nlm.nih.gov | third index (biomedicine) |
| api.datacite.org | dataset and preprint DOIs |

Pass a real e-mail address with `--mailto` so that Crossref routes you to its polite pool.

## Limitations

RefAudit verifies that a cited work exists and is described correctly. It does not
judge whether the work supports the sentence that cites it (run_audit's quote and
number checks cover only a part of that). Books, chapters, reports, theses and web
pages are covered unevenly by the indexes and are reported as `UNVERIFIABLE_TYPE`
rather than as fabricated. Every ERROR is a strong signal, not a verdict on a
student: confirm it before acting on it.

## Citation

If you use RefAudit, please cite the software paper (under review at SoftwareX) and
the archived release:

Fang W-T. RefAudit: Multi-source detection and correction of fabricated references in
AI-assisted manuscripts. SoftwareX (under review).
Software: Fang W-T. RefAudit v3.0.3 [software]. Zenodo; 2026.
https://doi.org/10.5281/zenodo.24907158

Source code: https://github.com/wawa660214-eng/RefAudit

## License

MIT (see `LICENSE.txt`). Copyright (c) 2026 Wei-Ta Fang.
