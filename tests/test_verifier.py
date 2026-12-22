#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_verifier.py -- offline self-test ("calibrate the ruler first") for verify_references.py

Runs entirely WITHOUT network: every Crossref / doi.org / DataCite response is a
canned fixture, so this proves the verdict logic itself is sound before you point
it at your real reference list.

    python test_verifier.py --offline      # (offline is the default; flag accepted)
    python test_verifier.py --live         # optional: adds 2 real Crossref calls
                                           #           (skipped gracefully if no network)

Exit code 0 = all tests pass, 1 = something failed.
"""

import json
import os
import sys
import tempfile
from urllib.parse import unquote

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import verify_references as vr  # noqa: E402

PASS, FAIL = 0, 0
FAILURES = []


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
    else:
        FAIL += 1
        FAILURES.append("%s  %s" % (name, detail))
        print("  FAIL: %s  %s" % (name, detail))


# ==========================================================================
# 1. pure functions (DOI normalisation, similarity, parsing)
# ==========================================================================
def test_pure():
    nd = vr.norm_doi
    check("norm_doi url", nd("https://doi.org/10.1038/NATURE12373.") == "10.1038/nature12373")
    check("norm_doi dx", nd("http://dx.doi.org/10.1063/1.4907757") == "10.1063/1.4907757")
    check("norm_doi doi:", nd("DOI: 10.1103/PhysRevLett.116.061102") == "10.1103/physrevlett.116.061102")
    check("norm_doi trailing", nd("10.1016/j.ymssp.2020.107077),") == "10.1016/j.ymssp.2020.107077")
    check("norm_doi pct", nd("10.1016%2Fj.jsv.2019.114915") == "10.1016/j.jsv.2019.114915")

    check("doi_re ok", bool(vr.DOI_RE.match("10.1103/physrevlett.116.061102")))
    check("doi_re bad1", not vr.DOI_RE.match("11.1103/x"))
    check("doi_re bad2", not vr.DOI_RE.match("10.11/x"))
    check("doi_re bad3", not vr.DOI_RE.match("not-a-doi"))

    check("suspect placeholder0000", any("placeholder" in r for r in vr.doi_suspicion("10.0000/abc123")))
    check("suspect xxxx", len(vr.doi_suspicion("10.1234/xxxx")) >= 1)
    check("suspect 12345", len(vr.doi_suspicion("10.5555/12345")) >= 1)
    check("clean real doi", vr.doi_suspicion("10.1103/physrevlett.116.061102") == [])

    hint = vr.prefix_hint_conflict("Nature Photonics", "10.1155/2021/882")
    check("prefix hint nature-vs-hindawi", hint is not None and "Nature" in hint)
    check("prefix hint ok", vr.prefix_hint_conflict("Nature Photonics", "10.1038/nphoton.2013.30") is None)
    check("prefix hint ieee", vr.prefix_hint_conflict("IEEE Sensors Journal", "10.3390/s21041243") is not None)
    check("prefix hint neutral", vr.prefix_hint_conflict("Engineering Structures", "10.1016/j.x") is None)

    ts = vr.title_similarity
    check("title exact", ts("Observation of Gravitational Waves from a Binary Black Hole Merger",
                            "Observation of Gravitational Waves from a Binary Black Hole Merger") > 0.95)
    check("title tags", ts("Effect of <i>in situ</i> annealing", "Effect of in situ annealing") > 0.9)
    check("title diff", ts("Deep learning for structural health monitoring of bridges",
                           "Observation of Gravitational Waves from a Binary Black Hole Merger") < 0.4)
    check("title contain", ts("Machine learning in additive manufacturing",
                              "Machine learning in additive manufacturing: a review of current status") > 0.9)

    js = vr.journal_similarity
    check("j abbrev APL", js("Appl. Phys. Lett.", "Applied Physics Letters") >= 0.9)
    check("j abbrev PRL", js("Phys. Rev. Lett.", "Physical Review Letters") >= 0.9)
    check("j abbrev JAP", js("J. Appl. Phys.", "Journal of Applied Physics") >= 0.9)
    check("j abbrev MSSP", js("Mech. Syst. Signal Process.", "Mechanical Systems and Signal Processing") >= 0.9)
    check("j exact", js("IEEE Sensors Journal", "IEEE Sensors Journal") > 0.95)
    check("j different", js("Nature Photonics", "Physical Review Letters") < vr.JOURNAL_BAD)
    check("j different2", js("Journal of Sound and Vibration", "Optics Express") < vr.JOURNAL_BAD)

    cf = vr.cited_families
    check("authors inverted", cf("Abbott, B. P.; Abernathy, M. R.")[:2] == ["abbott", "abernathy"])
    check("authors given-first", cf("B. P. Abbott, M. R. Abernathy")[0] == "abbott")
    check("authors and", cf("Y. Zhang and H. Li") == ["zhang", "li"])
    check("authors compactinit", cf("Wang FC, Chen TH") == ["wang", "chen"])
    check("authors dictlist", cf([{"family": "Zhang"}, {"family": "Li"}]) == ["zhang", "li"])
    check("authors etal", cf("Smith, J. et al.") == ["smith"])
    check("authors accents", cf("Gómez, A.; Müller, K.") == ["gomez", "muller"])

    check("year int", vr.extract_year(1998) == 1998)
    check("year str", vr.extract_year("2020-05-01") == 2020)
    check("year none", vr.extract_year("in press") is None)

    fa = vr.fix_argv
    check("argv endash", fa(["–offline"]) == ["--offline"])
    check("argv emdash", fa(["—mailto=a@b.c"]) == ["--mailto=a@b.c"])
    check("argv normal", fa(["--csv", "out.csv", "refs.json"]) == ["--csv", "out.csv", "refs.json"])
    check("argv singledash", fa(["-offline"]) == ["--offline"])


# ==========================================================================
# 2. tolerant loader
# ==========================================================================
def test_loader():
    tmp = tempfile.mkdtemp()

    def load(obj, name):
        p = os.path.join(tmp, name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        return vr.load_references(p)

    r = load([{"id": 7, "Title": "T one", "Journal": "J", "Authors": "A. Bee",
               "Year": "2021", "DOI": "https://doi.org/10.1000/XYZ"}], "a.json")
    check("loader aliases", r[0]["id"] == "7" and r[0]["title"] == "T one"
          and r[0]["doi"] == "10.1000/xyz" and r[0]["year"] == 2021)

    r = load({"references": [{"title": "T", "container-title": "Some Journal", "year": 2020}]}, "b.json")
    check("loader wrapped", len(r) == 1 and r[0]["journal"] == "Some Journal")

    r = load({"1": {"title": "First"}, "2": {"title": "Second"}}, "c.json")
    check("loader dictofdicts", [x["id"] for x in r] == ["1", "2"])

    r = load(["Wang, F. Study on things. Some Journal 12, 34-56 (2019). doi:10.1234/abc.def"], "d.json")
    check("loader rawstring", r[0]["doi"] == "10.1234/abc.def" and r[0]["year"] == 2019)

    r = load([{"num": 3, "article_title": "X", "source": "Src", "author": ["P Q"], "pub_year": 2018}], "e.json")
    check("loader aliases2", r[0]["id"] == "3" and r[0]["journal"] == "Src" and r[0]["year"] == 2018)


# ==========================================================================
# 3. scenario fixtures (canned Crossref / doi.org / DataCite responses)
# ==========================================================================
GW_MSG = {
    "DOI": "10.1103/PhysRevLett.116.061102",
    "title": ["Observation of Gravitational Waves from a Binary Black Hole Merger"],
    "container-title": ["Physical Review Letters"],
    "short-container-title": ["Phys. Rev. Lett."],
    "issued": {"date-parts": [[2016, 2, 11]]},
    "author": [{"family": "Abbott", "given": "B. P."}, {"family": "Abernathy", "given": "M. R."}],
    "type": "journal-article", "ISSN": ["0031-9007"], "volume": "116", "page": "061102",
    "publisher": "American Physical Society",
}

LANCET_MSG = {
    "DOI": "10.1016/S0140-6736(97)11096-0",
    "title": ["Ileal-lymphoid-nodular hyperplasia, non-specific colitis, and pervasive "
              "developmental disorder in children"],
    "container-title": ["The Lancet"],
    "issued": {"date-parts": [[1998, 2]]},
    "author": [{"family": "Wakefield", "given": "AJ"}, {"family": "Murch", "given": "SH"}],
    "type": "journal-article", "ISSN": ["0140-6736"],
}

RETRACTION_ITEMS = [{
    "DOI": "10.1016/s0140-6736(10)60175-4",
    "title": ["Retraction—Ileal-lymphoid-nodular hyperplasia, non-specific colitis..."],
    "update-to": [{"DOI": "10.1016/S0140-6736(97)11096-0", "type": "retraction"}],
}]

ENGSTRUCT_ITEM = {
    "DOI": "10.1016/j.engstruct.2020.111234",
    "title": ["Deep learning for structural health monitoring of bridges"],
    "container-title": ["Engineering Structures"],
    "short-container-title": ["Eng. Struct."],
    "issued": {"date-parts": [[2020, 11]]},
    "author": [{"family": "Zhang", "given": "Y."}, {"family": "Li", "given": "H."}],
    "type": "journal-article", "ISSN": ["0141-0296"],
}

DATACITE_REC = {
    "data": {"attributes": {
        "titles": [{"title": "Dataset of vibration measurements from a cable-stayed bridge"}],
        "container": {"title": "Zenodo"}, "publisher": "Zenodo",
        "publicationYear": 2019, "creators": [{"familyName": "Chen"}],
        "types": {"resourceTypeGeneral": "Dataset"},
    }}
}


DUP_A = {"DOI": "10.1515/ijmr-2002-0172", "title": ["Magnetic domain structure and spin reorientation process"],
         "container-title": ["International Journal of Materials Research"], "issued": {"date-parts": [[2002]]},
         "author": [{"family": "Pastushenkov", "given": "Y. G."}]}
DUP_B = {"DOI": "10.3139/146.020991", "title": ["Magnetic domain structure and spin reorientation process"],
         "container-title": ["Zeitschrift f\u00fcr Metallkunde"], "issued": {"date-parts": [[2002]]},
         "author": [{"family": "Pastushenkov", "given": "Y. G."}]}
NA_ITEM = {"DOI": "10.2165/00128413-199710970-00038", "title": ["Benefits of finasteride in benign prostatic hypertrophy"],
           "container-title": ["Inpharma Weekly"], "issued": {"date-parts": [[1997]]},
           "author": [{"family": "&NA;", "given": ""}]}

OA_WORK = {
    "id": "https://openalex.org/W1", "doi": "https://doi.org/10.5555/oa.reef.2019",
    "display_name": "An OpenAlex only paper on coral reef acoustics",
    "publication_year": 2019, "type": "article",
    "authorships": [{"author": {"display_name": "Maria Luisa Gomez"}},
                    {"author": {"display_name": "Kenji Tanaka"}}],
    "primary_location": {"source": {"display_name": "Marine Ecology Progress Series",
                                    "issn": ["0171-8630"]}},
    "biblio": {"volume": "612", "issue": "1", "first_page": "1", "last_page": "15"},
}

PM_REC = {
    "uid": "12345678", "title": "Metformin and the aging kidney: a cohort study.",
    "authors": [{"name": "Okafor CN", "authtype": "Author"}, {"name": "Lindqvist P", "authtype": "Author"}],
    "pubdate": "2018 Jun", "fulljournalname": "Kidney International", "source": "Kidney Int",
    "volume": "93", "issue": "6", "pages": "1400-1409",
    "articleids": [{"idtype": "pubmed", "value": "12345678"},
                   {"idtype": "doi", "value": "10.1016/j.kint.2018.01.001"}],
}


def fake_http_get_json(url, timeout=None, retries=3):
    """Fixture router standing in for the real HTTP layer."""
    u = unquote(url).lower()

    # --- Crossref works/<doi> ---
    if "/works/10.1103/physrevlett.116.061102" in u:
        return 200, {"message": GW_MSG}
    if "/works/10.1016/s0140-6736(97)11096-0" in u:
        return 200, {"message": LANCET_MSG}
    if "/works/10.9999/jqxr.2021.045" in u:
        return 404, None
    if "/works/10.5281/zenodo.1234567" in u:
        return 404, None

    # --- Crossref updates (retraction) filter ---
    if "filter=updates:" in u:
        if "10.1016/s0140-6736(97)11096-0" in u:
            return 200, {"message": {"items": RETRACTION_ITEMS}}
        return 200, {"message": {"items": []}}

    # --- Crossref bibliographic search ---
    if "query.bibliographic=" in u:
        if "deep learning for structural" in u:
            return 200, {"message": {"items": [ENGSTRUCT_ITEM, GW_MSG]}}
        if "perpetual" in u:
            return 200, {"message": {"items": []}}
        if "magnetic domain structure and spin" in u:
            dup = dict(DUP_A); dup2 = dict(DUP_B)
            return 200, {"message": {"items": [dup, dup2]}}
        if "benefits of finasteride" in u:
            return 200, {"message": {"items": [NA_ITEM]}}
        if "crossref down" in u or "all down" in u:
            return -1, None
        if "chimeric gravitational" in u or "observation of gravitational waves" in u:
            return 200, {"message": {"items": [GW_MSG]}}
        return 200, {"message": {"items": []}}

    # --- Crossref journal registry ---
    if "/journals?" in u:
        if "nature photonics" in u.replace("+", " "):
            return 200, {"message": {"items": [
                {"title": "Nature Photonics", "ISSN": ["1749-4885", "1749-4893"]}]}}
        if "infinite energy" in u.replace("+", " ") or "advanced quantum" in u.replace("+", " "):
            return 200, {"message": {"items": []}}
        if "query=assessment & evaluation" in u.replace("+", " ").replace("%20", " "):
            return 200, {"message": {"items": [{"title": "Evaluation", "ISSN": ["1"]}]}}
        if "query=assessment and evaluation in higher education" in u.replace("+", " ").replace("%20", " "):
            # live behaviour measured 2026-12-05: the spelled-out 'and' form also finds nothing
            return 200, {"message": {"items": []}}
        if "query=assessment evaluation higher education" in u.replace("+", " ").replace("%20", " "):
            return 200, {"message": {"items": [
                {"title": "Assessment & Evaluation in Higher Education", "ISSN": ["0260-2938"]}]}}
        if "journal of applied ecology" in u.replace("+", " ").replace("%20", " "):
            return 200, {"message": {"items": [
                {"title": "Journal of Applied Ecology", "ISSN": ["0021-8901", "1365-2664"]}]}}
        return 200, {"message": {"items": []}}

    # --- doi.org handle system ---
    if "doi.org/api/handles/10.9999/jqxr.2021.045" in u:
        return 404, None
    if "doi.org/api/handles/10.5281/zenodo.1234567" in u:
        return 200, {"responseCode": 1, "handle": "10.5281/zenodo.1234567"}

    # --- DataCite ---
    if "api.datacite.org/dois/10.5281/zenodo.1234567" in u:
        return 200, DATACITE_REC

    # --- OpenAlex ---
    if "api.openalex.org/works?" in u:
        q = u.replace("%20", " ")
        if "openalex only paper on coral reef acoustics" in q:
            return 200, {"results": [OA_WORK]}
        if "openalex down" in q or "all down" in q:
            return -1, None
        return 200, {"results": []}
    if "api.openalex.org/works/doi:" in u:
        return 404, None

    # --- PubMed E-utilities ---
    if "esearch.fcgi" in u:
        if "down[ti]" in u:
            return -1, None
        if "metformin[ti]" in u:
            return 200, {"esearchresult": {"idlist": ["12345678"]}}
        return 200, {"esearchresult": {"idlist": []}}
    if "esummary.fcgi" in u and "12345678" in u:
        return 200, {"result": {"uids": ["12345678"], "12345678": PM_REC}}

    if "openreview.net/notes/search" in u:
        if "unanswered" in u:
            return -1, None
        if "spherical" in u and "api.openreview" in u:
            return 200, {"notes": [{"id": "x1", "forum": "x1", "content": {
                "title": "Spherical Message Passing for 3D Molecular Graphs", "authors": ["Yi Liu", "Limei Wang"], "venue": "ICLR 2022 Poster"}}]}
        return 200, {"notes": []}

    raise AssertionError("test fixture missing for URL: " + url)


def _ref(**kw):
    base = {"id": kw.pop("id", "1"), "raw": None, "title": None, "journal": None,
            "authors": None, "year": None, "volume": None, "issue": None,
            "pages": None, "url": None, "doi": "", "_orig": None}
    base.update(kw)
    return base


def test_scenarios():
    real = vr.http_get_json
    vr.http_get_json = fake_http_get_json
    try:
        # --- VERIFIED: everything consistent ---
        r = vr.check_reference(_ref(
            id="1", title="Observation of Gravitational Waves from a Binary Black Hole Merger",
            journal="Physical Review Letters", authors="B. P. Abbott, M. R. Abernathy",
            year=2016, doi="10.1103/physrevlett.116.061102"))
        check("scn verified", r["verdict"] == "VERIFIED", r["verdict"])
        check("scn verified sev", r["severity"] == "OK")

        # --- VERIFIED with abbreviated journal ---
        r = vr.check_reference(_ref(
            id="2", title="Observation of Gravitational Waves from a Binary Black Hole Merger",
            journal="Phys. Rev. Lett.", authors="Abbott, B. P.", year=2016,
            doi="10.1103/physrevlett.116.061102"))
        check("scn verified abbrev", r["verdict"] == "VERIFIED", r["verdict"])

        # --- JOURNAL_MISMATCH: right paper, wrong (but real) journal claimed ---
        r = vr.check_reference(_ref(
            id="3", title="Observation of Gravitational Waves from a Binary Black Hole Merger",
            journal="Nature Photonics", authors="Abbott, B. P.", year=2016,
            doi="10.1103/physrevlett.116.061102"))
        check("scn journal_mismatch", r["verdict"] == "JOURNAL_MISMATCH", r["verdict"])
        check("scn journal_mismatch msg", any("NOT published there" in i for i in r["issues"]),
              "; ".join(r["issues"]))

        # --- JOURNAL_MISMATCH + fabricated journal name (not in registry) ---
        r = vr.check_reference(_ref(
            id="4", title="Observation of Gravitational Waves from a Binary Black Hole Merger",
            journal="International Journal of Advanced Quantum Research",
            authors="Abbott, B. P.", year=2016, doi="10.1103/physrevlett.116.061102"))
        check("scn fabricated journal", r["verdict"] == "JOURNAL_MISMATCH", r["verdict"])
        check("scn fabricated flag", any("JOURNAL_UNRECOGNIZED" in i for i in r["issues"]),
              "; ".join(r["issues"]))

        # --- RETRACTED ---
        r = vr.check_reference(_ref(
            id="5", title="Ileal-lymphoid-nodular hyperplasia, non-specific colitis, and "
                          "pervasive developmental disorder in children",
            journal="The Lancet", authors="Wakefield, A. J.", year=1998,
            doi="10.1016/s0140-6736(97)11096-0"))
        check("scn retracted", r["verdict"] == "RETRACTED", r["verdict"])
        check("scn retracted notice", "60175" in (r["retraction"] or ""), r["retraction"])

        # --- DOI_MISMATCH: DOI points at a different paper; correct DOI suggested ---
        r = vr.check_reference(_ref(
            id="6", title="Deep learning for structural health monitoring of bridges",
            journal="Engineering Structures", authors="Y. Zhang, H. Li", year=2020,
            doi="10.1103/physrevlett.116.061102"))
        check("scn doi_mismatch", r["verdict"] == "DOI_MISMATCH", r["verdict"])
        check("scn doi_mismatch suggest", r["suggested_doi"] == "10.1016/j.engstruct.2020.111234",
              r["suggested_doi"])

        # --- DOI_NOT_FOUND: fake DOI (nowhere in the DOI system), real DOI suggested ---
        r = vr.check_reference(_ref(
            id="7", title="Deep learning for structural health monitoring of bridges",
            journal="Engineering Structures", authors="Zhang, Y.; Li, H.", year=2020,
            doi="10.9999/jqxr.2021.045"))
        check("scn fake doi", r["verdict"] == "DOI_NOT_FOUND", r["verdict"])
        check("scn fake doi suggest", r["suggested_doi"] == "10.1016/j.engstruct.2020.111234",
              r["suggested_doi"])

        # --- NO_DOI_SUGGESTED: missing DOI, found by bibliographic search ---
        r = vr.check_reference(_ref(
            id="8", title="Deep learning for structural health monitoring of bridges",
            journal="Engineering Structures", authors="Zhang, Y.", year=2020, doi=""))
        check("scn no doi suggested", r["verdict"] == "NO_DOI_SUGGESTED", r["verdict"])
        check("scn no doi doi", r["suggested_doi"] == "10.1016/j.engstruct.2020.111234")

        # --- NOT_FOUND_ANYWHERE: unfindable article in unregistered journal ---
        r = vr.check_reference(_ref(
            id="9", title="Nano-enhanced perpetual motion harvesting device with zero point energy",
            journal="Journal of Infinite Energy Research", authors="Q. Nobody", year=2022, doi=""))
        check("scn not found anywhere", r["verdict"] == "NOT_FOUND_ANYWHERE", r["verdict"])

        # --- VERIFIED_DATACITE: Zenodo dataset DOI, not in Crossref ---
        r = vr.check_reference(_ref(
            id="10", title="Dataset of vibration measurements from a cable-stayed bridge",
            journal=None, authors="Chen, W.", year=2019, doi="10.5281/zenodo.1234567"))
        check("scn datacite", r["verdict"] == "VERIFIED_DATACITE", r["verdict"])

        # --- GHOST ---
        r = vr.check_reference(_ref(id="11"))
        check("scn ghost", r["verdict"] == "GHOST", r["verdict"])

        # --- BAD_DOI_SYNTAX (offline mode) ---
        r = vr.check_reference(_ref(id="12", title="Some valid title here for testing",
                                    journal="Engineering Structures", year=2020,
                                    authors="A. B. See", doi="not-a-doi"), online=False)
        check("scn bad syntax offline", r["verdict"] == "BAD_DOI_SYNTAX", r["verdict"])

        # --- offline verdicts ---
        r = vr.check_reference(_ref(id="13", title="Fine title of a fine paper",
                                    journal="Physical Review Letters", authors="A. Person",
                                    year=2016, doi="10.1103/physrevlett.116.061102"), online=False)
        check("scn offline pass", r["verdict"] == "OFFLINE_PASS", r["verdict"])
        r = vr.check_reference(_ref(id="14", title="Suspicious one", journal="Nature Photonics",
                                    authors="B. Person", year=2021, doi="10.0000/xxxx"), online=False)
        check("scn offline suspect", r["verdict"] == "OFFLINE_SUSPECT", r["verdict"])
    finally:
        vr.http_get_json = real


# ==========================================================================
# 3b. v3.0: multi-source search, fabrication consensus, chimeric authors
# ==========================================================================
def test_v3_scenarios():
    real = vr.http_get_json
    vr.http_get_json = fake_http_get_json
    vr.SOURCES = ["crossref", "openalex", "pubmed"]
    try:
        # LIKELY_FABRICATED: real journal, invented article, no DOI; 3 indexes answered
        r = vr.check_reference(_ref(
            id="20", title="Pollinator corridors and urban heat islands: a meta-analysis of 412 cities",
            journal="Journal of Applied Ecology", authors="Harper, L.; Quinn, D.", year=2021, doi=""))
        check("v3 likely fabricated", r["verdict"] == "LIKELY_FABRICATED", r["verdict"] + " " + "; ".join(r["issues"]))
        check("v3 likely fabricated sources", r["sources_answered"] == "crossref/openalex/pubmed",
              r["sources_answered"])

        # same, but two indexes are down: only one answered -> NOT evidence, stays WARN
        r = vr.check_reference(_ref(
            id="21", title="Pollinator corridors all down in urban heat islands across cities",
            journal="Journal of Applied Ecology", authors="Harper, L.", year=2021, doi=""))
        check("v3 failed sources are not evidence", r["verdict"] == "NETWORK_ERROR", r["verdict"])
        r = vr.check_reference(_ref(
            id="22", title="Pollinator corridors openalex down pubmed down urban heat islands",
            journal="Journal of Applied Ecology", authors="Harper, L.", year=2021, doi=""))
        check("v3 single source answered -> warn", r["verdict"] == "LOOKUP_INCOMPLETE" and r["severity"] == "WARN", r["verdict"])

        # found only in OpenAlex -> DOI suggested from OpenAlex, corrected APA produced
        r = vr.check_reference(_ref(
            id="23", title="An OpenAlex only paper on coral reef acoustics",
            journal="Marine Ecology Progress Series", authors="Gomez, M. L.; Tanaka, K.", year=2019, doi=""))
        check("v3 openalex fallback", r["verdict"] == "NO_DOI_SUGGESTED" and r["suggested_doi"] == "10.5555/oa.reef.2019",
              r["verdict"] + " " + r["suggested_doi"])
        check("v3 openalex found_in", r["found_in"] == "openalex", r["found_in"])
        check("v3 corrected apa", "Gomez, M. L., & Tanaka, K. (2019)" in r["corrected_apa"]
              and "*612*(1), 1\u201315" in r["corrected_apa"], r["corrected_apa"])

        # found only in PubMed
        r = vr.check_reference(_ref(
            id="24", title="Metformin and the aging kidney: a cohort study",
            journal="Kidney Int", authors="Okafor CN, Lindqvist P", year=2018, doi=""))
        check("v3 pubmed fallback", r["verdict"] == "NO_DOI_SUGGESTED" and r["suggested_doi"] == "10.1016/j.kint.2018.01.001",
              r["verdict"] + " " + r["suggested_doi"])

        # AUTHOR_MISMATCH with a DOI: real DOI + real title, invented authors
        r = vr.check_reference(_ref(
            id="25", title="Observation of Gravitational Waves from a Binary Black Hole Merger",
            journal="Physical Review Letters", authors="Smith, J.; Brown, K.", year=2016,
            doi="10.1103/physrevlett.116.061102"))
        check("v3 author mismatch doi", r["verdict"] == "AUTHOR_MISMATCH", r["verdict"])
        check("v3 author mismatch names", "Abbott" in " ".join(r["issues"]))

        # AUTHOR_MISMATCH without a DOI (found by title search)
        r = vr.check_reference(_ref(
            id="26", title="Observation of Gravitational Waves from a Binary Black Hole Merger",
            journal="Physical Review Letters", authors="Smith, J.; Brown, K.", year=2016, doi=""))
        check("v3 author mismatch search", r["verdict"] == "AUTHOR_MISMATCH" and
              r["suggested_doi"] == "10.1103/physrevlett.116.061102", r["verdict"])

        # fake DOI and nothing real behind it -> DOI_NOT_FOUND + fabrication note + REMOVE note in fix
        r = vr.check_reference(_ref(
            id="27", title="Quantum-entangled pollinators improve orchard yields",
            journal="Journal of Applied Ecology", authors="Harper, L.", year=2020,
            doi="10.9999/jqxr.2021.045"))
        check("v3 fake doi fabricated", r["verdict"] == "DOI_NOT_FOUND" and
              any("probably fabricated" in i for i in r["issues"]), "; ".join(r["issues"]))

        # DOI_MISMATCH by author disjointness even with a partially similar title
        r = vr.check_reference(_ref(
            id="28", title="Observation of gravitational waves from merging neutron stars",
            journal="Physical Review Letters", authors="Smith, J.", year=2016,
            doi="10.1103/physrevlett.116.061102"))
        check("v3 partial+disjoint -> mismatch", r["verdict"] == "DOI_MISMATCH", r["verdict"])

        # verified entries carry a corrected record too
        r = vr.check_reference(_ref(
            id="29", title="Observation of Gravitational Waves from a Binary Black Hole Merger",
            journal="Phys. Rev. Lett.", authors="Abbott, B. P.", year=2016,
            doi="10.1103/physrevlett.116.061102"))
        check("v3 verified has record", r["verdict"] == "VERIFIED" and r["corrected"]["volume"] == "116")
    finally:
        vr.http_get_json = real


def test_v3_outputs():
    tmp = tempfile.mkdtemp()
    check("fmt author", vr.format_author("Smith", "John Andrew") == "Smith, J. A.")
    check("fmt author hyphen", vr.format_author("Kim", "Jae-Won") == "Kim, J.-W.")
    import sources as S
    check("oa display name", S._apa_from_display("Ludwig van Beethoven") == "van Beethoven, L.")
    check("pm name", S._apa_from_pubmed("Okafor CN") == "Okafor, C. N.")
    check("oa family", S._family_from_display("Maria Luisa Gómez") == "gomez")

    refs = [_ref(id="1", title="Wrong title", journal="Wrong J", authors="Smith, J.", year=2015,
                 doi="10.1/x", _orig={"id": 1, "Title": "Wrong title", "Journal": "Wrong J",
                                      "Authors": "Smith, J.", "Year": 2015, "DOI": "10.1/x"}),
            _ref(id="2", title="Invented", journal="J Appl Ecol", authors="Harper, L.", year=2021,
                 _orig={"id": 2, "title": "Invented"})]
    rec = {"id": "1", "authors": "Abbott, B. P.; Abernathy, M. R.", "year": 2016,
           "title": "Observation of Gravitational Waves from a Binary Black Hole Merger",
           "journal": "Physical Review Letters", "volume": "116", "issue": "6",
           "pages": "061102", "doi": "10.1103/physrevlett.116.061102", "source_index": "crossref"}
    res = [dict(vr.blank_result(refs[0]), verdict="AUTHOR_MISMATCH", corrected=rec,
                corrected_apa=vr.format_apa(rec)),
           dict(vr.blank_result(refs[1]), verdict="LIKELY_FABRICATED", closest_match="10.1/y | Close")]
    fp = os.path.join(tmp, "fixed.json")
    n = vr.write_fixed(refs, res, fp)
    out = json.load(open(fp, encoding="utf-8"))
    check("fix3 count", n == 1, str(n))
    check("fix3 keeps user keys", out[0]["Title"].startswith("Observation") and out[0]["DOI"] ==
          "10.1103/physrevlett.116.061102" and out[0]["Year"] == 2016, str(out[0]))
    check("fix3 authors replaced on mismatch", out[0]["Authors"].startswith("Abbott"))
    check("fix3 remove note", out[1]["_fix_note"].startswith("REMOVE_OR_REPLACE"))
    ap = os.path.join(tmp, "apa.md")
    g, b = vr.write_apa(refs, res, ap)
    txt = open(ap, encoding="utf-8").read()
    check("apa counts", (g, b) == (1, 1))
    check("apa text", "Abbott, B. P., & Abernathy, M. R. (2016). Observation" in txt and "could NOT be confirmed" in txt)

    # input formats
    import refinput as RI
    bib = os.path.join(tmp, "x.bib")
    open(bib, "w", encoding="utf-8").write(
        "@article{abbott2016,\n  title={Observation of {Gravitational} Waves},\n"
        "  author={Abbott, B. P. and Abernathy, M. R.},\n  journal={Phys. Rev. Lett.},\n"
        "  year={2016}, volume=116, pages={061102},\n  doi={10.1103/PhysRevLett.116.061102}\n}\n")
    r = RI.load_any(bib)
    check("bib parse", r[0]["title"] == "Observation of Gravitational Waves" and r[0]["year"] == 2016
          and r[0]["doi"] == "10.1103/physrevlett.116.061102" and
          vr.cited_families(r[0]["authors"]) == ["abbott", "abernathy"], str(r[0]))
    ris = os.path.join(tmp, "x.ris")
    open(ris, "w", encoding="utf-8").write(
        "TY  - JOUR\nAU  - Okafor, C. N.\nTI  - Metformin and the aging kidney\nJO  - Kidney International\n"
        "PY  - 2018\nVL  - 93\nSP  - 1400\nEP  - 1409\nDO  - 10.1016/j.kint.2018.01.001\nER  - \n")
    r = RI.load_any(ris)
    check("ris parse", r[0]["pages"] == "1400-1409" and r[0]["journal"] == "Kidney International")
    txt = os.path.join(tmp, "x.txt")
    open(txt, "w", encoding="utf-8").write(
        "References\n"
        "Nisbet, E. K., Zelenski, J. M., & Murphy, S. A. (2009). The nature relatedness scale. "
        "Environment and Behavior, 41(5), 715-740. https://doi.org/10.1177/0013916508318748\n"
        "Smith, J. and Lee, K. 2019. Some title here. Journal of Things 12 (3): 45-67.\n")
    r = RI.load_any(txt)
    check("txt parse", len(r) == 2 and r[0]["doi"] == "10.1177/0013916508318748" and r[0]["journal"]
          == "Environment and Behavior" and r[1]["year"] == 2019, str(r))




def test_v301_fixes():
    """Regression tests for the faults found in the first online benchmark (v3.0 -> v3.0.1)."""
    real = vr.http_get_json
    vr.http_get_json = fake_http_get_json
    vr.SOURCES = ["crossref", "openalex", "pubmed"]
    try:
        # duplicate registry records after a journal rename: prefer the record in the cited journal
        r = vr.check_reference(_ref(id="40", title="Magnetic domain structure and spin reorientation process",
                                    journal="Zeitschrift f\u00fcr Metallkunde", authors="Pastushenkov, Y. G.",
                                    year=2002, doi=""))
        check("v301 journal-rename duplicate", r["verdict"] == "NO_DOI_SUGGESTED" and
              r["suggested_doi"] == "10.3139/146.020991", r["verdict"] + " " + r["suggested_doi"])
        # placeholder author '&NA;' is not an author
        r = vr.check_reference(_ref(id="41", title="Benefits of finasteride in benign prostatic hypertrophy",
                                    journal="Inpharma Weekly", authors="&NA et al.", year=1997, doi=""))
        check("v301 placeholder author", r["verdict"] == "NO_DOI_SUGGESTED", r["verdict"])
        check("v301 placeholder families", vr.cited_families("&NA et al.") == [])
        # journal name with '&': registry retried with the normalised name, then without function words
        r = vr.check_reference(_ref(id="42", title="Plagiarism detection software and the erosion of student trust",
                                    journal="Assessment & Evaluation in Higher Education",
                                    authors="Fitzgerald, A. M.", year=2018, doi=""))
        check("v301 registry ampersand", r["verdict"] == "LIKELY_FABRICATED", r["verdict"])
    finally:
        vr.http_get_json = real
    rec = {"authors": "; ".join("Fam%02d, A." % i for i in range(1, 24)), "year": 2023, "title": "T",
           "journal": "Policy &amp; Practice", "volume": "1", "issue": "", "pages": "1-2", "doi": "10.1/z"}
    a = vr.format_apa(rec)
    check("v301 apa >20 authors", "Fam19, A., . . . Fam23, A. (2023)" in a and "Fam20" not in a, a)
    check("v301 apa unescape", "Policy & Practice" in a, a)
    tmp = tempfile.mkdtemp()
    refs = [_ref(id="1", title="X"), _ref(id="2", title="Y")]
    rr = {"authors": "Hattie, J.", "year": 2007, "title": "The power of feedback", "journal": "RER",
          "volume": "77", "issue": "1", "pages": "81-112", "doi": "10.3102/003465430298487"}
    res = [dict(vr.blank_result(refs[0]), verdict="VERIFIED", corrected=rr, corrected_apa=vr.format_apa(rr)),
           dict(vr.blank_result(refs[1]), verdict="AUTHOR_MISMATCH", corrected=rr, corrected_apa=vr.format_apa(rr))]
    g, b = vr.write_apa(refs, res, os.path.join(tmp, "a.md"))
    check("v301 apa dedupe", (g, b) == (1, 1), str((g, b)))

# ==========================================================================
# 4. duplicates, orphan scan, CSV, --fix back-fill
# ==========================================================================
def test_cross_and_outputs():
    refs = [
        _ref(id="1", title="Alpha study of one thing that is long enough", doi="10.1/a"),
        _ref(id="2", title="Alpha study of one thing that is long enough!", doi="10.2/b"),
        _ref(id="3", title="Gamma", doi="10.1/a"),
    ]
    dups = vr.find_duplicates(refs)
    check("dup doi", "1" in dups and "3" in dups, str(dups))
    check("dup title", any("nearly identical" in x for x in dups.get("1", []) + dups.get("2", [])))

    tmp = tempfile.mkdtemp()
    man = os.path.join(tmp, "paper.txt")
    with open(man, "w", encoding="utf-8") as f:
        f.write("As shown in [1,3] and also [5-7], but never four. See [2020] too.")
    refs2 = [_ref(id=str(i)) for i in range(1, 7)]  # ids 1..6
    orphans, uncited = vr.orphan_check(refs2, man)
    check("orphan cited-missing", orphans == [7], str(orphans))
    check("orphan uncited", uncited == [2, 4], str(uncited))

    # CSV round-trip with BOM + CJK safety
    res = [vr.blank_result(_ref(id="1", title="梁橋振動之深度學習診斷", journal="J", doi="10.1/a"))]
    res[0]["verdict"], res[0]["severity"], res[0]["issues"] = "VERIFIED", "OK", ["[INFO] ok"]
    csv_path = os.path.join(tmp, "rep.csv")
    vr.write_csv(res, csv_path)
    raw = open(csv_path, "rb").read()
    check("csv bom", raw[:3] == b"\xef\xbb\xbf")
    body = raw.decode("utf-8-sig")
    check("csv cjk", "梁橋振動" in body)
    check("csv header", body.splitlines()[0].startswith("id,verdict,severity"))

    # --fix back-fill
    refs3 = [_ref(id="8", title="Deep learning for structural health monitoring of bridges",
                  journal="Engineering Structures", authors="Zhang, Y.", year=2020, doi="",
                  _orig={"id": 8, "title": "Deep learning for structural health monitoring of bridges",
                         "journal": "Engineering Structures", "authors": "Zhang, Y.",
                         "year": 2020, "doi": ""})]
    res3 = [dict(vr.blank_result(refs3[0]), verdict="NO_DOI_SUGGESTED",
                 suggested_doi="10.1016/j.engstruct.2020.111234", found_title="Deep learning...")]
    fixed_path = os.path.join(tmp, "fixed.json")
    n = vr.write_fixed(refs3, res3, fixed_path)
    out = json.load(open(fixed_path, encoding="utf-8"))
    check("fix count", n == 1)
    check("fix doi", out[0]["doi"] == "10.1016/j.engstruct.2020.111234", str(out[0]))
    check("fix note", "_fix_note" in out[0])


# ==========================================================================
# 5. optional live smoke test (2 requests; skipped if no network)
# ==========================================================================
def test_live():
    if vr.requests is None:
        print("  live: SKIPPED (requests not installed)")
        return
    vr.MAILTO = vr.MAILTO or "test@example.org"
    st, item = vr.cr_get_work("10.1103/physrevlett.116.061102")
    if st in (-1, None) or item is None:
        print("  live: SKIPPED (api.crossref.org unreachable from this machine: HTTP %s)" % st)
        return
    meta = vr.cr_extract(item)
    check("live title", "gravitational waves" in vr.norm_text(meta["title"]))
    check("live journal", "physical review letters" in vr.norm_text(meta["container"]))
    ex = vr.handle_exists("10.9999/definitely.not.a.real.doi.xyz")
    check("live fake handle", ex is False, str(ex))


# ==========================================================================
# v3.0.3 fixes (found by the stress test of v3.0.2)
# ==========================================================================
def test_v303_fixes():
    import refinput
    # plain-text lists: entries that start with a lower-case surname particle or a
    # non-Latin author name are separate entries, not continuation lines
    txt = ("Smith, J. (2020). Title one. Journal A, 1, 1-2.\n\n"
           "van der Berg, J. (2018). A title here. Journal X, 1, 2-3.\n\n"
           "de Souza, M. (2017). Another title. Journal Y, 2, 4-5.\n\n"
           "\u738b\u5c0f\u660e\uff082020\uff09\u3002\u57fa\u65bc\u6df1\u5ea6\u5b78\u7fd2\u3002\n\n"
           "\u0418\u0432\u0430\u043d\u043e\u0432, \u0418. (2015). \u0421\u0442\u0430\u0442\u044c\u044f. \u0416\u0443\u0440\u043d\u0430\u043b, 3, 5-6.\n")
    check("txt split particles/CJK/Cyrillic", len(refinput.split_text_entries(txt)) == 5,
          str(len(refinput.split_text_entries(txt))))
    wrapped = ("Smith, J. (2020). A long title that wraps\nonto the next line. Journal A, 1, 1-2.\n"
               "Jones, K. (2019). Other. Journal B, 3, 4.")
    check("txt hanging line still joined", len(refinput.split_text_entries(wrapped)) == 2)
    check("txt particle without year joins", len(refinput.split_text_entries(
        "Smith, J. (2020). A title about\nde novo assembly. Journal A, 1, 1-2.")) == 1)

    # invisible characters pasted inside a DOI
    check("norm_doi zero-width", vr.norm_doi("10.1073/pnas.0507\u200b655102") == "10.1073/pnas.0507655102")
    check("norm_doi soft hyphen/BOM", vr.norm_doi("\ufeff10.1038/na\u00adture14539") == "10.1038/nature14539")

    # a bare acronym that spells the journal's initials is a loose match (WARN), not a mismatch
    js = vr.journal_similarity
    for ab, full in (("PNAS", "Proceedings of the National Academy of Sciences"),
                     ("PRL", "Physical Review Letters"),
                     ("JACS", "Journal of the American Chemical Society")):
        sc = js(ab, full)
        check("acronym %s no mismatch" % ab, vr.JOURNAL_BAD <= sc, str(sc))   # known acronyms match since 3.1.1
    check("acronym of another journal", js("PNAS", "Physical Review Letters") < vr.JOURNAL_BAD)
    check("lower-case word is no acronym", js("pnas", "Physical Review Letters") < vr.JOURNAL_BAD)

    # a malformed HTTP 200 body is never cached
    class _R:
        status_code = 200
        headers = {}
        def json(self):
            raise ValueError("not json")
    class _S:
        def get(self, *a, **k):
            return _R()
    old_s, old_c = vr._session, vr.CACHE
    vr._session, vr.CACHE = _S(), {}
    st, data = vr.http_get_json("https://api.crossref.org/works/10.1/bad-body", retries=1)
    check("bad body not cached", st == 200 and data is None and not vr.CACHE)
    vr._session, vr.CACHE = old_s, old_c

    # odd JSON entries become unverifiable entries; unreadable files give exit code 2
    d = tempfile.mkdtemp()
    pj = os.path.join(d, "odd.json")
    with open(pj, "w") as f:
        f.write('[1, null, "Smith J. 2020. Title. J."]')
    refs = vr.load_references(pj)
    check("non-object entries kept", len(refs) == 3 and refs[0]["id"] == "1")
    bad = os.path.join(d, "bad.json")
    with open(bad, "w") as f:
        f.write('{"a":')
    check("malformed JSON -> exit 2", vr.main([bad, "--offline", "--quiet"]) == 2)

    # Ctrl-C keeps what was done and returns 130
    good = os.path.join(d, "two.json")
    with open(good, "w") as f:
        json.dump([{"id": 1, "title": "A", "authors": "B", "year": 2020, "journal": "J"},
                   {"id": 2, "title": "C", "authors": "D", "year": 2021, "journal": "K"}], f)
    real = vr.check_reference
    calls = []
    def _interrupt(ref, online=True):
        calls.append(ref["id"])
        if len(calls) == 2:
            raise KeyboardInterrupt
        return real(ref, online=online)
    vr.check_reference = _interrupt
    try:
        rc = vr.main([good, "--offline", "--quiet"])
    finally:
        vr.check_reference = real
    check("Ctrl-C -> exit 130", rc == 130, str(rc))


# ==========================================================================
# v3.1.0: fixes requested in peer review
# ==========================================================================
def test_v310_fixes():
    import subprocess
    import sources as S
    real, real_sources = vr.http_get_json, list(vr.SOURCES)
    fab = dict(title="Nano-enhanced perpetual motion harvesting device with zero point energy",
               authors="Q. Nobody", year=2022)

    # PubMed author list is no longer overwritten by the journal title
    m = S.pubmed_extract(PM_REC)
    check("310 pubmed authors", m["authors_full"] == ["Okafor, C. N.", "Lindqvist, P."], str(m["authors_full"]))
    check("310 pubmed journal", m["container"] == "Kidney International", m["container"])
    lancet = dict(PM_REC, fulljournalname="Lancet (London, England)", source="Lancet")
    apa = vr.format_apa(vr.corrected_record(_ref(title="x"), S.pubmed_extract(lancet)))
    check("310 pubmed apa", apa.startswith("Okafor, C. N., & Lindqvist, P. (2018)"), apa)

    def router(down=(), registry=True):
        def get(url, timeout=None, retries=3):
            u = unquote(url).lower()
            if "openalex" in down and "api.openalex.org" in u: return 503, None
            if "crossref" in down and "query.bibliographic" in u: return 429, None
            if "pubmed" in down and "eutils" in u: return 429, None
            if "updates" in down and "filter=updates" in u: return 429, None
            if "datacite" in down and "datacite" in u: return 503, None
            if not registry and "/journals?" in u: return 429, None
            return fake_http_get_json(url)
        return get

    try:
        vr.SOURCES = ["crossref", "openalex", "pubmed"]
        for jn in ("Journal of Infinite Energy Research", "Journal of Applied Ecology"):
            known = "Applied" in jn
            tag = "known" if known else "unregistered"
            vr.http_get_json = router()
            r = vr.check_reference(_ref(journal=jn, **fab))
            check("310 %s complete -> ERROR" % tag, r["severity"] == "ERROR" and r["lookup"] == "NOT_FOUND_COMPLETE",
                  r["verdict"])
            for down in (["openalex"], ["crossref"], ["openalex", "pubmed"], ["crossref", "pubmed"]):
                vr.http_get_json = router(down)
                r = vr.check_reference(_ref(journal=jn, **fab))
                check("310 %s, %s down -> undecided" % (tag, "+".join(down)),
                      r["verdict"] == "LOOKUP_INCOMPLETE" and r["severity"] == "WARN"
                      and r["lookup"] == "NOT_FOUND_INCOMPLETE", r["verdict"])
            vr.http_get_json = router(["pubmed"])
            r = vr.check_reference(_ref(journal=jn, **fab))
            check("310 %s, pubmed down -> still decided" % tag, r["severity"] == "ERROR", r["verdict"])
            vr.http_get_json = router(registry=False)
            r = vr.check_reference(_ref(journal=jn, **fab))
            check("310 %s, registry down -> undecided" % tag, r["verdict"] == "LOOKUP_INCOMPLETE", r["verdict"])
            vr.http_get_json, vr.SOURCES = router(), ["crossref"]
            r = vr.check_reference(_ref(journal=jn, **fab))
            check("310 %s, --sources crossref never accuses" % tag, r["verdict"] == "NOT_FOUND_IN_CROSSREF", r["verdict"])
            vr.SOURCES = ["crossref", "openalex", "pubmed"]
        vr.http_get_json = router(["crossref", "openalex", "pubmed"])
        r = vr.check_reference(_ref(journal="Journal of Applied Ecology", **fab))
        check("310 all down -> UNAVAILABLE", r["verdict"] == "NETWORK_ERROR" and r["lookup"] == "UNAVAILABLE", r["verdict"])

        # a failed retraction query is reported, not read as "no retraction"
        gw = _ref(title=GW_MSG["title"][0], journal="Physical Review Letters", authors="B. P. Abbott",
                  year=2016, doi="10.1103/physrevlett.116.061102")
        vr.http_get_json = router(["updates"])
        r = vr.check_reference(gw)
        check("310 retraction unchecked", r["retraction"].startswith("NOT_CHECKED"), r["retraction"])
        vr.http_get_json = router(["datacite"])
        r = vr.check_reference(_ref(title="Dataset of vibration measurements", doi="10.5281/zenodo.1234567"))
        check("310 datacite down -> NETWORK_ERROR", r["verdict"] == "NETWORK_ERROR", r["verdict"])

        # several registry records match: all are listed for the user
        vr.http_get_json = router()
        r = vr.check_reference(_ref(title=DUP_A["title"][0], authors="Pastushenkov, Y. G.", year=2002))
        check("310 alternatives listed", len(r["alternative_records"]) == 1
              and any("[REVIEW]" in i for i in r["issues"]), str(r["alternative_records"]))
        long_title = ("Deep learning for structural health monitoring of bridges")
        ref = _ref(title=long_title, authors="Zhang, Y.", journal="Engineering Structures", year=2017)
        res = vr.check_reference(ref)
        out = os.path.join(tempfile.mkdtemp(), "f.json")
        vr.write_fixed([ref], [res], out)
        e = json.load(open(out, encoding="utf-8"))[0]
        check("310 original kept", e["_original"].get("year") == 2017 and e["year"] == 2020
              and e["_source_record"]["doi"] == "10.1016/j.engstruct.2020.111234", str(e))

        # self-correction: an outage that ends is settled in the recheck pass
        ref = _ref(id="1", journal="Journal of Applied Ecology", **fab)
        vr.http_get_json = router(["openalex"])
        results = [vr.check_reference(ref)]
        vr.http_get_json = router()
        n = vr.recheck_undecided([ref], results, {}, 1, 0)
        check("310 recheck settles", n == 1 and results[0]["verdict"] == "LIKELY_FABRICATED"
              and results[0]["first_pass_verdict"] == "LOOKUP_INCOMPLETE", str(results[0]["verdict"]))
        vr.http_get_json = router(["openalex"])
        results = [vr.check_reference(ref)]
        n = vr.recheck_undecided([ref], results, {}, 2, 0)
        check("310 lasting outage stays undecided", n == 0 and results[0]["verdict"] == "LOOKUP_INCOMPLETE")
    finally:
        vr.http_get_json, vr.SOURCES = real, real_sources

    # cache: fresh entries are used, stale and undated entries are fetched again; failures never stored
    class Resp:
        def __init__(self, code, body): self.status_code, self._b, self.headers = code, body, {}
        def json(self): return self._b

    class Sess:
        def __init__(self, code): self.code, self.n = code, 0
        def get(self, *a, **k): self.n += 1; return Resp(self.code, {"new": 1})
    old = (vr._session, vr.CACHE, vr.SLEEP_S, vr.requests)
    try:
        vr.requests, vr.SLEEP_S = vr.requests or object(), 0.0
        now = int(vr.time.time())
        vr._session = s = Sess(200)
        vr.CACHE = {"u1": [200, {"old": 1}, now], "u2": [200, {"old": 1}, now - 30 * 86400], "u3": [200, {"old": 1}]}
        check("310 cache fresh", vr.http_get_json("u1")[1] == {"old": 1} and s.n == 0)
        check("310 cache stale", vr.http_get_json("u2")[1] == {"new": 1} and s.n == 1)
        check("310 cache undated", vr.http_get_json("u3")[1] == {"new": 1} and s.n == 2)
        sleep, vr.time.sleep = vr.time.sleep, lambda s_: None
        try:
            vr._session = Sess(429)
            st, _ = vr.http_get_json("u4", retries=2)
        finally:
            vr.time.sleep = sleep
        check("310 failures never cached", st == 429 and "u4" not in vr.CACHE and vr._session.n == 2)
    finally:
        vr._session, vr.CACHE, vr.SLEEP_S, vr.requests = old

    # venue acronyms: printed in the container = match; spelled by its words = loose; else no match
    cvpr = "2022 IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR)"
    nips = "Advances in Neural Information Processing Systems 36"
    check("310 acronym printed", vr.journal_similarity("CVPR", cvpr) >= vr.JOURNAL_OK)
    for acr, full in (("NeurIPS", nips), ("NIPS", nips), ("PNAS", "Proceedings of the National Academy of Sciences"),
                      ("ICLR", "International Conference on Learning Representations")):
        sim = vr.journal_similarity(acr, full)
        check("310 acronym spelled " + acr, vr.JOURNAL_BAD <= sim, str(sim))
    check("310 wrong acronym", max(vr.journal_similarity("JAMA", "The Lancet"),
                                   vr.journal_similarity("ICML", cvpr)) < vr.JOURNAL_BAD)

    # preprint records, future years, unregistered DOI prefixes, DataCite authors
    pre = {"title": ["Accelerating motion planning via optimal transport"], "container-title": [],
           "issued": {"date-parts": [[2021]]}, "author": [{"family": "Le", "given": "An"}],
           "DOI": "10.1101/2021.01.01.000001", "type": "posted-content"}
    data = {"data": {"attributes": {"titles": [{"title": pre["title"][0]}], "publisher": "arXiv",
                                    "creators": [{"name": "Le, An", "familyName": "Le"}], "publicationYear": 2021}}}

    def net(url, timeout=None, retries=3):
        if "handles" in url:
            return (200, {"responseCode": 1}) if "10.48550" in url else (400, {"responseCode": 301})
        if "datacite" in url:
            return 200, data
        if "/works/10.1101" in url:
            return 200, {"message": dict(pre)}
        if "/works/10." in url:
            return 404, None
        if "/journals" in url:
            return 200, {"message": {"items": []}}
        if "crossref" in url:
            return 200, {"message": {"items": [dict(pre)]}}
        return 200, {"results": [], "esearchresult": {"idlist": []}}
    t, au = pre["title"][0], "Le, An"
    vr.http_get_json = net
    try:
        ref = _ref(title=t, authors=au, journal="NeurIPS", year=2023)
        r = vr.check_reference(ref)
        check("310 preprint record: venue unconfirmed", r["severity"] == "WARN"
              and any("VENUE_UNCONFIRMED" in i for i in r["issues"]), r["verdict"])
        check("310 preprint keeps cited venue", r["corrected"]["journal"] == "NeurIPS"
              and r["corrected"]["year"] == 2023, str(r["corrected"]))
        r = vr.check_reference(_ref(title=t, authors=au, journal="NeurIPS", year=2023, doi=pre["DOI"]))
        check("310 preprint DOI: venue unconfirmed", r["verdict"] == "VERIFIED_WARN", r["verdict"])
        r = vr.check_reference(_ref(title=t, authors=au, journal="bioRxiv", year=2093))
        check("310 future year", r["verdict"] == "IMPLAUSIBLE_YEAR" and r["severity"] == "ERROR", r["verdict"])
        r = vr.check_reference(_ref(title=t, authors=au, journal="NeurIPS", year=2023, doi="10.77771/kmd2gsa23f"))
        check("310 unregistered prefix is not an outage", r["verdict"] == "DOI_NOT_FOUND", r["verdict"])
        r = vr.check_reference(_ref(title=t, authors="Smith, J.; Jones, K.", journal="arXiv", year=2021,
                                    doi="10.48550/arxiv.2101.00001"))
        check("310 DataCite author check", r["verdict"] == "AUTHOR_MISMATCH", r["verdict"])
        r = vr.check_reference(_ref(title=t, authors=au, journal="arXiv", year=2021, doi="10.48550/arxiv.2101.00001"))
        check("310 DataCite match", r["verdict"] == "VERIFIED_DATACITE", r["verdict"])
    finally:
        vr.http_get_json = real

    # PubMed: words it does not index never enter the query; a misprint triggers a shorter one
    import sources as _s
    seen = []

    def pm(url, *a, **k):
        seen.append(vr.html.unescape(url).replace("%20", " ").replace("%5B", "[").replace("%5D", "]"))
        return 200, {"esearchresult": {"idlist": []}, "results": []}
    vr.http_get_json = pm
    try:
        _s.pubmed_search("Heterochromatin islands and their dynamic reorganization with three features", "Imai")
        check("310 pubmed stopwords", "their[ti]" not in seen[0] and "with[ti]" not in seen[0]
              and "heterochromatin[ti]" in seen[0], seen[0])
        check("310 pubmed second query", len(seen) == 2 and "imai[au]" in seen[1] and seen[1].count("[ti]") == 4,
              str(seen[1:]))
        seen.clear()
        _s.openalex_search("Heterochromatin islands and their dynamic reorganization", "Imai")
        check("310 openalex second query", len(seen) == 2 and "raw_author_name.search:imai" in seen[1], str(seen))
    finally:
        vr.http_get_json = real

    # volume, pages, first author and wording are compared as well
    rec = {"title": "Monitoring of long bridges with fibre sensors", "families": ["ito", "kato"], "volume": "21",
           "page": "1273-1296", "authors_full": ["Ito, K.", "Kato, R."], "container": "Eng. Struct."}
    base = dict(title=rec["title"], authors="Ito, K.; Kato, R.", year=2020, volume="21", pages="1273-96")
    for name, change, word in (("none", {}, ""), ("volume", {"volume": "12"}, "volume"),
                               ("pages", {"pages": "1373-1396"}, "pages"), ("start page only", {"pages": "1273"}, ""),
                               ("first author", {"authors": "Smith, J.; Kato, R."}, "first author"),
                               ("title", {"title": "Monitoring of short tunnels with fibre sensors"}, "title")):
        ref = _ref(**dict(base, **change))
        got = vr.field_differences(ref, rec, vr.match_scores(ref, rec))
        check("310 field differences: " + name, (len(got) == 1 and word in got[0]) if word else got == [], str(got))

    # printed entries
    import run_audit as ra
    for name, text, want in (
        ("vancouver subtitle", "Rodbell M. Metabolism of isolated fat cells. I. Effects of hormones on glucose "
         "metabolism and lipolysis. J Biol Chem. 1964; 239: 375-80.", {"journal": "J Biol Chem", "volume": "239"}),
        ("vancouver supplement", "Despres JP, Brun LD. The insulin resistance syndrome. Int J Obes. 1995; 19 Suppl 1: "
         "S76-86.", {"journal": "Int J Obes", "pages": "S76-86", "n_authors": 2}),
        ("vancouver book", "Halliwell B, Gutteridge JMC. Free Radicals in Biology and Medicine. 3rd ed. Oxford: "
         "Oxford University Press; 1998.", {"title": "Free Radicals in Biology and Medicine", "type": "book"}),
        ("springer", "Anosov, D.V.: Geodesic flows on closed manifolds. Proc. Steklov Math. Inst. 90 (1967)",
         {"title": "Geodesic flows on closed manifolds", "year": "1967", "volume": "90"}),
        ("harvard quoted", "Davis, E. (2008), \u201cColleges need clear paths\u201d, Journal of Higher Education, "
         "Vol. 12 No. 3, pp. 45-67.", {"title": "Colleges need clear paths", "journal": "Journal of Higher Education",
                                       "volume": "12", "issue": "3", "pages": "45-67"})):
        got = ra.parse_entry(text, 1)
        check("310 parse " + name, all(got.get(k) == v for k, v in want.items()), str({k: got.get(k) for k in want}))

    # missing python-docx -> one-line hint, exit 2; --help on the small utilities
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
    d = tempfile.mkdtemp()
    open(os.path.join(d, "p.docx"), "wb").close()
    code = ("import sys; sys.modules['docx']=None; sys.path.insert(0, %r); import verify_references as v; "
            "sys.exit(v.main([%r, '--offline']))" % (src, os.path.join(d, "p.docx")))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    check("310 docx hint", r.returncode == 2 and "pip install python-docx" in r.stderr
          and "Traceback" not in r.stderr, r.stderr[-200:])
    for tool in ("make_apa7.py", "check_clean.py"):
        r = subprocess.run([sys.executable, os.path.join(src, tool), "--help"], capture_output=True, text=True)
        check("310 --help " + tool, r.returncode == 0 and "usage" in r.stdout, r.stderr[-200:])


def test_v311_fixes():
    """Faults that the held-out evaluation of version 3.1.0 brought to light."""
    js = vr.journal_similarity
    # venue acronyms: known ones are expanded, unknown ones contradict nothing, known wrong ones still do
    check("311 WWW", js("WWW", "Proceedings of the ACM on Web Conference 2025") >= vr.JOURNAL_OK)
    check("311 KDD", js("KDD", "Proceedings of the 30th ACM SIGKDD Conference on Knowledge Discovery and Data Mining") >= vr.JOURNAL_OK)
    reg = lambda name: (0.4, "Quarterly Xylography", "") if name == "QXYZ" else (1.0, name, "1234-5678")
    check("311 unknown acronym", vr.unknown_acronym({"journal": "QXYZ"}, reg))
    check("311 acronym that is a journal title", not vr.unknown_acronym({"journal": "LEUKOS"}, reg))
    check("311 known wrong acronym", js("CVPR", "Journal of Applied Botany") < vr.JOURNAL_BAD)
    # bioRxiv preprints carry no container in Crossref
    pre = {"title": "A long enough title about cellulosome structure", "container": "", "containers": [], "type": "posted-content",
           "year": 2026, "families": ["minor"], "authors_full": ["Minor, C. M."], "doi": "10.64898/2026.02.05.704116"}
    ref = {"title": pre["title"], "authors": "C. M. Minor", "journal": "biorxiv", "year": 2026}
    check("311 bioRxiv cited as bioRxiv", vr.match_scores(ref, pre)["journal"] == 1.0 and not vr.venue_unconfirmed(ref, pre))
    ref["journal"] = "AISTATS"
    check("311 preprint cited as a conference", vr.venue_unconfirmed(ref, pre))
    pre["type"] = "journal-article"
    check("311 record without a venue", vr.venue_unconfirmed(ref, pre))
    # family and given name exchanged on the record
    rec = {"title": "The future of a demographic overachiever", "container": "Population and Development Review",
           "containers": ["Population and Development Review"], "year": 2011, "families": ["feng"], "authors_full": ["Feng, W."],
           "doi": "10.1/x", "type": "journal-article", "source": "crossref"}
    ref = {"title": rec["title"], "authors": "F. Wang", "journal": "Population and Development Review", "year": 2011}
    check("311 name order", not vr._author_disjoint(ref, rec) and vr.match_scores(ref, rec)["first_author"])
    check("311 name order, comma", not vr._author_disjoint(dict(ref, authors="Wang, F."), rec))
    check("311 other author", vr._author_disjoint(dict(ref, authors="G. Wang"), rec))
    # other authors in one index are no accusation while the other general index is silent
    keep = vr.multi_search, vr.cr_journal_registry
    sc = vr.match_scores(dict(ref, authors="G. Miller"), rec)
    agg = {"best": None, "chimera": (sc, rec), "closest": None, "answered": ["crossref"], "failed": ["openalex"],
           "found_in": [], "per_source": {}, "accepted": []}
    vr.multi_search = lambda *a, **k: agg
    r = vr.check_reference(vr._normalise_entry(dict(ref, authors="G. Miller", id="1"), 1))
    check("311 chimera during an outage", r["verdict"] == "LOOKUP_INCOMPLETE" and r["severity"] == "WARN", r["verdict"])
    agg.update(answered=["crossref", "openalex"], failed=[])
    r = vr.check_reference(vr._normalise_entry(dict(ref, authors="G. Miller", id="1"), 1))
    check("311 chimera, both answered", r["verdict"] == "AUTHOR_MISMATCH" and r["severity"] == "ERROR", r["verdict"])
    rec.update(doi="", container="Rothamsted Repository (Rothamsted)", containers=["Rothamsted Repository (Rothamsted)"])
    r = vr.check_reference(vr._normalise_entry(dict(ref, authors="G. Miller", id="1"), 1))
    check("311 other authors on a repository record", r["severity"] == "WARN", r["verdict"])
    rec.update(doi="10.1/x", container="Population and Development Review", containers=["Population and Development Review"])
    check("311 institution as author", vr.weak_author_evidence({"authors": "World Health Organization"}, rec)
          and not vr.weak_author_evidence({"authors": "G. Miller", "title": rec["title"]}, rec))
    check("311 one-word title", vr.weak_author_evidence({"authors": "Brown, G. H.", "title": "Photochromism"}, rec))
    # a paper missing from both indexes, cited from a venue that registers no DOIs
    agg.update(chimera=None)
    vr.cr_journal_registry = lambda *a, **k: (0.0, None, None)
    r = vr.check_reference(vr._normalise_entry(dict(ref, journal="OSDI", id="1"), 1))
    check("311 USENIX venue", r["verdict"] == "UNVERIFIABLE_TYPE" and r["severity"] == "WARN", r["verdict"])
    r = vr.check_reference(vr._normalise_entry(dict(ref, journal="Journal of Imaginary Results", id="1"), 1))
    check("311 other unknown venue", r["verdict"] == "NOT_FOUND_ANYWHERE" and r["severity"] == "ERROR", r["verdict"])
    vr.multi_search, vr.cr_journal_registry = keep
    # initials decide when a family name is shared by chance
    rec = {"families": ["tong", "mehfooz", "zhang"], "authors_full": ["Tong, M.", "Mehfooz, F.", "Zhang, S."]}
    check("311 shared family name, other initial",
          vr._author_disjoint({"authors": "Michael Zhang; Jennifer Liu; Robert Chen"}, rec)
          and not vr._author_disjoint({"authors": "Shu Zhang; Jennifer Liu; Robert Chen"}, rec)
          and not vr._author_disjoint({"authors": "Zhang, S.; Liu, J.; Chen, R."}, rec)
          and not vr._author_disjoint({"authors": "Michael Zhang"}, rec))
    check("311 openRxiv prefix", vr.prefix_hint_conflict("bioRxiv", "10.64898/2026.02.04.1") is None
          and vr.prefix_hint_conflict("bioRxiv", "10.1016/j.x.2020.1") is not None)
    # single words replaced in the title, and authors left out
    t = "Artificial intelligence in ovarian management: a systematic review and meta-analysis"
    check("311 replaced word", vr.title_word_changes(t.replace("review", "survey"), t) == ("survey", "review"))
    check("311 spelling variants", vr.title_word_changes("Modelling of real time colour effects in cells", "Modeling of real-time color effect in cells") is None
          and vr.title_word_changes("A short title", "A short title: with a subtitle") is None)
    sc = {"title": 1.0}
    rec = {"title": t, "families": ["liu", "jiang", "wu"], "authors_full": ["Liu, H.", "Jiang, D.", "Wu, B."]}
    d = lambda au: " ".join(vr.field_differences({"title": t, "authors": au}, rec, sc))
    check("311 authors left out", "names 2 authors" in d("H. Liu; B. Wu") and not d("H. Liu; D. Jiang; et al.") and not d("Liu, H.; Jiang, D.; Wu, B."))
    # printed styles that the plain-text parser misread
    import refinput
    g = lambda x: refinput.parse_text(x)[0]
    e = g("Hall R.B. and Ruiz-Diaz J. (1999): Generalized elasticity. - J. Thermal Stresses, vol.22, No.4, pp.451-470.")
    check("311 'Title. - Journal, vol.22'", (e["journal"], e["volume"], e["issue"], e["pages"]) == ("J. Thermal Stresses", "22", "4", "451-470")
          and e["authors"] == "Hall, R.B.; Ruiz-Diaz, J.", str(e))
    e = g("Durand, J.K. and Baldwin, A.S. (2017) Targeting kinases for therapy. Adv. Protein Chem. Struct. Biol. 107, 77-115.")
    check("311 abbreviated journal", e["title"] == "Targeting kinases for therapy" and e["journal"] == "Adv. Protein Chem. Struct. Biol.", str(e))
    e = g("Nakane, R. and Ezawa, H. (eds.) (2007) Collected Correspondence, Vol. III. Misuzu Shobo, Tokyo, p. 952.")
    check("311 volume of a book", e["type"] == "other" and e["title"].endswith("Vol III"), str(e))
    check("311 ibid", not g("Ibid (1953): New aspects of convection. Trans. Am. Soc. Eng., vol.75, pp.12-19.").get("authors"))


def test_v312_fixes():
    """Faults found on the first contact of version 3.1.1 with the confirmation sets."""
    import refinput
    g = lambda x: refinput.parse_text(x)[0]
    au = lambda x: g(x)["authors"]
    check("312 parentheses in a DOI", vr.DOI_FIND_RE.search("doi: https://doi.org/10.1016/S0300-9572(03)00037-6.").group(0).rstrip(".")
          == "10.1016/S0300-9572(03)00037-6" and vr.DOI_FIND_RE.search("(see 10.1000/abc-1)").group(0) == "10.1000/abc-1")
    e = g("Mazer SP, Bai D, et al. Reverse CPR: a pilot study. Resuscitation. 2003;57(3):279-85. doi: 10.1016/S0300-9572(03)00037-6.")
    check("312 such a DOI in a printed entry", e["doi"] == "10.1016/s0300-9572(03)00037-6" and e["authors"] == "Mazer, SP; Bai, D", str(e))
    check("312 full given names", au("Ortner, Sherry B. (1984). Theory in Anthropology. Society and History, 26(1), 126-166.") == "Ortner, Sherry B.")
    check("312 first author inverted", au("Barnes, Douglas F., Kerry Krutilla y William Hyde (2004), The Urban Transition. Nueva York, Banco Mundial.")
          == "Barnes, Douglas F.; Krutilla, Kerry; Hyde, William")
    check("312 all authors inverted", au("Thomson, Elizabeth, McDonald, Elaine y Bumpass, Larry L. (1990). Fertility desires. Demography, 27(4), 579-588.")
          == "Thomson, Elizabeth; McDonald, Elaine; Bumpass, Larry L")
    check("312 initials first", au("H. J. Kharat, K. P. Kakde, and M. D. Shrisat (2007). Polymer films. Polymer, 18, 397.") == "Kharat, H. J.; Kakde, K. P.; Shrisat, M. D.")
    check("312 hyphenated initials", au("Kwon M-J, Kim E-H. Optimizing resuscitation. Anesth Analg. 2017;124(2):520-3.") == "Kwon, M-J; Kim, E-H")
    check("312 institutions stay whole", au("Ministry of Education (2014). People and culture. Taipei: MOE.") == "Ministry of Education"
          and au("Smith, J., & Lee, K. (2014). A title. Journal X, 1(2), 3-4.") == "Smith, J.; Lee, K.")
    check("312 month is no journal", not g("Milton, S. 2018. Refugees long for home. Al Jazeera. November 12.").get("journal"))
    check("312 reprint year", g("De Certeau, M. (2006 [1975]). La escritura de la historia. Mexico: UIA.").get("year") == "2006")
    rev = {"doi": "10.1/r", "type": "journal-article", "container": "Region y Sociedad", "containers": ["Region y Sociedad"], "families": ["vasquez"]}
    book = {"title": "Como negocian las mujeres sus derechos en el mundo", "authors": "Petchesky, R.", "type": "other", "raw": "x"}
    check("312 review of the book cited", vr.weak_author_evidence(book, rev) and not vr.weak_author_evidence(dict(book, type="journal", journal="J"), rev))
    check("312 aggregator is no venue", vr.is_repository_copy({"container": "zbMATH Open"}) and not vr.is_repository_copy({"container": "Mathematics"}))
    check("312 acronym inside a longer name", vr.journal_similarity("CHI Extended Abstracts", "Extended Abstracts of the 2023 CHI Conference on Human Factors") >= vr.JOURNAL_OK
          and vr.journal_similarity("Journal of Chemistry", "Journal of Medicinal Chemistry") < 0.9)
    rec = {"families": ["tong", "zhang", "initiative"], "authors_full": ["Tong, M.", "Zhang, S.", "the Neuroimaging Initiative"]}
    check("312 initials beside a group author", vr._author_disjoint({"authors": "Michael Zhang; Jennifer Liu; Robert Chen"}, rec))


def test_v320_fixes():
    """Repairs made after the third set of printed references (31 false alarms in 240)."""
    import refinput
    import run_audit
    import sources
    g = lambda x: refinput.parse_text(x)[0]
    # letters outside a-z were deleted before two titles were compared
    uk = "Європейські стандарти забезпечення якості вищої освіти"
    check("320 a Cyrillic title equals itself", vr.title_similarity(uk, uk) == 1.0 and len(vr.norm_text(uk)) > 40, vr.norm_text(uk))
    check("320 two Cyrillic titles differ", vr.title_similarity(uk, "Історія української літератури двадцятого століття") < vr.TITLE_WEAK)
    check("320 a Chinese title keeps its characters", vr.norm_text("濕地環境教育") == "濕地環境教育" and vr.text_length("濕地環境教育") == 18)
    check("320 letters without decomposition", vr.norm_text("Yıldız Øster Łódź Straße") == "yildiz oster lodz strasse", vr.norm_text("Yıldız Øster Łódź Straße"))
    check("320 the query keeps the original script", vr.query_text(uk).startswith("європейські") and vr.query_text("β-carotene and vision").strip() == "carotene and vision",
          vr.query_text("β-carotene and vision"))
    check("320 Cyrillic author list", vr.cited_families("Луговий, В.І., Регейло, І.Ю.") == ["luhovyi", "reheilo"], str(vr.cited_families("Луговий, В.І., Регейло, І.Ю.")))
    check("320 romanizations agree", vr._loose("lokshyna") == vr._loose("lokshina"))
    check("320 family name printed first", vr.cited_families("Thomson, Elizabeth; McDonald, Elaine") == ["thomson", "mcdonald"])
    # languages
    check("320 language of a title", vr.not_english(uk) and vr.not_english("La escritura de la historia") and not vr.not_english("The writing of history")
          and not vr.not_english("Nature"))
    check("320 title with its translation", vr.split_translation("Yevropa osvity [The Europe of education]") == ["Yevropa osvity", "The Europe of education"]
          and vr.split_translation("A title [sic]") == ["A title [sic]"])
    # titles
    check("320 a fragment is no short form", vr.title_similarity("Nature and Function", "Nature and functions of autoantibodies in health") < vr.TITLE_STRONG)
    check("320 a missing subtitle still is", vr.title_similarity("The structure of scientific revolutions", "The structure of scientific revolutions: fiftieth anniversary edition") >= vr.TITLE_STRONG)
    check("320 leading words abbreviated", vr.journal_similarity("Transp Res Rec", "Transportation Research Record: Journal of the Transportation Research Board") >= vr.JOURNAL_OK)
    # sources that cannot contradict a venue
    check("320 repository by source type", vr.is_repository_copy({"container": "AVESIS", "source_type": "repository"})
          and not vr.is_repository_copy({"container": "Ecology", "source_type": "journal"}))
    check("320 proceedings series", vr.venue_unconfirmed({"journal": "International Conference on Applied Physics"}, {"container": "Journal of Physics: Conference Series"}))
    # books
    book = {"title": "Microwave molecular spectra and the structure of small molecules", "authors": "Gordy, W.; Cook, R.L.", "type": "other", "venue_is_publisher": True, "journal": "Wiley, New York"}
    check("320 books share titles", vr.weak_author_evidence(book, {"families": ["smith"], "doi": "10.1/y", "container": "J"})
          and not vr.weak_author_evidence(dict(book, doi="10.1/x"), {"families": ["smith"], "doi": "10.1/y", "container": "J"}))
    # template text in the author field
    check("320 placeholder authors", vr.placeholder_authors("Jane Doe; John Doe") and vr.placeholder_authors("Firstname Lastname and Another Author")
          and not vr.placeholder_authors("Doe, J.; Smith, A. et al."))
    # when silence is weak evidence, and when it is not
    silent = {"title": "Vplyv temperatury na vlastyvosti", "journal": "Naukovi zapysky", "year": "2015"}
    check("320 silence on an unregistered foreign journal", bool(vr.coverage_gap(silent, 0.1)) and not vr.coverage_gap(silent, 1.0))
    check("320 silence on an English article", not vr.coverage_gap({"title": "Deep learning for wetlands", "journal": "Journal of Wetland AI", "year": "2021"}, 0.1))
    # entries printed without a title
    e = g("S. Kirkpatrick, C.D. Gelatt, M.P. Vecchi, Science 220, 671 (1983).")
    check("320 physics style without title", (e["journal"], e["volume"], e["pages"], e["year"], e.get("title") or "") == ("Science", "220", "671", "1983", ""), str(e))
    rec = {"title": "Optimization by simulated annealing", "families": ["kirkpatrick", "gelatt", "vecchi"], "container": "Science", "containers": ["Science"],
           "volume": "220", "page": "671-680", "year": 1983, "doi": "10.1126/science.220.4598.671"}
    keep = sources.crossref_search
    try:
        sources.crossref_search = lambda *a, **k: ("ok", [rec])
        check("320 found by its coordinates", (vr.coordinate_search(e)[1] or {}).get("doi") == rec["doi"])
        check("320 not with another first page", vr.coordinate_search(dict(e, pages="672"))[1] is None)
        check("320 not with another first author", vr.coordinate_search(dict(e, authors="Smith, A."))[1] is None)
    finally:
        sources.crossref_search = keep
    check("320 access notes are no title", "Available" not in str(g("Petrenko, O. (2012). Quality of education. Osvita, 4(2), 11-19. Available at: http://x.org/a").get("pages")))


def test_v330_fixes():
    """Repairs made after the second confirmation set of records (5 false alarms in 120)."""
    import refinput
    ref = {"title": "Spherical Message Passing for 3D Molecular Graphs", "authors": "Yi Liu; Limei Wang", "journal": "ICLR", "year": "2022"}
    keep = vr.http_get_json
    try:
        vr.http_get_json = fake_http_get_json
        st, m = vr.last_witness(ref)
        check("330 OpenReview confirms a conference paper", st == "ok" and m and m["container"] == "ICLR 2022 Poster" and m["year"] == 2022, str(m))
        check("330 the venue named by OpenReview is read", m["containers"] == ["ICLR"], str(m["containers"]))
        check("330 a conference that does not exist", vr.check_reference(dict(ref, id="1", journal="Workshop on Low-Resource Language Processing"))["verdict"]
              in ("JOURNAL_MISMATCH", "LOOKUP_INCOMPLETE"))
        check("330 not under other authors", vr.last_witness(dict(ref, authors="Jane Smith; Bo Chen")) == ("ok", None))
        check("330 not under another title", vr.last_witness(dict(ref, title="Spherical Convolution for Protein Graphs")) == ("ok", None))
        check("330 no answer is no silence", vr.last_witness(dict(ref, title="A question left unanswered by the server"))[0] == "error")
    finally:
        vr.http_get_json = keep
    e = refinput.parse_text("Ireland, M. J., Merand, A., ten Brummelaar, T. A., et al. 2008, in SPIE Conf. Ser., 7013, 701324")[0]
    check("330 a container is no title", not e.get("title") and (e["journal"], e["volume"], e["pages"]) == ("SPIE Conf. Ser.", "7013", "701324"), str(e))
    cited = {"title": "Improved ensemble performance for genomic prediction in maize", "authors": "S. Tomura; O. M. Powell; M. J. Wilkinson; J. Lefevre; M. Cooper", "year": "2026"}
    rec = {"title": "Optimisation of weighted ensembles of genomic prediction models", "families": ["tomura", "powell", "wilkinson", "lefvre", "cooper"],
           "year": 2026, "type": "posted-content", "container": ""}
    g = lambda x: refinput.parse_text(x)[0]
    e = g(r'G\"{u}ne\c{s} F, \"{O}zkaya U. Multiobjective FET modeling with swarms. Turk J Electr Eng Co 2012; 20: 353--365.')
    check("330 LaTeX accents in a printed list", e["authors"] == "Gunes, F; Ozkaya, U" and e["pages"] == "353-365", str(e))
    e = g("Singer M, Deutschman CS. The Third International Consensus De\ufb01 nitions for Sepsis. JAMA. 2016;315:801-10")
    check("330 a ligature torn from its word", "Definitions" in e["title"], e["title"])
    e = g("Roy G. Soto, Eugene S. Fu. Acute pain management for patients undergoing thoracotomy. Ann Thorac Surg. 2003 Apr;75(4):1349-57.")
    check("330 full given names", e["authors"] == "Soto, RG; Fu, ES" and e["title"].startswith("Acute pain"), str(e))
    e = g("Yun Xie, Song Cao, Hui Dong, Qingyun Li. Effect of immunoglobulin therapy on severe pneumonia. J Infect. 2020;81(2):318-356.")
    check("330 names in two words", e["authors"] == "Xie, Y; Cao, S; Dong, H; Li, Q", str(e))
    e = g(r"Stefano, S.; Filippo, M.; Piero, S. \textit{J. Org. Chem. }\textbf{1996}, \textit{61}, 3183-3186.")
    check("330 chemistry style without title", (e["authors"], e["journal"], e["volume"], e["pages"]) == ("Stefano, S.; Filippo, M.; Piero, S.", "J. Org. Chem.", "61", "3183-3186"), str(e))
    check("330 a long title cut short, with a misprint",
          vr.title_similarity("Symposium: carbohydrate methodology, metabolism, and nutritional implications in dairy cattle",
                              "SYMPOSIUM: CARBOHYDRATE METHODOLOGY, METABOLISM, AND NUTRITIONAL IMPLICATIONS IN DAIRY CAlTLE Methods for Dietary Fiber") >= vr.TITLE_STRONG)
    f = lambda j: bool(vr.coverage_gap({"title": "Dominance pattern in free grazing zebu cattle", "journal": j, "year": "1996"}, 0.2))
    check("330 an abbreviation the registry does not know", f("Ind J Anim Prod Manag") and f("Myrmecol News") and not f("Journal of Cattle Dominance"))
    check("330 institutions in the plural", bool(vr.INSTITUTION_RE.search("Centers for Disease Control and Prevention (CDC)")))
    check("330 a retitled preprint", "another title" in vr._not_comparable(cited, rec))
    check("330 an invented title under a real preprint DOI", not vr._not_comparable(dict(cited, title="Prompt for reasoning"), rec))
    check("330 not in a journal, not by others", not vr._not_comparable(cited, dict(rec, type="journal-article", container="Heredity", containers=["Heredity"]))
          and not vr._not_comparable(dict(cited, authors="A. Smith; B. Jones; C. Brown; D. Green; E. White"), rec))


def main():
    args = vr.fix_argv(sys.argv[1:])
    live = "--live" in args
    print("test_verifier -- offline self-test of verify_references v%s" % vr.__version__)
    vr.QUIET = True
    vr.SLEEP_S = 0.0
    test_pure()
    test_loader()
    test_scenarios()
    test_v3_scenarios()
    test_v3_outputs()
    test_v301_fixes()
    test_cross_and_outputs()
    test_v303_fixes()
    test_v310_fixes()
    test_v311_fixes()
    test_v312_fixes()
    test_v320_fixes()
    test_v330_fixes()
    if live:
        test_live()
    total = PASS + FAIL
    print("\nRESULT: %d/%d checks passed%s" % (PASS, total, "" if FAIL == 0 else "  --  %d FAILED" % FAIL))
    if FAILURES:
        print("Failed checks:")
        for f in FAILURES:
            print("  - " + f)
        return 1
    print("The ruler is straight: verdict logic, matchers, loader, CSV and fixer all OK.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
