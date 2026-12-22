# RefAudit

**Find and fix fabricated ("hallucinated") and erroneous references in scholarly manuscripts.**

RefAudit checks every entry of a reference list against the public scholarly
registries (Crossref, OpenAlex, PubMed, the doi.org handle system, DataCite and, as a last check, OpenReview),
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
| `VERIFIED_WARN` | the work was found, but something differs or is missing: volume, pages, title wording, authors, year off by more than one, loose journal match, or a preprint record that cannot confirm the cited venue | WARN |
| `VERIFIED_DATACITE` | the DOI is registered at DataCite (dataset, preprint), not Crossref | WARN |
| `NO_DOI_SUGGESTED` | real work found by search; the DOI to add is given | WARN |
| `VERIFIED_NO_DOI` | real work found in OpenAlex, PubMed or OpenReview, which record no DOI | WARN |
| `LIKELY_FABRICATED` | the journal exists, Crossref **and** OpenAlex both answered, and no index holds an article with this title | ERROR |
| `NOT_FOUND_ANYWHERE` | as above, and the journal name is not in the Crossref journal registry | ERROR |
| `DOI_NOT_FOUND` | the DOI does not exist anywhere in the DOI system (invented DOI); the real DOI is suggested when the work exists | ERROR |
| `DOI_MISMATCH` | the DOI belongs to a different paper (borrowed or mistyped DOI) | ERROR |
| `AUTHOR_MISMATCH` | the title (and DOI) are real but none of the cited authors wrote it: a chimeric citation | ERROR |
| `JOURNAL_MISMATCH` | the paper is real but was not published in the cited journal | ERROR |
| `RETRACTED` | the work has been retracted or withdrawn (Crossref, incl. Retraction Watch data) | ERROR |
| `IMPLAUSIBLE_YEAR` | the cited year lies in the future | ERROR |
| `PLACEHOLDER_AUTHORS` | the author field holds template text such as "Firstname Lastname" or "Jane Doe" | ERROR |
| `GHOST`, `BAD_DOI_SYNTAX` | empty entry; malformed DOI | ERROR |
| `UNPARSED` | author, title and source of a printed entry could not be separated and its text matched no record; check by hand | WARN |
| `UNVERIFIABLE_TYPE` | not found, but the indexes cover such works unevenly: books, reports, web pages, entries without a journal, and works in a journal that Crossref does not register, when they are not in English, appeared before 1980, or name the journal only by an abbreviation; check by hand | WARN |
| `PARTIAL_MATCH` | a record resembles the entry but cannot settle it, for example a title in another language or the volume that contains the chapter; compare by hand | WARN |
| `NOT_FOUND_IN_CROSSREF`, `DOI_NOT_IN_CROSSREF` | could not be decided automatically; check by hand | WARN |
| `LOOKUP_INCOMPLETE` | nothing found so far, but Crossref, OpenAlex or the journal registry did not answer: undecided because unavailable | WARN |
| `NETWORK_ERROR` | the service needed for this reference could not be reached; rerun later | WARN |

A failed or rate-limited index is never counted as evidence that a work does not
exist. `LIKELY_FABRICATED` and `NOT_FOUND_ANYWHERE` require a completed search: Crossref
and OpenAlex must both have answered. PubMed can confirm a work, but its silence is not
evidence, because it covers only biomedicine. When the cited journal or conference is not
registered with Crossref, OpenReview is asked before the work is reported as not found: it
holds the papers of ICLR, ICML, NeurIPS and similar meetings, many of which carry no DOI. References left undecided by a failed
service are checked again at the end of the run (`--recheck N`, default 1).

## Installation

Python 3.9 or later.

```bash
git clone https://github.com/wawa660214-eng/RefAudit.git refaudit && cd refaudit
pip install -r requirements.txt
python tests/test_verifier.py          # offline self-test: 270 checks, no network needed
python tests/test_run_audit.py         # offline self-test of the manuscript audit: 25 checks
```

`requests` is enough for .txt, .bib, .ris and .json input. **`python-docx` is required as soon as
the input is a .docx file.** The remaining packages serve only the full manuscript audit.

## Quick start

```bash
# a pasted reference list (APA, Harvard, Vancouver or numbered), BibTeX, RIS, JSON or a .docx manuscript
python src/verify_references.py references.txt --mailto you@university.edu \
       --csv report.csv --fix refs_corrected.json --apa references_corrected.md
```

* `report.csv`: one row per reference, with the verdict, the evidence, the indexes
  consulted, the DOI to use and the corrected APA 7 citation.
* `refs_corrected.json`: your entries with every bibliographic field replaced by the
  registry value wherever a real record was confirmed. `_original` keeps your value of every
  changed field, `_source_record` names the index and DOI the new values came from,
  `_alternative_records` lists other records that match, and `_fix_note` sums up the change. Entries that could not be confirmed are marked `REMOVE_OR_REPLACE`;
  nothing is invented to fill them.
* `references_corrected.md`: a clean APA 7 list of the confirmed works, followed by the
  list of entries that must be removed, replaced or checked by hand.

Other options: `--offline` (syntax, placeholder DOIs, duplicates and ghosts, no network),
`--sources crossref,openalex,pubmed` (order and choice of indexes), `--manuscript paper.docx`
(numbered citations without an entry, and entries never cited), `--only 3,7` and `--limit N`,
`--recheck N` (repeat undecided references).

**Cache.** Answers are stored in `.refcheck_cache.json` next to the input file, so a rerun costs
nothing. Entries older than 7 days are fetched again (`--cache-days N`); failed requests are
never stored. `--no-cache` neither reads nor writes the file; to clear it, delete it. Use
`--no-cache` when you recheck a revised manuscript and want the registries' current state.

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
src/sources.py             search adapters for Crossref, OpenAlex, PubMed and OpenReview (uniform metadata, ok/error status)
src/refinput.py            input loaders: JSON, BibTeX, RIS, plain text, .docx
src/run_audit.py           full .docx manuscript audit built on the checker
src/check_clean.py         document hygiene (hidden text, tracked changes, metadata)
src/make_apa7.py           render a refs JSON as an APA 7 list
tests/                     offline self-tests with canned API responses
benchmark/                 development benchmark (320 items) and its analysis scripts
benchmark/heldout/         held-out evaluation, recorded registry answers, offline replay
benchmark/comparators/     three other checkers on the same references: scripts, raw output, scores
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

**What is sent.** For each reference: the DOI; the title (up to 250 characters) with the first
author's family name; and the journal name. For a printed entry that cannot be parsed or found,
the first 250 characters of the entry are sent to Crossref. Nothing else in your file leaves the
computer, and no file is uploaded. (`run_audit.py` also requests open-access full texts of the
cited works by DOI.) **What is kept.** The cache holds the query URLs and the public records
returned, on your computer only.

Pass a real e-mail address with `--mailto` so that Crossref routes you to its polite pool.

## Use from Python, and new indexes

```python
import sys; sys.path.insert(0, "src")
import verify_references as vr, refinput

for ref in refinput.load_any("references.bib"):
    r = vr.check_reference(ref)
    print(r["id"], r["verdict"], r["lookup"], r["suggested_doi"])
```

An adapter for another open index is one function, `search(title, first_author, rows)`, that returns
`("ok" or "error", [records])`, each record holding the keys `title`, `container`, `containers`,
`year`, `families`, `authors_full`, `doi`, `type`, `volume`, `issue`, `page` and `source`. Register it in `sources.SEARCHERS`
and name it in `--sources`. A new index can confirm works at once; it counts toward an
accusation only if it is added to `SCHOLARLY_GENERAL`.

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
Software: Fang W-T. RefAudit v3.3.0 [software]. Zenodo; 2026.
https://doi.org/10.5281/zenodo.24907157  (always leads to the newest version)

Source code: https://github.com/wawa660214-eng/RefAudit

## License

MIT (see `LICENSE.txt`). Copyright (c) 2026 Wei-Ta Fang.
