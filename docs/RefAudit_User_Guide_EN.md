# RefAudit User Guide (v3.0.3)

*For instructors, editors and editorial offices. No programming experience needed.*

## 1. What RefAudit does, and what it does not do

RefAudit reads a reference list and checks every entry against public scholarly databases: Crossref, OpenAlex, PubMed, the DOI system (doi.org) and DataCite. For each reference it reports one of these outcomes:

- **Real and correct.** The entry matches a real publication.
- **Real but mis-cited.** The work exists, but the DOI, authors, journal or year are wrong. RefAudit gives the correct details, taken from the database record.
- **Probably fabricated.** No such work could be found, even though at least two databases answered the search.
- **Retracted.** The work exists but has been retracted or withdrawn.
- **Cannot be decided automatically.** For example a book, a web page, or a database that could not be reached. You check these by hand.

It then writes a **corrected reference list**. Entries confirmed as real are rewritten from the database record. Entries that could not be confirmed are **not** "fixed" with a guess: they are listed separately for removal, replacement or manual checking.

**What it cannot do:**

- It checks that a cited work **exists and is described correctly**. It does **not** check whether the work actually supports the sentence that cites it.
- Books, book chapters, reports, theses, web pages and non-English or regional journals are covered unevenly by the databases. Such entries may come back as "verify by hand". An article in a journal that Crossref does not list can be reported as `NOT_FOUND_ANYWHERE` even when it is real (see Section 6).
- It flags and suggests corrections; **a person must confirm** every flagged item before acting on it, and especially before telling a student or author that a reference is fabricated.

## 2. Installation (once, about 10 minutes)

1. **Install Python** (version 3.9 or later) from https://www.python.org/downloads/. On Windows, tick **"Add Python to PATH"** during installation.
2. **Unzip** `RefAudit_v3.0.3_code.zip` into a folder, for example `Documents\RefAudit`. (Once the project is on GitHub you can download it from there instead.)
3. **Open a terminal in that folder.**
   - Windows: open the folder in File Explorer, click the address bar, type `cmd` and press Enter.
   - Mac: right-click the folder and choose **New Terminal at Folder**.
4. **Install the one required package:**
   - Windows: `py -m pip install requests`
   - Mac/Linux: `python3 -m pip install requests`
5. **Run the self-test** (no internet needed). It should end with "128/128 checks passed".
   - Windows: `py tests\test_verifier.py`
   - Mac/Linux: `python3 tests/test_verifier.py`

In the commands below, Windows users type `py` where the examples say `python3`, and use `\` instead of `/` in paths.

## 3. Preparing the input

RefAudit accepts any of the following:

| You have | What to give RefAudit |
|---|---|
| A Word manuscript (.docx) | The .docx file itself. RefAudit finds the References section automatically. |
| A reference list copied from a paper | A plain-text file (.txt), one reference per paragraph. APA, Harvard, Vancouver or numbered styles all work. |
| A reference manager export | A BibTeX (.bib) or RIS (.ris) file. |

Tips:

- Save text files as UTF-8 (Notepad: *Save as > Encoding: UTF-8*).
- Keep each reference as one paragraph; a blank line between references is safest.
- Include DOIs when the author gave them. RefAudit checks a DOI and the title separately, which is how it catches borrowed or invented DOIs.

## 4. Running a check

The basic command for one file is:

```
python3 src/verify_references.py paper.docx --csv report.csv --apa references_corrected.md --fix refs_corrected.json
```

- Expect roughly 2 to 3 seconds per reference, because RefAudit deliberately pauses between queries to respect the free public services. A 50-reference paper takes about 2 to 3 minutes.
- Results are cached, so if you run the same file again it finishes almost instantly.
- **Optional:** `--mailto your@address` sends Crossref a contact address so that it routes your queries to its faster "polite" pool. This is your choice; it works without one.
- `--manuscript paper.docx` additionally lists numbered citations that have no entry and entries that are never cited.
- `--offline` runs only the quick checks that need no internet: DOI format, placeholder DOIs, duplicates and entries too sparse to verify.

## 5. Reading the results

The screen shows one line per reference: `[ ok ]`, `[WARN]` or `[FAIL]`. After that come a summary and a list of the entries that need fixing.

Three files are written:

1. **`report.csv`** opens in Excel. Each row is one reference. The columns to read first are:
   - `verdict`
   - `severity` (OK / WARN / ERROR)
   - `issues`, which explains what was found and why
   - `suggested_doi`
   - `corrected_apa`, the corrected citation
   - `sources_answered`, the databases that actually answered
   - `closest_match`, the nearest real title. This is a hint only, not a correction.
2. **`references_corrected.md`** is a clean APA 7 list of all confirmed works, followed by "Entries that could NOT be confirmed".
3. **`refs_corrected.json`** contains the author's own entries with the database values filled in. Every change is noted, and unconfirmed entries are marked `REMOVE_OR_REPLACE`.

### What the main verdicts mean and what to do

| Verdict | Meaning | Suggested action |
|---|---|---|
| `VERIFIED` | Matches a real record | None |
| `VERIFIED_WARN`, `NO_DOI_SUGGESTED` | Real; minor issue or missing DOI (DOI supplied) | Accept the correction |
| `LIKELY_FABRICATED` | The journal exists, but no answering database (at least 2) has this article | Ask the author for the source (PDF or link) |
| `NOT_FOUND_ANYWHERE` | Article not found, and the journal is not in the Crossref list | Check by hand. It is often fabricated, but regional or non-English journals can also end up here |
| `DOI_NOT_FOUND` | The DOI does not exist (invented) | Use the suggested real DOI if one is given; otherwise treat the reference as unconfirmed |
| `DOI_MISMATCH` | The DOI belongs to a different paper | Ask the author which work was meant |
| `AUTHOR_MISMATCH` | Real title, but the cited authors did not write it (a "chimera") | Correct the authors, after confirming this is the work the author meant |
| `JOURNAL_MISMATCH` | Real paper, wrong journal | Accept the correction |
| `RETRACTED` | The work has been retracted | Ask the author to justify citing it or to remove it |
| `UNVERIFIABLE_TYPE`, `NOT_FOUND_IN_CROSSREF`, `PARTIAL_MATCH` | Could not be decided automatically | Check by hand |
| `NETWORK_ERROR` | A database could not be reached | Run again later. This is never treated as evidence of fabrication |

**Important:** when RefAudit corrects a mis-cited reference, it replaces the entry with the real work it found. A person should confirm that this is the work the author actually meant to cite.

## 6. Using RefAudit in an editorial office

**A suggested routine:**

1. **Intake.** Put each new submission's .docx in a folder, for example `incoming`.
2. **Batch check.** Run all files at once and write the reports to a `reports` folder. Each command below is a single line.
   - Windows (Command Prompt):
     `for %f in (incoming\*.docx) do py src\verify_references.py "%f" --csv "reports\%~nf.csv" --apa "reports\%~nf_refs.md"`
   - Mac/Linux:
     `for f in incoming/*.docx; do n=$(basename "$f" .docx); python3 src/verify_references.py "$f" --csv "reports/$n.csv" --apa "reports/${n}_refs.md"; done`
3. **Triage.** Open each `report.csv` and sort by `severity`. OK rows need nothing. WARN rows get a quick look. ERROR rows go to step 4.
4. **Human review of every ERROR.** Open the evidence in the `issues` column. If you like, search the title yourself in Google Scholar or the publisher's site. Note the outcome.
5. **Return to the author.** Send the confirmed problems and the corrected list (`*_refs.md`), and ask the author to supply sources for anything that could not be confirmed. Phrase it as a request for verification, not an accusation.
6. **Re-check the revision.** Run RefAudit on the revised manuscript before acceptance.

**Good practice:**

- Treat RefAudit's ERROR as **a strong reason to ask**, not as proof of misconduct.
- Keep the CSV with the manuscript record, so that each decision can be traced.
- For large volumes, set free API keys as environment variables: `OPENALEX_API_KEY` (from openalex.org) and `NCBI_API_KEY` (from your NCBI account). RefAudit works without them, at lower daily quotas.
- Non-English references, books and grey literature will need more manual checking.

## 7. How accurate is it?

These figures were measured on a test set of 320 references distributed with the software: 130 real articles drawn at random from Crossref, and 190 invented or erroneous references.

- On the final run (version 3.0.3), RefAudit flagged **0 of the 130 real references** and **caught 187 of the 190** invented or erroneous ones. The other 3 were left undecided because Crossref was busy at that moment (it answered "too many requests"); a second run caught all 190.
- The first run, before two faults were fixed, wrongly flagged 2 of the 130 real references. Because those fixes were made after seeing this test set, the more cautious figures are precision 0.990 and specificity 0.985, and lower confidence bounds of about 0.97 to 0.98.
- Two runs about one hour apart agreed on 317 of the 320 references; the 3 differences are the ones left undecided above.
- Searching Crossref alone would have caught only 135 of the 190 problems. This is why RefAudit consults several databases.

These results apply to English-language journal articles similar to the test set. Other kinds of sources, disciplines or languages have not been measured. Always keep the human review step.

## 8. Getting help

- `python3 src/verify_references.py --help` lists every option.
- The `README.md` in the program folder gives the technical details.
- If many results show `NETWORK_ERROR`, the databases were busy or unreachable. Wait and run again; nothing is lost thanks to the cache.
