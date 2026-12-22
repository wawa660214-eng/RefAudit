#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sources.py -- secondary bibliographic sources for verify_references.py

Crossref is the primary registry, but a large share of real literature is
either missing from Crossref or indexed there with poor metadata (books,
conference papers, older biomedical articles, non-English venues).  A
reference that Crossref cannot find is therefore *not* proof of fabrication.
This module adds two independent indexes so that "not found" can be stated
as a multi-source consensus:

  * OpenAlex  (https://api.openalex.org)        -- all disciplines, ~250 M works
  * PubMed    (https://eutils.ncbi.nlm.nih.gov) -- biomedicine and life sciences

Every accessor returns a *normalised metadata dict* with the same keys that
verify_references.cr_extract() produces, so the matching and verdict code is
source-agnostic:

    title, container, containers, short_container, year, families, doi,
    type, issn, volume, issue, page, publisher, source

Each search function returns ``(status, [meta, ...])`` where ``status`` is
``"ok"`` (the query ran; the list may be empty) or ``"error"`` (network
failure, quota exhausted, HTTP error).  The distinction matters: an empty
result from a source that answered is evidence; a failed source is not, and
callers must never treat it as "not found".

All HTTP goes through verify_references.http_get_json (looked up at call time)
so that caching, polite headers and the offline test fixtures apply uniformly.
"""

import os
import re
from urllib.parse import quote

OPENALEX = "https://api.openalex.org"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"

# Optional credentials (both services work without them, with lower quotas).
OPENALEX_KEY = os.environ.get("OPENALEX_API_KEY", "")
NCBI_KEY = os.environ.get("NCBI_API_KEY", "")

SOURCE_NAMES = ("crossref", "openalex", "pubmed")


def _vr():
    import verify_references as vr  # late import: avoids a circular import
    return vr


def _get(url):
    return _vr().http_get_json(url)


def _q(s):
    return quote(str(s), safe="")


def _family_from_display(name):
    """'John A. Smith' -> 'smith';  'Smith, John' -> 'smith';  'van der Berg' kept last token."""
    vr = _vr()
    if not name:
        return ""
    s = vr.strip_accents(str(name)).strip()
    if re.search(r"[\u3040-\u9fff\uac00-\ud7af]", s):        # a Chinese, Japanese or Korean name in its own script
        return re.sub(r"[\s,]", "", s).lower()
    if "," in s:
        s = s.split(",")[0]
        toks = re.findall(r"[A-Za-z][A-Za-z'\-]+", s)
        return toks[-1].lower() if toks else ""
    toks = re.findall(r"[A-Za-z][A-Za-z'\-]*", s)
    toks = [t for t in toks if not (len(t) <= 2 and t[0].isupper() and (len(t) == 1 or t[1].isupper()))] or toks
    return toks[-1].lower() if toks else ""


def _family_from_pubmed(name):
    """PubMed esummary author 'Smith JA' / 'van der Berg H' -> 'smith' / 'berg'."""
    vr = _vr()
    s = vr.strip_accents(str(name or "")).strip()
    toks = s.split()
    if len(toks) >= 2 and re.fullmatch(r"[A-Z]{1,4}", toks[-1]):
        toks = toks[:-1]
    toks = [t for t in toks if re.match(r"[A-Za-z]", t)]
    return toks[-1].lower() if toks else ""


def _apa_from_display(name):
    """'John Andrew Smith' -> 'Smith, J. A.'"""
    vr = _vr()
    s = str(name or "").strip()
    if "," in s:
        fam, giv = [t.strip() for t in s.split(",", 1)]
        return vr.format_author(fam, giv)
    toks = s.split()
    if len(toks) < 2:
        return s
    # keep lower-case particles with the family name (van, de, von, da ...)
    k = len(toks) - 1
    while k > 1 and toks[k - 1].islower():
        k -= 1
    return vr.format_author(" ".join(toks[k:]), " ".join(toks[:k]))


def _apa_from_pubmed(name):
    """'Smith JA' -> 'Smith, J. A.'"""
    toks = str(name or "").split()
    if len(toks) >= 2 and re.fullmatch(r"[A-Z]{1,4}", toks[-1]):
        return "%s, %s" % (" ".join(toks[:-1]), " ".join(c + "." for c in toks[-1]))
    return str(name or "")


# --------------------------------------------------------------------------
# OpenAlex
# --------------------------------------------------------------------------
_OA_SELECT = ("id,doi,display_name,publication_year,type,authorships,"
              "primary_location,biblio")


def _oa_url(path_and_query):
    url = OPENALEX + path_and_query
    if OPENALEX_KEY:
        url += ("&" if "?" in url else "?") + "api_key=" + _q(OPENALEX_KEY)
    return url


def openalex_extract(w):
    """Flatten an OpenAlex work object into the common metadata dict."""
    vr = _vr()
    loc = (w.get("primary_location") or {})
    src = (loc.get("source") or {})
    container = src.get("display_name") or ""
    fams, full = [], []
    for a in w.get("authorships") or []:
        nm = ((a.get("author") or {}).get("display_name")) or a.get("raw_author_name")
        f = _family_from_display(nm)
        if f:
            fams.append(f)
            full.append(_apa_from_display(nm))
    bib = w.get("biblio") or {}
    fp, lp = bib.get("first_page"), bib.get("last_page")
    page = "%s-%s" % (fp, lp) if fp and lp and fp != lp else (fp or "")
    issn = src.get("issn") or []
    return {
        "title": w.get("display_name") or w.get("title") or "",
        "container": container,
        "containers": [container] if container else [],
        "short_container": [],
        "year": w.get("publication_year"),
        "families": fams,
        "doi": vr.norm_doi(w.get("doi") or ""),
        "type": w.get("type") or "",
        "issn": ",".join(issn) if isinstance(issn, list) else str(issn or ""),
        "volume": bib.get("volume"),
        "issue": bib.get("issue"),
        "page": page,
        "publisher": src.get("host_organization_name") or "",
        "authors_full": full,
        "source": "openalex",
        "romanized": any(vr._NON_LATIN_RE.search(str((a.get("author") or {}).get("display_name") or "") + str(a.get("raw_author_name") or ""))
                         for a in w.get("authorships") or []),
        "source_type": src.get("type") or "",
        "openalex_id": w.get("id") or "",
    }


def openalex_get_doi(doi):
    """Singleton lookup by DOI (free of charge in the OpenAlex pricing model)."""
    st, data = _get(_oa_url("/works/doi:" + _q(doi)))
    if st == 200 and data:
        return "ok", openalex_extract(data)
    if st == 404:
        return "ok", None
    return "error", None


# Words PubMed does not index (NLM stopword list).  Joined by AND with a [ti] tag they make
# the whole query return nothing; until v3.0.3 that hid most works whose title contains
# "with", "their", "from" and the like.
PUBMED_STOPWORDS = set("""a about again all almost also although always among an and another any are as at be
because been before being between both but by can could did do does done due during each either enough especially
etc for found from further had has have having here how however i if in into is it its itself just kg km made
mainly make may mg might ml mm most mostly must nearly neither no nor obtained of often on our overall perhaps
pmid quite rather really regarding seem seen several should show showed shown shows significantly since so some
such than that the their theirs them then there therefore these they this those through thus to upon use used
using various very was we were what when which while with within without would""".split())


def _key_words(norm_title, n=4):
    """The n longest content words of a title, in title order ([] if fewer than three)."""
    ws = [w for w in dict.fromkeys(norm_title.split()) if len(w) > 3 and w not in PUBMED_STOPWORDS]
    top = set(sorted(ws, key=len, reverse=True)[:n])
    return [w for w in ws if w in top] if len(ws) >= 3 else []


def openalex_search(title, first_author=None, rows=5):
    """Title search through the `title.search` filter (a list request)."""
    vr = _vr()
    t = vr.query_text(title)[:200]
    if vr.text_length(title) < 8:
        return "ok", []
    flt = "title.search:" + _q(t)
    url = _oa_url("/works?per-page=%d&filter=%s&select=%s" % (rows, flt, _OA_SELECT))
    st, data = _get(url)
    if st != 200 or data is None:
        return "error", []
    items = [openalex_extract(w) for w in (data.get("results") or [])]
    if not items and first_author:
        # v3.1.0: the filter needs every word, so one misprint in the citation hides the work;
        # ask again with four long title words and the first author
        few = _key_words(t)
        if few:
            url = _oa_url("/works?per-page=%d&filter=title.search:%s,raw_author_name.search:%s&select=%s"
                          % (rows, _q(" ".join(few)), _q(vr.norm_text(first_author)), _OA_SELECT))
            st, data = _get(url)
            if st != 200 or data is None:
                return "error", []
            items = [openalex_extract(w) for w in (data.get("results") or [])]
    return "ok", items


# --------------------------------------------------------------------------
# PubMed (NCBI E-utilities)
# --------------------------------------------------------------------------
def _eu_url(path_and_query):
    url = EUTILS + path_and_query + "&retmode=json&tool=refcheck"
    if NCBI_KEY:
        url += "&api_key=" + _q(NCBI_KEY)
    return url


def pubmed_extract(rec):
    vr = _vr()
    fams = [_family_from_pubmed(a.get("name")) for a in rec.get("authors") or []
            if a.get("authtype", "Author") == "Author"]
    fams = [f for f in fams if f]
    full = [_apa_from_pubmed(a.get("name")) for a in rec.get("authors") or []
            if a.get("authtype", "Author") == "Author" and a.get("name")]
    doi = ""
    for aid in rec.get("articleids") or []:
        if aid.get("idtype") == "doi":
            doi = vr.norm_doi(aid.get("value"))
    year = vr.extract_year(rec.get("pubdate") or rec.get("epubdate") or "")
    journal_full = rec.get("fulljournalname") or ""
    abbr = rec.get("source") or ""
    return {
        "title": re.sub(r"\.$", "", rec.get("title") or ""),
        "container": journal_full or abbr,
        "containers": [c for c in (journal_full, abbr) if c],
        "short_container": [abbr] if abbr else [],
        "year": year,
        "families": fams,
        "doi": doi,
        "type": "journal-article",
        "issn": rec.get("issn") or rec.get("essn") or "",
        "volume": rec.get("volume"),
        "issue": rec.get("issue"),
        "page": rec.get("pages"),
        "publisher": "",
        "authors_full": full,
        "source": "pubmed",
        "pmid": str(rec.get("uid") or ""),
    }


def pubmed_search(title, first_author=None, rows=5):
    vr = _vr()
    t = vr.norm_text(title)
    words = [w for w in t.split() if len(w) > 2 and w not in PUBMED_STOPWORDS and w not in vr.STOPWORDS][:14]
    if len(words) < 2:
        return "ok", []
    term = " AND ".join(w + "[ti]" for w in words)
    st, data = _get(_eu_url("/esearch.fcgi?db=pubmed&retmax=%d&term=%s" % (rows, _q(term))))
    if st != 200 or data is None:
        return "error", []
    ids = ((data.get("esearchresult") or {}).get("idlist")) or []
    few = _key_words(t)
    if not ids and first_author and few:       # second, shorter query, as for OpenAlex (v3.1.0)
        term = " AND ".join([w + "[ti]" for w in few] + [vr.norm_text(first_author) + "[au]"])
        st, data = _get(_eu_url("/esearch.fcgi?db=pubmed&retmax=%d&term=%s" % (rows, _q(term))))
        if st != 200 or data is None:
            return "error", []
        ids = ((data.get("esearchresult") or {}).get("idlist")) or []
    if not ids:
        return "ok", []
    st, data = _get(_eu_url("/esummary.fcgi?db=pubmed&id=" + ",".join(ids)))
    if st != 200 or data is None:
        return "error", []
    res = data.get("result") or {}
    out = [pubmed_extract(res[u]) for u in res.get("uids", []) if u in res]
    return "ok", out


# --------------------------------------------------------------------------
# Crossref adapter (keeps the uniform (status, items) contract)
# --------------------------------------------------------------------------
def crossref_search(title, first_author=None, rows=5):
    vr = _vr()
    url = (vr.CROSSREF + "/works?rows=%d&query.bibliographic=%s" % (rows, _q(str(title)[:250])))
    if first_author:
        url += "&query.author=" + _q(first_author)
    url += ("&select=DOI,title,container-title,short-container-title,issued,author,"
            "type,ISSN,volume,issue,page,publisher")
    st, data = _get(url)
    if st != 200 or data is None:
        return "error", []
    items = []
    for it in (data.get("message", {}).get("items", []) or []):
        m = vr.cr_extract(it)
        m["source"] = "crossref"
        items.append(m)
    return "ok", items


# --------------------------------------------------------------------------
# OpenReview: asked only before an accusation (v3.3.0)
# --------------------------------------------------------------------------
# ICLR, ICML, NeurIPS and similar meetings give many papers no DOI, so neither Crossref nor OpenAlex
# holds all of them.  OpenReview carries their submissions and a mirror of DBLP.  Like PubMed it can
# confirm a work; its silence proves nothing beyond what the general indexes have said.
OPENREVIEW = ("https://api.openreview.net", "https://api2.openreview.net")      # papers up to 2023; since 2023


def openreview_extract(note):
    vr = _vr()
    c = {k: (v.get("value") if isinstance(v, dict) else v) for k, v in (note.get("content") or {}).items()}
    names = [str(a.get("fullname") or "") if isinstance(a, dict) else str(a) for a in c.get("authors") or [] if a]
    names = [n for n in names if n and n.lower() != "anonymous"]
    ms = note.get("pdate") or note.get("cdate") or note.get("tcdate")
    year = vr.extract_year(str(c.get("venue") or "")) or (1970 + int(ms / 31556952000) if isinstance(ms, (int, float)) else None)
    # 'ICLR 2022 Poster' names a venue; 'CoRR 2021' and 'Submitted to ICLR 2022' say nothing about publication
    venue = str(c.get("venue") or "")
    named = [] if re.search(r"corr\b|arxiv|submitted|submission|withdrawn|reject|under review", venue, re.I) else \
        [re.sub(r"\s*\b((19|20)\d\d|poster|oral|spotlight|notable.*|conference paper|accept\w*|regular|main|track|datasets and benchmarks.*)\b\W*", " ", venue, flags=re.I).strip()]
    return {"title": str(c.get("title") or ""), "container": venue, "containers": [n for n in named if n],
            "short_container": [], "year": year, "families": [f for f in map(_family_from_display, names) if f], "doi": "",
            "type": "proceedings-article", "issn": "", "volume": None, "issue": None, "page": "", "publisher": "",
            "authors_full": [_apa_from_display(n) for n in names], "source": "openreview",
            "url": "https://openreview.net/forum?id=" + str(note.get("forum") or note.get("id") or "")}


def openreview_search(title, rows=5):
    vr = _vr()
    out = []
    for base in OPENREVIEW:
        st, data = _get("%s/notes/search?term=%s&content=all&group=all&source=forum&limit=%d" % (base, _q(vr.query_text(title)[:200]), rows))
        if st != 200 or data is None:
            return "error", out
        out += [openreview_extract(n) for n in data.get("notes") or []]
    return "ok", out


SEARCHERS = {
    "crossref": crossref_search,
    "openalex": openalex_search,
    "pubmed": pubmed_search,
}
