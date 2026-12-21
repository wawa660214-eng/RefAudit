# Manual review of v3_run1 items (benchmark run 2026-12-05, 21:19-22:30 UTC)

Checked by hand against the live Crossref REST API on 2026-12-05.

## Invented or erroneous references accepted as real

None (0 of 190). No hand check was needed.

## Real references flagged (2 of 130)

### REAL_NODOI-44 -> JOURNAL_MISMATCH (false positive; cause: duplicate Crossref records after a journal rename)
Cited: Pastushenkov, Y. G. (2002). Magnetic domain structure and spin reorientation process.
Zeitschrift für Metallkunde, 93(10), 991-996. True DOI 10.3139/146.020991.
Crossref holds two records for the same article: 10.3139/146.020991 (container "Zeitschrift für
Metallkunde") and 10.1515/ijmr-2002-0172 (container "International Journal of Materials Research",
the journal's later name under De Gruyter). Neither record links to the other (empty `relation`).
The title search returned the De Gruyter duplicate first, so the checker reported a journal
mismatch although the citation is correct. Possible improvement (not applied, code unchanged between
runs): before raising JOURNAL_MISMATCH, look for another record with the same title, first author
and year whose container matches the cited journal, or treat known former journal titles as matches.

### REAL_NOISY-30 -> AUTHOR_MISMATCH (benchmark-construction artifact, not a checker error on a real citation)
The sampled Crossref record 10.2165/00128413-199710970-00038 (Inpharma Weekly, 1997) has a single
author whose family name is the placeholder "&NA;" (no real author). build_benchmark.py did not
filter such placeholder authors, so the "student-style" item was built with authors "&NA et al.".
The checker compared that string with the record's author and reported a mismatch. This item does not
represent a real citation; build_benchmark.py should drop records whose author names are
placeholders. The item was left in the frozen benchmark so the reported numbers stay as measured.

## Other notes

- Step 10 (Badalova & Mayr Zenodo dataset) was not done: zenodo.org is not reachable from the run
  environment (connection refused by the network policy).
- OpenAlex answered every query in all runs (sources run: 190 answered, 0 failed); Crossref failed
  once in the sources run. No OpenAlex API key was needed.
