#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_references.py  v3.1  --  Reference forensic checker for fabricated ("hallucinated")
                                  and erroneous citations

v3.0 adds multi-source verification (Crossref + OpenAlex + PubMed), a
LIKELY_FABRICATED verdict for references that no responding index can find,
an AUTHOR_MISMATCH verdict for chimeric references (real title, invented
authors), corrected-record output (--fix writes the registry's metadata, not
just the DOI; --apa renders a corrected APA 7 list) and plain-text / BibTeX /
.docx input.

Detects, per reference:
  * fake / dead DOIs           (Crossref 404 + doi.org handle 404  => DOI does not exist at all)
  * hijacked / wrong DOIs      (DOI exists but points to a DIFFERENT paper)
  * forged / incorrect journal (title+authors match, but the journal you cite is NOT
                                where the paper was actually published; plus the cited
                                journal name is checked against the Crossref journal
                                registry -- unregistered names are flagged as possibly
                                fabricated journals)
  * retractions / withdrawals / expressions of concern
                               (Crossref update/retraction records, which now include
                                the Retraction Watch database)
  * ghost references           (not enough metadata to ever verify)
  * orphan citations           (numbers cited in the manuscript with no reference
                                entry, and entries never cited -- needs --manuscript)
  * duplicates, bad years, placeholder DOIs, publisher-prefix inconsistencies
  * missing DOIs               (searches Crossref bibliographically and SUGGESTS the
                                correct DOI so you can back-fill it)

Usage (all three files in the same folder):
    # 1) install the one dependency
    pip install requests

    # 2) calibrate the ruler first: offline self-test, no network needed
    python test_verifier.py --offline

    # 3) offline half only (DOI syntax, fake-DOI patterns, ghost, duplicates):
    python verify_references.py refs_full.json --offline

    # 4) full online scan (replace the e-mail with your real one -- this is the key step):
    python verify_references.py refs_full.json --mailto you@university.edu --csv report_online.csv

    # 5) optional: also write a corrected refs file with suggested DOIs back-filled
    python verify_references.py refs_full.json --mailto you@university.edu \
        --csv report_online.csv --fix refs_full_fixed.json

    # 6) optional: orphan / uncited check against the manuscript text
    python verify_references.py refs_full.json --mailto you@university.edu \
        --manuscript paper.docx --csv report_online.csv

Only the Python standard library + `requests` are used.  Offline mode works even
without `requests` installed.

Exit codes: 0 = no hard problems, 1 = at least one ERROR-level verdict,
            3 = network unreachable during an online run.
"""

import csv
import difflib
import html
import json
import os
import re
import sys
import time
import unicodedata

try:
    import requests
except ImportError:  # offline mode still works
    requests = None

__version__ = "3.3.0"

CROSSREF = "https://api.crossref.org"
HANDLE_API = "https://doi.org/api/handles"
DATACITE = "https://api.datacite.org/dois"

# Filled in by main(); used for the Crossref "polite pool".
MAILTO = ""
CACHE = None          # dict url -> [status, json, unix time]  (only 200/404 cached)
CACHE_MAX_AGE_S = 7 * 86400   # older entries are fetched again (--cache-days)
CACHE_PATH = None
CACHE_DIRTY = False
SLEEP_S = 1.0
TIMEOUT_S = 30
QUIET = False
SCHOLARLY_GENERAL = ("crossref", "openalex")  # v3.1.0: only these can testify to ABSENCE
# bibliographic indexes consulted when a reference must be FOUND by search
SOURCES = ["crossref", "openalex", "pubmed"]

# --------------------------------------------------------------------------
# thresholds (calibrated by test_verifier.py)
# --------------------------------------------------------------------------
TITLE_STRONG = 0.83   # >=  : same paper
TITLE_WEAK = 0.55     # <   : different paper
JOURNAL_OK = 0.72     # >=  : journal claim consistent
JOURNAL_BAD = 0.45    # <   : journal claim wrong
SUGGEST_MIN = 0.80    # min title score to suggest a back-fill DOI
REGISTRY_MIN = 0.70   # min score for "journal exists in Crossref registry"
ACRONYM_SIM = 0.60    # v3.0.3: acronym = initials of the journal name (between JOURNAL_BAD and JOURNAL_OK)

MIN_YEAR = 1800

ERROR_VERDICTS = {
    "RETRACTED", "DOI_NOT_FOUND", "DOI_MISMATCH", "JOURNAL_MISMATCH",
    "NOT_FOUND_ANYWHERE", "LIKELY_FABRICATED", "AUTHOR_MISMATCH",
    "GHOST", "BAD_DOI_SYNTAX", "OFFLINE_FAIL", "IMPLAUSIBLE_YEAR", "PLACEHOLDER_AUTHORS",
}
CHIMERA_TITLE = 0.90  # title this close but zero author overlap => chimeric reference
HINT_MIN = 0.50       # closest real work reported as a hint (never as a fix)

# --------------------------------------------------------------------------
# small utilities
# --------------------------------------------------------------------------
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$", re.I)
# parentheses belong to the DOI when they are balanced: 10.1016/S0300-9572(03)00037-6 (v3.1.2)
DOI_FIND_RE = re.compile(r"10\.\d{4,9}/(?:\([^\s()<>\"']*\)|[^\s\"'<>\]\)(},])+", re.I)
YEAR_RE = re.compile(r"\b(1[89]\d\d|20\d\d)\b")

STOPWORDS = {"of", "the", "and", "for", "in", "on", "a", "an", "de", "la",
             "le", "der", "und", "fur", "di", "et", "its", "el"}

IRREGULAR_ABBREV = {
    "natl": "national", "intl": "international", "jpn": "japanese",
    "mgmt": "management", "assn": "association", "dept": "department",
    "j": "journal", "amer": "american",
}


# Letters that Unicode does not decompose, and the romanization of Cyrillic and Greek (v3.2.0).
# Until v3.1.2 every letter outside a-z was dropped before two titles were compared, so the
# title of a Ukrainian article did not match itself and a Turkish dotless i hid an author.
_FOLD = {"ł": "l", "ø": "o", "đ": "d", "ð": "d", "þ": "th", "ß": "ss", "æ": "ae", "œ": "oe", "ı": "i", "ħ": "h", "ŋ": "n", "ə": "a",
         "ʼ": "", "ь": "", "ъ": "", "’": "’"}
_FOLD.update(zip("абвгґдеєжзиіїйклмнопрстуфхцчшщюяёыэ",
                 "a b v h g d e ie zh z y i i i k l m n o p r s t u f kh ts ch sh shch iu ia e y e".split()))
_FOLD.update(zip("αβγδεζηθικλμνξοπρσςτυφχψω", "a v g d e z i th i k l m n x o p r s s t y f ch ps o".split()))
_FOLD.update({k.upper(): v[:1].upper() + v[1:] for k, v in list(_FOLD.items()) if k.upper() != k and len(k.upper()) == 1})
_FOLD_TABLE = str.maketrans(_FOLD)
_NON_LATIN_RE = re.compile(r"[\u0370-\u03ff\u0400-\u052f\u0530-\u0eff\u1100-\u11ff\u3040-\u9fff\uac00-\ud7af]")


def strip_accents(s):
    s = unicodedata.normalize("NFC", s).translate(_FOLD_TABLE)
    return "".join(c for c in unicodedata.normalize("NFKD", s)
                   if not unicodedata.combining(c))


def norm_text(s):
    """Lower-case, de-accent, de-tag, de-punctuate for fuzzy comparison."""
    if s is None:
        return ""
    s = html.unescape(str(s))
    s = _TAG_RE.sub(" ", s)
    s = strip_accents(s).lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[\-–—_/]", " ", s)
    s = re.sub(r"[^a-z0-9 ]", _keep_letter, s)
    return _WS_RE.sub(" ", s).strip()


def _keep_letter(m):
    """Chinese, Japanese, Korean, Arabic ... letters stay; punctuation and symbols become spaces."""
    return m.group(0) if _NON_LATIN_RE.match(m.group(0)) and m.group(0).isalnum() else " "


def text_length(s):
    """Length of a normalised title; one ideograph carries about as much as three letters."""
    n = norm_text(s)
    return len(n) + 2 * len(re.findall(r"[\u3040-\u9fff\uac00-\ud7af]", n))


def query_text(s):
    """A title as a search term, in its own script: an index holds the Cyrillic title, not our romanization."""
    s = str(s or "")
    if len(_NON_LATIN_RE.findall(s)) <= 0.3 * len(re.findall(r"[^\W\d_]", s)):
        return norm_text(_NON_LATIN_RE.sub(" ", s))          # Greek letters in a formula
    s = html.unescape(_TAG_RE.sub(" ", str(s))).lower()
    return _WS_RE.sub(" ", "".join(c if c.isalnum() or c in "’'ʼ" else " " for c in s)).strip()


# --- language of a title or journal name (v3.2.0) ---------------------------------------------
_EN = set("of the and for with from by on an to is are at its their how what between among using through under into within "
          "journal research review studies science sciences letters international society annual transactions".split())
_FOREIGN = set("""de la las los el del en y e da do dos das em um uma di della delle degli il lo le les des du et une un pour sur dans aux
der die das und fur von zur zum im ein eine auf ve ile icin bir uzerine w i z na do dla ze pri o ob od po s v ta u za pro yak shcho
och av för den det til og med dan yang untuk dalam pada terhadap van het een voor revista boletin cuadernos anales rivista zeitschrift
jurnal dergisi vestnik visnyk zhurnal roczniki zeszyty naukowe naukovi zapysky trudy cahiers annales tidskrift problemy""".split())


def not_english(s):
    """True when a title or journal name is evidently not English: another script, or function
    words of another language and none of English.  Doubtful cases count as English."""
    s = str(s or "")
    if len(_NON_LATIN_RE.findall(s)) > 0.3 * max(1, len(re.findall(r"\w", s))):
        return True
    words = re.sub(r"\[[^\]]*\]", " ", s)               # "Original title [English translation]"
    toks = norm_text(words).split()
    foreign = [t for t in toks if t in _FOREIGN]
    if any(t in _EN for t in toks):
        return False
    return len(set(foreign)) >= 1 and (len(foreign) >= 2 or len(toks) <= 8 or bool(re.search(r"[^\x00-\x7f‘’“”–—]", words))) \
        or words != s and len(toks) >= 3


def languages_differ(a, b):
    """One name is English and the other is not, so their wording cannot be compared."""
    return bool(norm_text(a)) and bool(norm_text(b)) and not_english(a) != not_english(b)


def tokens(s):
    return [t for t in norm_text(s).split() if t]


def norm_doi(s):
    """Normalise any DOI-ish string to bare lower-case '10.xxxx/yyy' form."""
    if not s:
        return ""
    s = str(s).strip()
    s = re.sub(r"[\u00ad\u200b-\u200f\u2060\ufeff]", "", s)   # v3.0.3: invisible copy-paste characters
    s = re.sub(r"^\s*(https?://)?(dx\.)?doi\.org/", "", s, flags=re.I)
    s = re.sub(r"^\s*doi\s*[:=]\s*", "", s, flags=re.I)
    if "%" in s:
        try:
            from urllib.parse import unquote
            s = unquote(s)
        except Exception:
            pass
    s = s.strip().strip("([{").rstrip(".,;:)]}\"'")
    return s.lower()


def extract_year(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        y = int(v)
        return y if 1000 <= y <= 3000 else None
    m = YEAR_RE.search(str(v))
    return int(m.group(1)) if m else None


# --------------------------------------------------------------------------
# similarity
# --------------------------------------------------------------------------
def seq_ratio(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


def jaccard(a_toks, b_toks):
    sa, sb = set(a_toks), set(b_toks)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def title_similarity(a, b):
    na, nb = norm_text(a), norm_text(b)
    if not na or not nb:
        return 0.0
    base = max(seq_ratio(na, nb), jaccard(na.split(), nb.split()))
    # containment: one is a truncation / subtitle-less form of the other.  'Nature and function' is
    # no short form of 'Nature and functions of autoantibodies' (v3.2.0: whole words, four at least)
    shrt = min(na, nb, key=len)
    if len(na) >= 15 and len(nb) >= 15 and (na in nb or nb in na) \
            and (len(shrt) >= 25 or (" %s " % shrt in " %s " % max(na, nb, key=len) and len(shrt.split()) >= 2 and (na.startswith(nb) or nb.startswith(na)))):
        base = max(base, 0.96)
    ca, cb = na.replace(" ", ""), nb.replace(" ", "")
    if min(len(ca), len(cb)) >= 25 and (ca in cb or cb in ca):         # formulas are spaced differently
        base = max(base, 0.96)
    # a long title cited without its second half, with a misprint on either side (v3.3.0)
    if len(shrt) >= 40 and len(shrt.split()) >= 6:
        whole = max(na, nb, key=len)
        if len(whole) > len(shrt) and seq_ratio(shrt, whole[:len(shrt)]) >= 0.97:
            base = max(base, 0.90)
    return round(base, 3)


def _prefix_align(short_toks, full_toks):
    """Greedy in-order alignment: every abbreviated token must be a prefix of
    a (non-stopword) token of the full title.  Returns (matched_frac, coverage)."""
    full = [t for t in full_toks if t not in STOPWORDS]
    short = [t for t in short_toks if t not in STOPWORDS]
    if not short or not full:
        return 0.0, 0.0
    i = matched = 0
    for st in short:
        exp = IRREGULAR_ABBREV.get(st)
        while i < len(full):
            ft = full[i]
            ok = (st == ft or exp == ft or
                  (len(st) >= 2 and ft.startswith(st)) or
                  (st == "j" and ft.startswith("j")))
            i += 1
            if ok:
                matched += 1
                break
    return matched / len(short), matched / len(full)


def _spelled_by_prefixes(acr, words):
    """True if `acr` (3 letters or more) is made of the beginnings of two or more
    consecutive words: 'neurips' <- NEURal Information Processing Systems."""
    def rest(left, k):
        if not left:
            return True
        if k >= len(words):
            return False
        return any(words[k].startswith(left[:n]) and rest(left[n:], k + 1)
                   for n in range(1, min(len(left), len(words[k])) + 1))
    if len(acr) < 3:
        return False
    return any(words[k].startswith(acr[:n]) and rest(acr[n:], k + 1)
               for k in range(len(words)) for n in range(1, len(acr)))


# Venues usually cited by an acronym that the registry record does not print (v3.1.1).
# The value lists words that identify the venue in the record's container title.
VENUE_ACRONYMS = {
    "WWW": ("web conference", "world wide web"), "KDD": ("knowledge discovery data mining",),
    "CVPR": ("computer vision pattern recognition",), "ICCV": ("international computer vision",),
    "ECCV": ("european computer vision", "computer vision eccv"), "NEURIPS": ("neural information processing systems",),
    "NIPS": ("neural information processing systems",), "ICML": ("international machine learning",),
    "ICLR": ("learning representations",), "AAAI": ("aaai",), "IJCAI": ("joint artificial intelligence",),
    "ACL": ("computational linguistics",), "EMNLP": ("empirical methods natural language",),
    "NAACL": ("north american computational linguistics",), "AISTATS": ("artificial intelligence statistics",),
    "SIGIR": ("information retrieval",), "CIKM": ("information knowledge management",),
    "CHI": ("human factors computing",), "CCS": ("computer communications security",), "SOSP": ("operating systems principles",),
    "ICSE": ("software engineering",), "ICDM": ("data mining",), "ICDE": ("data engineering",),
    "ICRA": ("robotics automation",), "IROS": ("intelligent robots systems",), "WACV": ("applications computer vision",),
    "ICASSP": ("acoustics speech signal",), "STOC": ("theory computing",), "FOCS": ("foundations computer science",),
    "PNAS": ("national academy sciences",), "JAMA": ("american medical association", "jama"),
    "NEJM": ("new england medicine",), "BMJ": ("bmj", "british medical"), "PRL": ("physical review letters",),
}

# "sources" under which an index files repository copies; they name no journal
REPOSITORY_RE = re.compile(
    r"^(arxiv|biorxiv|medrxiv|chemrxiv|psyarxiv|ssrn|pubmed|europe pmc|zenodo|figshare|research square|"
    r"repec|research papers in economics|doaj|osf|hal\b|datacite|preprints? ?org|crossref|zbmath|dialnet|la referencia|"
    r"cinii|.*\b(repository|repositorio|research archive)\b)")


# USENIX proceedings are not registered with Crossref and OpenAlex holds them unevenly, so a paper
# that is missing from both says little about whether it exists (v3.1.1).
UNREGISTERED_VENUE_RE = re.compile(r"\b(usenix|osdi|nsdi|soups|hotos|hotcloud|hotstorage|woot)\b")


def is_repository_copy(meta):
    """The matched record is a preprint or a repository copy, so its 'container' cannot
    confirm or contradict the journal or conference that the reference names (v3.1.0)."""
    if (meta.get("type") or "").lower() in ("posted-content", "preprint") or meta.get("source_type") == "repository":
        return True                       # OpenAlex says what kind of source it is (v3.2.0)
    names = [norm_text(c) for c in (meta.get("containers") or [meta.get("container")]) if c]
    return bool(names) and all(REPOSITORY_RE.match(n) for n in names)


def venue_unconfirmed(ref, meta):
    j = norm_text(ref.get("journal") or "")
    if not j or repository_cited(ref, meta):
        return False
    # a record that names no venue at all cannot contradict one either (v3.1.1); nor can an English
    # journal title contradict the same journal cited in its own language, or a proceedings
    # series the conference it serves (v3.2.0)
    c = meta.get("container") or ""
    if not is_repository_copy(meta) and languages_differ(ref.get("journal"), c):
        reg = cr_journal_registry(ref["journal"])
        return reg is None or reg[0] < REGISTRY_MIN       # a registered journal has its own records
    return is_repository_copy(meta) or not norm_text(c) \
        or bool(CONFERENCE_RE.search(j) and SERIES_RE.search(norm_text(c)))


CONFERENCE_RE = re.compile(r"\b(conference|symposium|congress|workshop|meeting|colloquium)\b")
SERIES_RE = re.compile(r"\b(conference series|web of conferences|lecture notes|procedia|aip conference proceedings|communications in computer|"
                       r"advances in intelligent systems|ifac|studies in computational)\b")


def unknown_acronym(ref, registry=None):
    """The venue is cited by an acronym that the tool cannot expand and that is not itself the
    title of a registered journal: it contradicts nothing, so it must not accuse (v3.1.1)."""
    r = str(ref.get("journal") or "").strip()
    if not re.fullmatch(r"[A-Z][A-Za-z]{1,9}", r) or sum(c.isupper() for c in r) < 2 or r.upper() in VENUE_ACRONYMS:
        return False
    reg = (registry or cr_journal_registry)(r)
    return reg is None or norm_text(reg[1] or "") != norm_text(r)


# word stems of abbreviated journal titles (ISO 4 style)
ABBREV_RE = re.compile(r"^(j|z|zh|int|am|eur|br|can|ind|chin|turk|rev|arch|ann|bull|proc|trans|acta|res|dev|sci|technol|eng|engng|manag|prod|anim|"
                       r"comput|syst|med|clin|surg|biol|chem|phys|biochem|biokhim|environ|ecol|agric|vet|educ|psychol|math|stat|appl|exp|gen|electr|"
                       r"mech|mater|nutr|physiol|pharmacol|\w{4,}(ol|og|ophys|iochem|onom|entom))$")


def unknown_abbreviation(ref, registry_score):
    """'Ukrain Biokhim Zh', 'J Comput Res Dev': an abbreviated journal title that the registry does not
    recognise.  It may well be a journal whose full title Crossref does hold, or a national journal
    outside Crossref, so 'not in the registry' says nothing about it (v3.3.0)."""
    toks = [t for t in norm_text(ref.get("journal") or "").split() if t not in STOPWORDS]
    return registry_score < REGISTRY_MIN and 2 <= len(toks) <= 7 and sum(bool(ABBREV_RE.match(t)) for t in toks) >= max(2, len(toks) / 2) \
        or registry_score < REGISTRY_MIN and len(toks) == 2 and bool(re.match(r"^\w{4,}(ol|og)$", toks[0]))


def repository_cited(ref, meta):
    """The reference cites a preprint server and the record is a preprint (v3.1.1).  Crossref
    leaves the container of bioRxiv and medRxiv preprints empty, so there is nothing to compare."""
    j = norm_text(ref.get("journal") or "")
    return bool(REPOSITORY_RE.match(j)) and is_repository_copy(meta) and not norm_text(meta.get("container") or "")


def journal_similarity(a, b):
    """Abbreviation-aware journal-name similarity ('Appl. Phys. Lett.' vs
    'Applied Physics Letters' -> ~0.93)."""
    na, nb = norm_text(a), norm_text(b)
    if not na or not nb:
        return 0.0
    best = max(seq_ratio(na, nb), jaccard(na.split(), nb.split()))
    ta, tb = na.split(), nb.split()
    looks_abbrev_a = "." in str(a) or (ta and sum(len(t) for t in ta) / len(ta) <= 5)
    looks_abbrev_b = "." in str(b) or (tb and sum(len(t) for t in tb) / len(tb) <= 5)
    for shrt, full, is_ab in ((ta, tb, looks_abbrev_a), (tb, ta, looks_abbrev_b)):
        if is_ab:
            mf, cov = _prefix_align(shrt, full)
            if mf == 1.0 and cov >= 0.5:
                best = max(best, 0.93)
            # 'Transp Res Rec' and 'Transportation Research Record: Journal of the ...' (v3.2.0)
            lead = [t for t in full if t not in STOPWORDS][:len(shrt)]
            if len(shrt) >= 3 and len(lead) == len(shrt) and all(len(x) >= 2 and y.startswith(x) for x, y in zip(shrt, lead)):
                best = max(best, 0.90)
    if len(na) >= 8 and (na in nb or nb in na):
        best = max(best, 0.90)
    # 'CHI Extended Abstracts' in 'Extended Abstracts of the 2023 CHI Conference on ...' (v3.1.2)
    for raw, shrt, full in ((a, ta, tb), (b, tb, ta)):
        if 2 <= len(shrt) < len(full) and re.search(r"\b[A-Z]{3,}\b", str(raw)) and str(raw) != str(raw).upper() and set(shrt) <= set(full):
            best = max(best, 0.90)
    # A bare acronym (v3.0.3; mixed case and containers such as "... (CVPR)" v3.1.0).
    # Printed inside the other name it is a match; spelled by the beginnings of the other
    # name's words (PNAS, PRL, NeurIPS) it is a loose match: WARN, never a mismatch.
    for raw, shrt, full in ((a, ta, tb), (b, tb, ta)):
        r = str(raw).strip()
        if len(shrt) == 1 and len(full) >= 2 and re.fullmatch(r"[A-Z][A-Za-z]{1,9}", r) \
                and sum(c.isupper() for c in r) >= 2:
            known = VENUE_ACRONYMS.get(r.upper())
            if known and any(all(w in full for w in k.split()) for k in known):
                best = max(best, 0.90)
        if len(shrt) == 1 and len(full) >= 2 and re.fullmatch(r"[A-Z][A-Za-z]{1,9}", r) \
                and sum(c.isupper() for c in r) >= 2:
            if shrt[0] in full:
                best = max(best, 0.90)
            else:
                words = [t for t in full if t not in STOPWORDS and not t.isdigit()]
                ini = "".join(t[0] for t in words)
                if (len(shrt[0]) >= 3 and ini.startswith(shrt[0])) or shrt[0] == ini \
                        or _spelled_by_prefixes(shrt[0], words):
                    best = max(best, ACRONYM_SIM)
    return round(best, 3)


# --------------------------------------------------------------------------
# fake-DOI heuristics + publisher-prefix knowledge
# --------------------------------------------------------------------------
PLACEHOLDER_SUFFIX_RE = re.compile(
    r"^(?:x{2,}\d*|1234\d*|0{3,}\d*|test\d*|example\d*|sample\d*|dummy\d*|"
    r"abcdef\w*|placeholder\w*|fake\w*)$", re.I)

PREFIX_PUBLISHER = {
    "10.1002": "Wiley", "10.1007": "Springer", "10.1016": "Elsevier",
    "10.1017": "Cambridge UP", "10.1021": "ACS", "10.1029": "AGU/Wiley",
    "10.1038": "Nature Portfolio", "10.1039": "RSC", "10.1042": "Portland Press",
    "10.1046": "Wiley (legacy)", "10.1056": "NEJM", "10.1061": "ASCE",
    "10.1063": "AIP", "10.1073": "PNAS", "10.1080": "Taylor & Francis",
    "10.1088": "IOP", "10.1090": "AMS", "10.1093": "Oxford UP",
    "10.1097": "Wolters Kluwer", "10.1101": "CSHL/bioRxiv", "10.64898": "openRxiv (bioRxiv/medRxiv)", "10.1103": "APS",
    "10.1109": "IEEE", "10.1111": "Wiley", "10.1115": "ASME",
    "10.1117": "SPIE", "10.1126": "AAAS (Science)", "10.1136": "BMJ",
    "10.1137": "SIAM", "10.1145": "ACM", "10.1155": "Hindawi/Wiley",
    "10.1161": "AHA", "10.1177": "SAGE", "10.1186": "BMC/Springer",
    "10.1364": "Optica", "10.1371": "PLOS",
    "10.2514": "AIAA", "10.3390": "MDPI", "10.3389": "Frontiers",
    "10.4236": "SCIRP", "10.48550": "arXiv", "10.5281": "Zenodo",
    "10.6084": "figshare",
}

# journal-name pattern  ->  expected DOI prefixes (WARN-level only)
JOURNAL_PREFIX_HINTS = [
    (re.compile(r"^nature\b|^scientific reports$"), {"10.1038"}, "Nature Portfolio"),
    (re.compile(r"\bieee\b"), {"10.1109"}, "IEEE"),
    (re.compile(r"^physical review|^phys rev\b|^reviews of modern physics$"),
     {"10.1103"}, "APS"),
    (re.compile(r"^science$|^science (advances|robotics|immunology|signaling|translational medicine)$"),
     {"10.1126"}, "AAAS"),
    (re.compile(r"^(applied physics letters|journal of applied physics|applied physics reviews|apl \w+)$"),
     {"10.1063"}, "AIP"),
    (re.compile(r"^(optics (express|letters)|optica|applied optics|photonics research|optical materials express)$"),
     {"10.1364"}, "Optica"),
    (re.compile(r"^proceedings of the national academy|^pnas$"), {"10.1073"}, "PNAS"),
    (re.compile(r"^(new england journal of medicine|nejm)$"), {"10.1056"}, "NEJM"),
    (re.compile(r"^(the )?lancet\b"), {"10.1016"}, "Elsevier (Lancet)"),
    (re.compile(r"^plos\b"), {"10.1371"}, "PLOS"),
    (re.compile(r"^acm\b"), {"10.1145"}, "ACM"),
    (re.compile(r"^(angewandte chemie|advanced (materials|functional materials|energy materials|science|optical materials)|small)$"),
     {"10.1002"}, "Wiley"),
    (re.compile(r"^(nano letters|journal of the american chemical society|jacs|acs \w+)"),
     {"10.1021"}, "ACS"),
    (re.compile(r"^(journal of physics\b|nanotechnology|measurement science and technology|smart materials and structures|classical and quantum gravity|physica scripta)"),
     {"10.1088"}, "IOP"),
    (re.compile(r"^(sensors|materials|energies|molecules|applied sciences|micromachines|polymers|nanomaterials|sustainability|mathematics|electronics|photonics|crystals|remote sensing)$"),
     {"10.3390"}, "MDPI"),
    (re.compile(r"^frontiers in\b"), {"10.3389"}, "Frontiers"),
    (re.compile(r"^arxiv\b"), {"10.48550"}, "arXiv"),
    (re.compile(r"^(biorxiv|medrxiv)\b"), {"10.1101", "10.64898"}, "bioRxiv/medRxiv"),
]


def doi_prefix(doi):
    m = re.match(r"^(10\.\d{4,9})/", doi or "")
    return m.group(1) if m else ""


def doi_suspicion(doi):
    """Offline heuristics for placeholder / fabricated-looking DOIs."""
    reasons = []
    m = re.match(r"^10\.(\d{4,9})/(.+)$", doi)
    if not m:
        return reasons
    reg, suffix = m.group(1), m.group(2)
    if reg == "0000":
        reasons.append("registrant '10.0000' is a placeholder, never issued")
    if len(suffix) < 3:
        reasons.append("suffix suspiciously short")
    if PLACEHOLDER_SUFFIX_RE.match(suffix):
        reasons.append("suffix looks like a placeholder ('%s')" % suffix)
    return reasons


def prefix_hint_conflict(journal, doi):
    """WARN if the cited journal implies a publisher whose DOI prefix
    disagrees with the DOI's actual prefix."""
    nj = norm_text(journal)
    p = doi_prefix(doi)
    if not nj or not p:
        return None
    for pat, prefixes, label in JOURNAL_PREFIX_HINTS:
        if pat.search(nj):
            if p not in prefixes:
                actual = PREFIX_PUBLISHER.get(p, "unknown publisher")
                return ("journal implies %s (%s) but DOI prefix %s belongs to %s"
                        % (label, "/".join(sorted(prefixes)), p, actual))
            return None
    return None


# --------------------------------------------------------------------------
# reference loading (tolerant of many shapes)
# --------------------------------------------------------------------------
_ID_KEYS = ("id", "ref_id", "refid", "num", "no", "index", "n", "key", "label")
_TITLE_KEYS = ("title", "article_title", "chapter_title")
_JOURNAL_KEYS = ("journal", "journal_name", "container", "container_title",
                 "source", "venue", "publication", "booktitle", "periodical")
_AUTHOR_KEYS = ("authors", "author", "creators")
_DOI_KEYS = ("doi", "doi_url", "doi_link")
_YEAR_KEYS = ("year", "pub_year", "date", "published", "publication_year")
_VOL_KEYS = ("volume", "vol")
_ISSUE_KEYS = ("issue", "number")
_PAGE_KEYS = ("pages", "page", "pp", "article_number")
_URL_KEYS = ("url", "link", "href")


def _pick(d, keys):
    for k in keys:
        if k in d and d[k] not in (None, "", [], {}):
            return d[k]
    return None


def _normalise_entry(e, position):
    if not isinstance(e, (dict, str)):     # v3.0.3: a number or null in the list is kept as an
        e = "" if e is None else str(e)    # unverifiable entry instead of crashing the run
    if isinstance(e, str):
        doi = DOI_FIND_RE.search(e)
        return {
            "id": str(position), "raw": e.strip(),
            "title": None, "journal": None, "authors": e.strip(),
            "year": extract_year(e), "volume": None, "issue": None,
            "pages": None, "url": None,
            "doi": norm_doi(doi.group(0)) if doi else "",
        }
    d = {str(k).lower().replace("-", "_").replace(" ", "_"): v
         for k, v in e.items()}
    rid = _pick(d, _ID_KEYS)
    doi = norm_doi(_pick(d, _DOI_KEYS) or "")
    if not doi:
        for v in d.values():
            if isinstance(v, str):
                m = DOI_FIND_RE.search(v)
                if m and ("doi" in v.lower() or v.strip().startswith("10.")):
                    doi = norm_doi(m.group(0))
                    break
    return {
        "id": str(rid) if rid is not None else str(position),
        "raw": d.get("raw_text") or None,      # the entry as printed, when the input was text
        "type": str(d.get("type") or "").lower(),
        # a printed book entry names a publisher, not a journal (v3.1.0)
        "venue_is_publisher": bool(d.get("venue")) and not any(
            d.get(k) for k in _JOURNAL_KEYS if k != "venue") and not d.get("volume"),
        "title": _pick(d, _TITLE_KEYS),
        "journal": _pick(d, _JOURNAL_KEYS),
        "authors": _pick(d, _AUTHOR_KEYS),
        "year": extract_year(_pick(d, _YEAR_KEYS)),
        "volume": _pick(d, _VOL_KEYS),
        "issue": _pick(d, _ISSUE_KEYS),
        "pages": _pick(d, _PAGE_KEYS),
        "url": _pick(d, _URL_KEYS),
        "doi": doi,
        "_orig": e,
    }


def load_references(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        data = json.load(f)
    if isinstance(data, dict):
        for key in ("references", "refs", "bibliography", "items", "entries"):
            if key in data and isinstance(data[key], list):
                data = data[key]
                break
        else:
            # dict-of-dicts keyed by number
            if all(isinstance(v, (dict, str)) for v in data.values()):
                items = []
                for k, v in data.items():
                    if isinstance(v, dict) and not any(kk in v for kk in _ID_KEYS):
                        v = dict(v); v["id"] = k
                    items.append(v)
                data = items
    if not isinstance(data, list):
        raise ValueError("Unrecognised refs JSON shape: expected a list of entries")
    return [_normalise_entry(e, i + 1) for i, e in enumerate(data)]


# author strings that registries and exports use when there is no author
PLACEHOLDER_NAMES = {"na", "nan", "none", "anonymous", "anon", "unknown", "author", "authors",
                     "et", "al", "n/a"}


def _families_romanized(s):
    out = []
    for c in re.split(r"[;,&]|\bта\b|\bи\b|\bі\b", re.sub(r"\([^)]*\)", " ", s)):
        words = [w for w in re.findall(r"[^\W\d_][^\W\d_'’ʼ\-]*(?:['’ʼ\-][^\W\d_]+)*\.?", c) if not w.endswith(".")]
        words = [w for w in words if len(w) > 1 or _NON_LATIN_RE.match(w) and re.match(r"[\u3040-\u9fff\uac00-\ud7af]", w)]
        if words:
            f = re.sub(r"['’ʼ]", "", strip_accents(words[0] if len(words) == 1 or len(words[-1]) <= 2 else words[-1])).lower()
            if f not in out and f not in PLACEHOLDER_NAMES:
                out.append(f)
    return out


def cited_families(authors):
    """Extract probable family names (ordered, first author first)."""
    if authors is None:
        return []
    chunks = []
    if isinstance(authors, list):
        for a in authors:
            if isinstance(a, dict):
                fam = a.get("family") or a.get("last") or a.get("surname") or a.get("name")
                if fam:
                    chunks.append(str(fam))
            else:
                chunks.append(str(a))
    else:
        s = str(authors)
        s = re.sub(r"\bet al\.?", " ", s, flags=re.I)
        if _NON_LATIN_RE.search(s):            # "Луговий, В.І., Регейло, І.Ю." (v3.2.0)
            return _families_romanized(s)
        chunks = re.split(r";|\band\b|&", s)
        if len(chunks) == 1:
            # "Wang, F. C., Chen, T. H."  /  "Wang FC, Chen TH" patterns
            pairs = re.findall(
                r"([A-Z][A-Za-z'\-]+)\s*,\s*((?:[A-Z]\.[\s\-]*)+|[A-Z]{1,3}(?![a-z]))", s)
            fams_p = [strip_accents(p[0]).lower() for p in pairs
                      if not (p[0].isupper() and len(p[0]) <= 3)
                      and strip_accents(p[0]).lower() not in PLACEHOLDER_NAMES]
            if fams_p:
                return fams_p
            chunks = s.split(",")
    fams = []
    for c in chunks:
        if len(chunks) > 1 and re.match(r"\s*[^,]{2,40},\s*[A-Z]", c) and c.count(",") == 1:
            c = c.split(",")[0]           # "Thomson, Elizabeth": the family name is printed first (v3.2.0)
        words = [w for w in re.findall(r"[A-Za-z][A-Za-z'\-]+", strip_accents(c))
                 if len(w) >= 2]
        if words:
            w = words[-1]
            if w.isupper() and len(w) <= 3 and len(words) > 1:
                w = words[0]          # "Wang FC" -> Wang
            fams.append(w.lower())
    seen, out = set(), []
    for f in fams:
        if f in PLACEHOLDER_NAMES:
            continue
        if f not in seen:
            seen.add(f)
            out.append(f)
    return out


# --------------------------------------------------------------------------
# HTTP layer (tests monkey-patch http_get_json)
# --------------------------------------------------------------------------
_session = None
STATS = {"http_calls": 0, "cache_hits": 0}


def http_get_json(url, timeout=None, retries=3):
    """GET url, return (status_code, parsed_json_or_None).  -1 = network error."""
    global _session, CACHE_DIRTY
    if CACHE is not None and url in CACHE:
        hit = CACHE[url]
        # v3.1.0: entries carry their retrieval time; stale or undated ones are refetched
        if len(hit) > 2 and time.time() - hit[2] <= CACHE_MAX_AGE_S:
            STATS["cache_hits"] += 1
            return hit[0], hit[1]
    STATS["http_calls"] += 1
    if requests is None:
        return -1, None
    if _session is None:
        _session = requests.Session()
    full = url
    if "api.crossref.org" in url and MAILTO:
        full += ("&" if "?" in url else "?") + "mailto=" + MAILTO
    headers = {"User-Agent": "RefVerifier/%s (mailto:%s)" % (__version__, MAILTO or "anonymous"),
               "Accept": "application/json"}
    last = -1
    for attempt in range(retries):
        try:
            r = _session.get(full, headers=headers, timeout=timeout or TIMEOUT_S)
            last = r.status_code
            if r.status_code == 200:
                try:
                    data = r.json()
                except ValueError:
                    data = None
                if CACHE is not None and data is not None:   # v3.0.3: never cache a malformed body
                    CACHE[url] = [200, data, int(time.time())]
                    CACHE_DIRTY = True
                time.sleep(SLEEP_S)
                return 200, data
            if r.status_code == 404:
                if CACHE is not None:
                    CACHE[url] = [404, None, int(time.time())]
                    CACHE_DIRTY = True
                time.sleep(SLEEP_S)
                return 404, None
            if r.status_code in (429, 500, 502, 503, 504):
                wait = SLEEP_S * (2 ** attempt) + 1
                try:
                    wait = max(wait, min(60.0, float(r.headers.get("Retry-After", 0))))
                except (TypeError, ValueError):
                    pass
                time.sleep(wait)
                continue
            try:
                return r.status_code, r.json()      # doi.org explains a 400 in its body
            except ValueError:
                return r.status_code, None
        except Exception:
            last = -1
            time.sleep(SLEEP_S * (attempt + 1))
    return last, None


# --------------------------------------------------------------------------
# Crossref / DataCite / handle-system accessors
# --------------------------------------------------------------------------
def _q(s):
    from urllib.parse import quote
    return quote(str(s), safe="")


def cr_get_work(doi):
    st, data = http_get_json(CROSSREF + "/works/" + _q(doi))
    if st == 200 and data and "message" in data:
        return st, data["message"]
    return st, None


def cr_get_updates(doi):
    """Works that *update* this DOI (retraction notices, errata...)."""
    st, data = http_get_json(CROSSREF + "/works?rows=10&filter=updates:" + _q(doi))
    if st == 200 and data:
        return data.get("message", {}).get("items", []) or []
    return None      # v3.1.0: the query failed; "no notice" must not be inferred


def cr_search(title, first_author=None, rows=5):
    url = (CROSSREF + "/works?rows=%d&query.bibliographic=%s" % (rows, _q(str(title)[:250])))
    if first_author:
        url += "&query.author=" + _q(first_author)
    url += "&select=DOI,title,container-title,short-container-title,issued,author,type,ISSN,volume,page,publisher"
    st, data = http_get_json(url)
    if st == 200 and data:
        return data.get("message", {}).get("items", []) or []
    return []


_REGISTRY_STOP = {"and", "of", "the", "in", "for", "on", "a", "an", "to"}


def cr_journal_registry(journal, rows=8):
    """Best match for the cited journal name in Crossref's journal registry.

    The registry's free-text query is sensitive to punctuation ('&', ':'), so when
    the literal name finds nothing close, the query is repeated with the normalised
    name ('&' -> 'and', punctuation removed) and a deeper result list, and finally
    with the function words dropped."""
    best, answered = (0.0, None, None), False
    queries = [(journal, rows)]
    nj = norm_text(journal)
    if nj and nj != str(journal).strip().lower():
        queries.append((nj, 20))
    # The live registry returns nothing for some names that contain '&' or 'and'
    # (e.g. 'Assessment & Evaluation in Higher Education'), whether the ampersand is
    # kept or spelled out; the same query without function words finds the journal.
    kw = " ".join(w for w in nj.split() if w not in _REGISTRY_STOP)
    if kw and kw != nj and kw not in [q for q, _ in queries]:
        queries.append((kw, 20))
    for q, n in queries:
        st, data = http_get_json(CROSSREF + "/journals?rows=%d&query=%s" % (n, _q(q)))
        if st != 200 or not data:
            continue
        answered = True
        for j in data.get("message", {}).get("items", []) or []:
            t = j.get("title") or ""
            sc = journal_similarity(journal, t)
            if sc > best[0]:
                best = (sc, t, ",".join(j.get("ISSN") or []))
        if best[0] >= REGISTRY_MIN:
            break
    return best if answered else None


def handle_exists(doi):
    """doi.org handle system: the ground truth of whether a DOI exists at all."""
    st, data = http_get_json(HANDLE_API + "/" + _q(doi))
    if st == 404:
        return False
    if st == 200 and data is not None:
        rc = data.get("responseCode")
        return rc == 1
    if st == 400 and isinstance(data, dict) and data.get("responseCode") == 301:
        return False        # v3.1.0: "That prefix doesn't live here": never registered
    return None  # unknown (network problem)


def datacite_get(doi):
    st, data = http_get_json(DATACITE + "/" + _q(doi))
    if st == 200 and data and "data" in data:
        a = data["data"].get("attributes", {})
        titles = a.get("titles") or []
        cont = a.get("container") or {}
        fams = []
        for c in a.get("creators") or []:
            fam = c.get("familyName") or c.get("name")
            if fam:
                fams.append(strip_accents(str(fam)).split(",")[0].strip().lower())
        return {
            "title": titles[0].get("title") if titles else "",
            "container": cont.get("title") or a.get("publisher") or "",
            "short_container": [],
            "year": a.get("publicationYear"),
            "families": fams,
            "type": (a.get("types") or {}).get("resourceTypeGeneral", ""),
        }
    return None if st in (200, 404) else False     # False: DataCite did not answer


def cr_extract(item):
    """Flatten a Crossref work item into the fields we compare."""
    def _year(it):
        for k in ("issued", "published-print", "published-online", "created"):
            dp = (it.get(k) or {}).get("date-parts")
            if dp and dp[0] and dp[0][0]:
                return dp[0][0]
        return None
    real_authors = [a for a in (item.get("author") or [])
                    if norm_text(a.get("family") or a.get("name") or "") not in PLACEHOLDER_NAMES]
    fams = [strip_accents(a.get("family", "")).lower()
            for a in real_authors if a.get("family")]
    fams += [a["family"] + a["given"] for a in real_authors          # '王' + '小明' is cited as '王小明'
             if a.get("given") and re.match(r"[\u3040-\u9fff\uac00-\ud7af]", str(a.get("family") or ""))]
    full = []
    for a in real_authors:
        if a.get("family"):
            full.append(format_author(a.get("family"), a.get("given", "")))
        elif a.get("name"):
            full.append(a["name"])
    return {
        "title": " ".join(item.get("title") or []),
        "container": " / ".join(item.get("container-title") or []),
        "containers": (item.get("container-title") or []) + (item.get("short-container-title") or []),
        "short_container": item.get("short-container-title") or [],
        "year": _year(item),
        "families": fams,
        "doi": norm_doi(item.get("DOI", "")),
        "type": item.get("type", ""),
        "issn": ",".join(item.get("ISSN") or []),
        "volume": item.get("volume"),
        "issue": item.get("issue"),
        "page": item.get("page") or item.get("article-number"),
        "publisher": item.get("publisher", ""),
        "authors_full": full,
        "source": "crossref",
    }


def format_author(family, given=""):
    """('Smith', 'John Andrew') -> 'Smith, J. A.' (APA-style initials)."""
    fam = str(family or "").strip()
    giv = str(given or "").strip()
    if not giv:
        return fam
    parts = re.split(r"[\s.]+", giv)
    inits = []
    for p_ in parts:
        if not p_:
            continue
        if "-" in p_:
            inits.append("-".join(x[0].upper() + "." for x in p_.split("-") if x))
        else:
            inits.append(p_[0].upper() + ".")
    return "%s, %s" % (fam, " ".join(inits)) if inits else fam


RETRACTION_TYPES = {"retraction", "retracion", "withdrawal", "removal", "retracted"}
CONCERN_TYPES = {"expression_of_concern", "expression-of-concern"}


def retraction_status(doi, work_meta):
    """Return ('RETRACTED'|'CONCERN'|'CORRECTED'|'UNCHECKED'|'', detail).
    UNCHECKED: the update query failed, so the absence of a notice is unknown."""
    title_n = norm_text(work_meta.get("title", ""))
    if title_n.startswith("retracted") or title_n.startswith("withdrawn"):
        return "RETRACTED", "title is marked RETRACTED/WITHDRAWN"
    worst, detail = "", ""
    updates = cr_get_updates(doi)
    if updates is None:
        return "UNCHECKED", "Crossref did not answer the retraction query"
    for it in updates:
        for u in it.get("update-to", []):
            if norm_doi(u.get("DOI", "")) != doi:
                continue
            t = str(u.get("type", "")).lower().replace(" ", "_")
            n_doi = norm_doi(it.get("DOI", ""))
            if t in RETRACTION_TYPES:
                return "RETRACTED", "retraction notice doi:%s" % n_doi
            if t in CONCERN_TYPES and worst != "RETRACTED":
                worst, detail = "CONCERN", "expression of concern doi:%s" % n_doi
            elif t and worst == "":
                worst, detail = "CORRECTED", "%s notice doi:%s" % (t, n_doi)
    return worst, detail


# --------------------------------------------------------------------------
# matching + per-reference verdict
# --------------------------------------------------------------------------
def split_translation(title):
    """'Yevropa osvity [The Europe of education]' -> the two titles; otherwise [title] (v3.2.0)."""
    m = re.match(r"^\s*([^\[\]]{8,}?)\s*\[([^\[\]]{8,})\]\s*\.?$", str(title or ""))
    return [m.group(1), m.group(2)] if m else [title or ""]


def _loose(f):
    """Romanizations differ (Lokshyna, Lokshina); reduce them to one form."""
    for a, b in (("kh", "h"), ("g", "h"), ("shch", "sh"), ("iu", "u"), ("yu", "u"), ("ia", "a"), ("ya", "a"), ("ie", "e"),
                 ("ye", "e"), ("y", "i"), ("j", "i"), ("w", "v"), ("ii", "i")):
        f = f.replace(a, b)
    return f


def _families(ref, meta):
    fams, mf = cited_families(ref.get("authors")), meta.get("families") or []
    if _NON_LATIN_RE.search(str(ref.get("authors") or "") + " ".join(map(str, meta.get("authors_full") or []))) or meta.get("romanized"):
        return [_loose(f) for f in fams], [_loose(f) for f in mf]      # v3.2.0
    return fams, mf


def match_scores(ref, meta):
    t = max([title_similarity(x, meta.get("title") or "") for x in [ref.get("title") or ""] + split_translation(ref.get("title"))])
    j = 0.0
    cj = ref.get("journal") or ""
    if cj:
        cands = meta.get("containers") or ([meta.get("container")] if meta.get("container") else [])
        for c in cands:
            j = max(j, journal_similarity(cj, c or ""))
        if repository_cited(ref, meta):
            j = 1.0
    fams, meta_fams = _families(ref, meta)
    first_ok = bool(fams) and bool(meta_fams) and (fams[0] in meta_fams or _name_order_swapped(ref, meta))
    inter = len(set(fams) & set(meta_fams))
    frac = inter / max(1, min(len(fams), len(meta_fams))) if fams and meta_fams else 0.0
    ydiff = None
    if ref.get("year") and meta.get("year"):
        ydiff = abs(int(ref["year"]) - int(meta["year"]))
    return {"title": t, "journal": j, "first_author": first_ok,
            "author_frac": round(frac, 2), "year_diff": ydiff}


def _authors_ok(sc, ref):
    fams = cited_families(ref.get("authors"))
    return sc["first_author"] or sc["author_frac"] >= 0.5 or not fams


def _author_disjoint(ref, meta):
    """True when the reference names authors, the record names authors, and not a
    single family name is shared (allowing prefix/substring variants such as
    'van der berg' vs 'berg', or transliteration-truncated names)."""
    fams, meta_fams = _families(ref, meta)
    if not fams or not meta_fams:
        return False
    # 'Evangelista' is cited, 'Evangelista García, A.' is filed under 'garcia' (v3.2.0)
    parts = {w for x in meta.get("authors_full") or [] if "," in x for w in strip_accents(x.split(",")[0]).lower().split()[:-1]}
    if any(len(a) >= 4 and a in parts for a in fams) and len(fams) < 3:
        return False
    full = {strip_accents(x.split(",")[0]).lower(): x for x in meta.get("authors_full") or [] if "," in x}
    for a in fams:
        for b in meta_fams:
            if a == b or (len(a) >= 4 and len(b) >= 4 and (a in b or b in a)):
                # v3.1.1: 'Michael Zhang' is not 'Zhang, S.'.  A shared family name counts for nothing
                # when the initials contradict it, provided that several authors are cited.
                if len(fams) >= 3 and a == b and b in full and _initials_conflict(ref, a, full[b]):
                    continue
                return False
    return not _name_order_swapped(ref, meta)


def _initials(chunk, family):
    words = re.findall(r"[a-z]+", re.sub(r"(?<=[A-Z])(?=[A-Z])", " ", strip_accents(chunk)).lower())
    fam = re.findall(r"[a-z]+", family)
    return {w[0] for w in words if w not in fam and w not in ("jr", "sr", "and")}


def _initials_conflict(ref, family, found):
    chunks = re.split(r";|\band\b|&", str(ref.get("authors") or ""))
    if len(chunks) < 3:
        return False                          # comma-separated names cannot be split safely
    mine = [c for c in chunks if re.search(r"\b%s\b" % re.escape(family), strip_accents(c).lower())]
    a, b = set().union(*[_initials(c, family) for c in mine]) if mine else set(), _initials(found, family)
    return bool(a) and bool(b) and not a & b


INSTITUTION_RE = re.compile(r"\b(organi[sz]ations?|ministry|committee|commission|association|agency|agencies|institutes?|"
                            r"department|council|bureau|office|group|society|foundation|centres?|centers?|university|"
                            r"government|bank|nations|consortium|collaboration)\b", re.I)


def weak_author_evidence(ref, meta):
    """Different authors on this record do not show that the citation is a chimera."""
    if len(norm_text(ref.get("title") or "").split()) <= (5 if ref.get("type") in NON_ARTICLE_TYPES else 2):
        return True                       # many works share a title such as 'Photochromism'
    if (ref.get("venue_is_publisher") or ref.get("type") == "book") and not ref.get("doi"):
        return True                       # books share titles; a publisher is cited, no journal (v3.2.0)
    if ref.get("type") in ("book", "chapter", "other") and not ref.get("journal") and (ref.get("raw") or ref.get("venue_is_publisher")) \
            and meta.get("type") in ("journal-article", "article", "review") and not is_repository_copy(meta):
        return True                       # a book is cited; the article under its title is a review of it (v3.1.2)
    return not meta.get("doi") and (is_repository_copy(meta) or not meta.get("container")) or bool(INSTITUTION_RE.search(re.split(r";|,", str(ref.get("authors") or ""))[0]))


def _name_order_swapped(ref, meta):
    """The record files the first author's given name as the family name, as registries often do
    for Chinese and Korean authors: 'F. Wang' against 'Feng, W.' (v3.1.1)."""
    m = re.match(r"\s*([A-Z])[A-Za-z\-]*\.?\s+([A-Z][A-Za-z\-]+)\s*(?:;|,|$)", str(ref.get("authors") or "")) or None
    if m:
        given, family = m.group(1), m.group(2)
    else:
        m = re.match(r"\s*([A-Z][A-Za-z\-]+),\s*([A-Z])", str(ref.get("authors") or ""))
        if not m:
            return False
        given, family = m.group(2), m.group(1)
    r = re.match(r"\s*([A-Z][A-Za-z\-]+),\s*([A-Z])", str((meta.get("authors_full") or [""])[0]))
    return bool(r) and r.group(1)[0] == given and r.group(2) == family[0] and r.group(1).lower() != family.lower()


def search_source(ref, source, rows=5):
    """Query ONE index for the reference.  Returns
    {'status': 'ok'|'error'|'skipped', 'best': (score, meta)|None,
     'chimera': (score, meta)|None, 'closest': (score, meta)|None}."""
    out = {"status": "skipped", "best": None, "chimera": None, "closest": None, "accepted": []}
    title = ref.get("title")
    if not title or text_length(title) < 8:
        return out
    import sources as _src
    fn = _src.SEARCHERS.get(source)
    if fn is None:
        return out
    fams = cited_families(ref.get("authors"))
    status, items = fn(title, fams[0] if fams else None, rows)
    alt = split_translation(title)
    if status == "ok" and len(alt) == 2 and not any(match_scores(ref, m)["title"] >= SUGGEST_MIN for m in items):
        status, more = fn(alt[1], fams[0] if fams else None, rows)       # the translated title (v3.2.0)
        items = items + more
    out["status"] = status
    best = chim = close = None
    for meta in items:
        sc = match_scores(ref, meta)
        ok_author = _authors_ok(sc, ref)
        ok_year = sc["year_diff"] is None or sc["year_diff"] <= 1
        ok_journal = bool(ref.get("journal")) and sc["journal"] >= JOURNAL_OK
        # a matching journal breaks ties between duplicate registry records of one
        # article (e.g. the same paper deposited under a journal's former and new name)
        rank = sc["title"] + (0.05 if ok_author else 0) + (0.03 if ok_year else 0) + \
            (0.04 if ok_journal else 0)
        if sc["title"] >= SUGGEST_MIN and ok_author:
            out["accepted"].append((rank, sc, meta))
            if best is None or rank > best[0]:
                best = (rank, sc, meta)
        elif sc["title"] >= CHIMERA_TITLE and _author_disjoint(ref, meta):
            if chim is None or sc["title"] > chim[0]:
                chim = (sc["title"], sc, meta)
        if sc["title"] >= HINT_MIN and (close is None or sc["title"] > close[0]):
            close = (sc["title"], sc, meta)
    out["best"] = (best[1], best[2]) if best else None
    out["chimera"] = (chim[1], chim[2]) if chim else None
    out["closest"] = (close[1], close[2]) if close else None
    return out


def multi_search(ref, sources=None, stop_at_first=True):
    """Search the configured indexes in order.  With stop_at_first, stop as soon
    as one index yields an accepted match (saves API calls).  Returns a dict:
      best      (score, meta) of the accepted match, or None
      chimera   (score, meta): same title, disjoint authors, or None
      closest   (score, meta): best partial title match (hint only), or None
      answered  list of sources that answered the query (status ok)
      failed    list of sources that failed (network/quota) -- NOT evidence
      found_in  list of sources with an accepted match
    """
    sources = list(sources or SOURCES)
    agg = {"best": None, "chimera": None, "closest": None,
           "answered": [], "failed": [], "found_in": [], "per_source": {}, "accepted": []}
    for src in sources:
        r = search_source(ref, src)
        agg["per_source"][src] = r
        agg["accepted"] += r["accepted"]
        if r["status"] == "ok":
            agg["answered"].append(src)
        elif r["status"] == "error":
            agg["failed"].append(src)
        if r["best"]:
            agg["found_in"].append(src)
            if agg["best"] is None or r["best"][0]["title"] > agg["best"][0]["title"] + 0.02:
                agg["best"] = r["best"]
            # a journal mismatch found in one index is re-checked in the next index:
            # stop early only when the accepted match also agrees on the journal
            jm = (ref.get("journal") and agg["best"][1].get("container")
                  and agg["best"][0]["journal"] < JOURNAL_BAD)
            if jm and r["best"][0]["journal"] >= JOURNAL_OK:
                agg["best"] = r["best"]
            if stop_at_first and not jm:
                break
            continue
        if r["chimera"] and agg["chimera"] is None:
            agg["chimera"] = r["chimera"]
        if r["closest"] and (agg["closest"] is None or r["closest"][0]["title"] > agg["closest"][0]["title"]):
            agg["closest"] = r["closest"]
        if stop_at_first and agg["best"]:
            break
    return agg


def best_candidate(ref, sources=None):
    """Backward-compatible wrapper: (score_dict, meta) of the accepted match or None."""
    return multi_search(ref, sources)["best"]


def corrected_record(ref, meta):
    """A corrected reference built from the registry record (registry wins for
    every bibliographic field; the cited id is kept)."""
    rec = {
        "id": ref.get("id"),
        "authors": "; ".join(meta.get("authors_full") or []) or (ref.get("authors") or ""),
        "year": meta.get("year") or ref.get("year"),
        "title": meta.get("title") or ref.get("title"),
        "journal": meta.get("container") or ref.get("journal"),
        "volume": meta.get("volume") or "",
        "issue": meta.get("issue") or "",
        "pages": meta.get("page") or "",
        "doi": meta.get("doi") or "",
        "source_index": meta.get("source", ""),
    }
    if venue_unconfirmed(ref, meta):       # a preprint must not overwrite the cited venue
        for f in ("year", "journal", "volume", "issue", "pages"):
            rec[f] = ref.get(f) or ""
    return rec


def format_apa(rec):
    """Render a corrected record in APA 7 (plain text, italics marked with *)."""
    rec = {k: (html.unescape(v) if isinstance(v, str) else v) for k, v in rec.items()}
    au = rec.get("authors") or ""
    names = [a.strip() for a in re.split(r";", au) if a.strip()]
    if len(names) > 20:   # APA 7: first 19, ellipsis, final author
        a = ", ".join(names[:19]) + ", . . . " + names[-1]
        names = []
    elif len(names) == 1:
        a = names[0]
    elif len(names) == 2:
        a = "%s, & %s" % (names[0], names[1])
    elif names:
        a = ", ".join(names[:-1]) + ", & " + names[-1]
    elif not au:
        a = "[author unknown]"
    if not a.endswith("."):
        a += "."
    s = "%s (%s). %s." % (a, rec.get("year") or "n.d.", (rec.get("title") or "").rstrip("."))
    if rec.get("journal"):
        s += " *%s*" % rec["journal"]
        if rec.get("volume"):
            s += ", *%s*" % rec["volume"]
            if rec.get("issue"):
                s += "(%s)" % rec["issue"]
        if rec.get("pages"):
            s += ", %s" % str(rec["pages"]).replace("-", "\u2013")
        s += "."
    if rec.get("doi"):
        s += " https://doi.org/%s" % rec["doi"]
    return s


def _attach_correction(res, ref, meta, agg=None):
    """Attach the proposed replacement.  When the search accepted several registry
    records with different DOIs (duplicates, versions, similar titles), the others are
    listed in alternative_records so that a person can choose (v3.1.0)."""
    rec = corrected_record(ref, meta)
    res["corrected"] = rec
    res["corrected_apa"] = format_apa(rec)
    alts, seen = [], {meta.get("doi") or ""}
    for _, sc, m in sorted((agg or {}).get("accepted") or [], key=lambda x: -x[0]):
        d = m.get("doi") or ""
        if d and d not in seen:
            seen.add(d)
            alts.append("%s | %s | %s | %s" % (d, (m.get("title") or "")[:120], m.get("container") or "",
                                              m.get("year") or ""))
    if alts:
        res["alternative_records"] = alts[:4]
        res["issues"].append("[REVIEW] %d other registry record(s) also match this citation; confirm "
                             "which one was meant: %s" % (len(alts), "; ".join(alts[:4])))


def blank_result(ref):
    return {
        "id": ref["id"], "verdict": "", "severity": "", "issues": [],
        "title_sim": "", "journal_sim": "", "author_ok": "",
        "year_cited": ref.get("year") or "", "year_found": "",
        "cited_title": (ref.get("title") or ref.get("raw") or "")[:300],
        "found_title": "", "cited_journal": ref.get("journal") or "",
        "found_journal": "", "doi": ref.get("doi") or "",
        "doi_status": "", "suggested_doi": "", "retraction": "",
        "source": "", "url": "",
        "sources_answered": "", "sources_failed": "", "found_in": "", "closest_match": "",
        "lookup": "", "first_pass_verdict": "", "alternative_records": [],
        "corrected": None, "corrected_apa": "",
    }


def offline_issues(ref):
    issues = []
    title = ref.get("title")
    doi = ref.get("doi") or ""
    if not title and not doi and not ref.get("raw"):
        issues.append(("ERROR", "GHOST: no title and no DOI -- unverifiable entry"))
    elif not title and not doi:
        issues.append(("ERROR", "GHOST: free-text entry with no DOI and no parsable title"))
    else:
        if not title:
            issues.append(("WARN", "no title field"))
        if not ref.get("journal"):
            issues.append(("WARN", "no journal/source field"))
        if not ref.get("authors"):
            issues.append(("WARN", "no authors field"))
        if not ref.get("year"):
            issues.append(("WARN", "no year field (or not a plausible year)"))
    y = ref.get("year")
    import datetime as _dt
    if y and not (MIN_YEAR <= int(y) <= _dt.date.today().year + 1):
        issues.append(("ERROR", "implausible year %s" % y))
    if doi:
        if not DOI_RE.match(doi):
            issues.append(("ERROR", "BAD_DOI_SYNTAX: '%s' is not a valid DOI" % doi))
        else:
            for r in doi_suspicion(doi):
                issues.append(("WARN", "SUSPECT_DOI: " + r))
            hint = prefix_hint_conflict(ref.get("journal") or "", doi)
            if hint:
                issues.append(("WARN", "SUSPECT_PREFIX: " + hint))
    if norm_text(ref.get("journal") or "").startswith("arxiv") or doi_prefix(doi) in ("10.48550", "10.1101", "10.64898"):
        issues.append(("INFO", "preprint (arXiv/bioRxiv) -- not peer-reviewed"))
    return issues


NON_ARTICLE_TYPES = {
    "book", "booklet", "inbook", "incollection", "chapter", "book-chapter", "thesis", "phdthesis",
    "mastersthesis", "dissertation", "techreport", "report", "manual", "misc", "online", "webpage",
    "unpublished", "chap", "thes", "rprt", "elec", "web", "gen", "edbook", "standard"}


def raw_text_search(ref, rows=5):
    """Second reading of an entry (v3.1.0).  When the fields of a pasted or .docx entry could
    not be separated, or the separated title was found nowhere, the whole printed string is
    sent to Crossref.  A record is accepted only if its complete title (at least 4 words and
    20 characters) stands in the printed string together with an author's family name and a
    year within one of the record's.  Returns (status, meta or None)."""
    raw = ref.get("raw") or ""
    text = " %s " % norm_text(raw)
    if len(text.split()) < 6 or "crossref" not in SOURCES:
        return "skipped", None
    import sources as _src
    status, items = _src.crossref_search(raw[:250], None, rows)
    years = {int(y) for y in YEAR_RE.findall(raw)}
    for meta in items:
        t = norm_text(meta.get("title") or "")
        if len(t) < 20 or len(t.split()) < 4 or " %s " % t not in text:
            continue
        if not any(" %s " % norm_text(f) in text for f in meta.get("families") or [] if len(f) > 1):
            continue
        if meta.get("year") and years and min(abs(int(meta["year"]) - y) for y in years) > 1:
            continue
        return status, meta
    return status, None


def coordinate_search(ref, rows=5):
    """An entry printed without a title (v3.2.0).  A record is accepted when the first author, the
    journal, the volume and the first page all agree and the years differ by one at most."""
    fams, page = cited_families(ref.get("authors")), _norm_pages(ref.get("pages")).split("-")[0]
    if ref.get("title") or not (fams and page and ref.get("journal") and ref.get("volume")) or "crossref" not in SOURCES:
        return "skipped", None
    import sources as _src
    status, items = _src.crossref_search(" ".join(str(ref.get(k) or "") for k in ("authors", "journal", "volume", "pages", "year"))[:250], fams[0], rows)
    for meta in items:
        sc = match_scores(ref, meta)
        if sc["first_author"] and sc["journal"] >= JOURNAL_OK and str(meta.get("volume") or "") == str(ref["volume"]) \
                and _norm_pages(meta.get("page")).split("-")[0] == page and (sc["year_diff"] or 0) <= 1:
            return status, meta
    return status, None


def _accept_raw_match(res, ref, meta, agg):
    """Fill `res` for a work recognised from the printed string.  True if accepted."""
    raw_n = " %s " % norm_text(ref.get("raw") or "")
    names = [c for c in meta.get("containers") or [] if c]
    res.update({"title_sim": 1.0, "author_ok": "yes", "found_title": meta["title"][:300],
                "found_journal": meta["container"], "year_found": meta["year"] or "",
                "suggested_doi": meta["doi"], "source": "crossref-text", "doi_status": "no-doi",
                "url": "https://doi.org/" + meta["doi"] if meta["doi"] else "", "lookup": "FOUND",
                "found_in": "crossref"})
    _attach_correction(res, ref, meta, agg)
    res["issues"].append("[INFO] recognised from the full text of the entry, because its fields could "
                         "not be separated reliably" if ref.get("title") or not ref.get("journal") else
                         "[INFO] the entry prints no title; first author, journal, volume, first page and year agree")
    if names and not any(" %s " % norm_text(c) in raw_n for c in names):
        res["issues"].append("[WARN] the record names '%s' as the source; compare it with the entry"
                             % meta["container"])
    res["issues"].append("[FIX] no DOI cited; crossref match found -> back-fill DOI %s" % meta["doi"])
    res["verdict"], res["severity"] = "NO_DOI_SUGGESTED", "WARN"


# template text left in the author field (v3.2.0)
PLACEHOLDER_AUTHOR_RE = re.compile(r"\b(first ?name|last ?name|another ?author|author ?(one|two|[a-c1-3])|(first|second|third) author|"
                                   r"(jane|john) doe|your name|name surname)\b", re.I)


def placeholder_authors(authors):
    names = [n.strip() for n in re.split(r";|\band\b|&", str(authors or "")) if n.strip()]
    return [n for n in names if PLACEHOLDER_AUTHOR_RE.search(n) and not re.fullmatch(r"(.*\W)?et al\.?", n, re.I)]


TITLE_EXACT = 0.93    # below this a matched title is reported as worded differently


def _norm_pages(v):
    v = re.sub(r"[\s.]", "", str(v or "").lower()).replace("\u2013", "-").replace("\u2014", "-")
    return re.sub(r"^(pp?|article|art|e-?locator)", "", v)


def _pages_differ(cited, found):
    """True only for a real conflict: '1273-96' equals '1273-1296', and a start page alone
    or an article number on one side only is not a conflict."""
    a, b = _norm_pages(cited), _norm_pages(found)
    if not a or not b or a == b:
        return False
    if ("-" in a) != ("-" in b):
        return a.split("-")[0] != b.split("-")[0] and "-" in b
    (a1, _, a2), (b1, _, b2) = a.partition("-"), b.partition("-")
    return a1 != b1 or not (a2.endswith(b2) or b2.endswith(a2))


ETAL_RE = re.compile(r"\bet\.? ?al\b|\bothers\b|\.\.\.|\u2026|\bgroup\b|\bcollaboration\b", re.I)


def norm_space(s):
    return _WS_RE.sub(" ", _TAG_RE.sub(" ", str(s or ""))).strip()


def title_word_changes(cited, found):
    """Words replaced in an otherwise matching title ('survey' for 'review'), or None (v3.1.1).
    Spacing, small function words, spelling variants and a missing subtitle are not reported."""
    na, nb = norm_text(cited), norm_text(found)
    if not na or not nb or na in nb or nb in na or na.replace(" ", "") == nb.replace(" ", ""):
        return None
    a, b = na.split(), nb.split()
    changed = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "replace":
            continue
        x, y = " ".join(a[i1:i2]), " ".join(b[j1:j2])
        if x in STOPWORDS and y in STOPWORDS or min(len(x), len(y)) < 3 or seq_ratio(x.replace(" ", ""), y.replace(" ", "")) >= 0.75:
            continue
        changed.append((x, y))
    return ("; ".join(c[0] for c in changed), "; ".join(c[1] for c in changed)) if changed else None


def field_differences(ref, meta, sc):
    """Differences in fields that do not decide the verdict (v3.1.0).  They were silently
    corrected or silently ignored before; now each one is reported."""
    out = []
    words = title_word_changes(ref.get("title"), meta.get("title"))
    if ref.get("title") and (sc["title"] < TITLE_EXACT or words):
        out.append("title is worded differently on the record: '%s'%s"
                   % (norm_space(meta.get("title"))[:160], " (cited '%s', record '%s')" % words if words else ""))
    fams, mf = cited_families(ref.get("authors")), meta.get("families") or []
    lead = re.split(r";| & | and ", str(ref.get("authors") or ""))[0]       # skip institutional authors
    if len(fams) > 1 and mf and len(lead.split()) <= 5 and not any(fams[0] == x or (len(fams[0]) >= 4 and (fams[0] in x or x in fams[0]))
                                        for x in mf if x):
        out.append("first author '%s' is not among the authors on the record (%s)"
                   % (fams[0], ", ".join((meta.get("authors_full") or [])[:3])))
    listed = [c for c in str(ref.get("authors") or "").split(";") if c.strip()]
    if len(listed) > 1 and len(listed) < len(mf) and not ETAL_RE.search("%s %s" % (ref.get("authors"), (ref.get("raw") or "")[:600])):
        out.append("the reference names %d authors, the record %d, and no 'et al.' is given"
                   % (len(listed), len(mf)))
    cv, mv = (re.sub(r"\D", "", str(x or "")) for x in (ref.get("volume"), meta.get("volume")))
    if cv and mv and cv != mv:
        out.append("volume differs: cited %s vs %s" % (ref["volume"], meta["volume"]))
    if _pages_differ(ref.get("pages"), meta.get("page")):
        out.append("pages differ: cited %s vs %s" % (ref["pages"], meta["page"]))
    return ["[WARN] FIELD_DIFFERS: " + x for x in out]


def _stems(title):
    return {t[:5] for t in norm_text(title).split() if len(t) > 3 and t not in STOPWORDS}


def _not_comparable(ref, meta):
    """Reason why a low title score on the cited DOI does not show another work (v3.2.0), or ''."""
    cited, found = ref.get("title") or "", meta.get("title") or ""
    if not cited or not found:
        return ""
    fams, mf = _families(ref, meta)
    year_ok = not (ref.get("year") and meta.get("year")) or abs(int(ref["year"]) - int(meta["year"])) <= 1
    if languages_differ(cited, found) and year_ok and not (fams and mf and _author_disjoint(ref, meta)):
        # without authors to compare, the cited title must not turn up under another DOI
        if fams and mf or multi_search(ref)["best"] is None:
            return "a title in another language than the one cited"
    # a preprint whose title was changed in a later version: the same authors in the same order (v3.3.0)
    if len(fams) >= 3 and len(fams) == len(mf) and sum(x == y for x, y in zip(fams, mf)) >= 0.8 * len(fams) and year_ok \
            and is_repository_copy(meta) and len(_stems(cited) & _stems(found)) >= 3:
        return "a preprint by the same authors under another title"
    # the DOI of the book or report that contains the chapter cited
    rest = norm_text(str(ref.get("raw") or "").replace(cited, " ")).split()
    book = norm_text(re.split(r"[(:]", found)[0]).split()[:12]
    if len(book) >= 4 and any(seq_ratio(_loose(" ".join(book)), _loose(" ".join(rest[k:k + len(book)]))) >= 0.85
                              for k in range(max(0, len(rest) - len(book)) + 1)):
        return "the volume that contains the chapter cited"
    return ""


def _venue_note(res, ref, meta):
    why = ("is a preprint or repository copy" if is_repository_copy(meta) or not meta.get("container") else
           "names its source in another language or by its series")
    res["issues"].append("[WARN] VENUE_UNCONFIRMED: the work exists, but the record found %s ('%s'); it neither "
                         "confirms nor contradicts the cited '%s' -- check the venue by hand"
                         % (why, meta.get("container") or meta.get("source") or "", ref["journal"]))


def check_reference(ref, online=True):
    """Check one normalised reference.  See the verdict table in the user guide."""
    res = _check_reference(ref, online)
    import datetime as _dt
    last = _dt.date.today().year + 1
    if online and ref.get("year") and int(ref["year"]) > last and res["severity"] != "ERROR" \
            and res["verdict"] not in ("NETWORK_ERROR", "LOOKUP_INCOMPLETE"):
        # v3.1.0: a year that has not begun cannot be right, whatever else matches
        res["issues"].append("[ERROR] IMPLAUSIBLE_YEAR: %s lies in the future%s" % (
            ref["year"], "; the matched record says %s" % res["year_found"] if res["year_found"] else ""))
        res["verdict"], res["severity"] = "IMPLAUSIBLE_YEAR", "ERROR"
    ph = placeholder_authors(ref.get("authors"))
    if online and ph and res["severity"] != "ERROR":
        res["issues"].append("[ERROR] PLACEHOLDER_AUTHORS: '%s' is template text, not a name" % "; ".join(ph)[:80])
        res["verdict"], res["severity"] = "PLACEHOLDER_AUTHORS", "ERROR"
    return res


def _check_reference(ref, online=True):
    res = blank_result(ref)
    off = offline_issues(ref)
    res["issues"] = [("[%s] " % s) + m for s, m in off]
    has_error = any(s == "ERROR" for s, _ in off)
    ghost = any("GHOST" in m for _, m in off)
    bad_syntax = any("BAD_DOI_SYNTAX" in m for _, m in off)
    doi = ref.get("doi") or ""

    if not online:
        if ghost:
            res["verdict"] = "GHOST"
        elif bad_syntax:
            res["verdict"] = "BAD_DOI_SYNTAX"
        elif has_error:
            res["verdict"] = "OFFLINE_FAIL"
        elif any(s == "WARN" for s, _ in off):
            res["verdict"] = "OFFLINE_SUSPECT"
        else:
            res["verdict"] = "OFFLINE_PASS"
        res["severity"] = "ERROR" if res["verdict"] in ERROR_VERDICTS else (
            "WARN" if res["verdict"] == "OFFLINE_SUSPECT" else "OK")
        return res

    if ghost:
        # v3.1.0: a printed entry whose fields could not be separated is not an empty one
        st, meta = coordinate_search(ref)
        if not meta:
            st, meta = raw_text_search(ref)
        if meta:
            res["issues"] = []
            _accept_raw_match(res, ref, meta, None)
        elif len(norm_text(ref.get("raw") or "").split()) >= 6:
            res["issues"] = ["[WARN] UNPARSED: author, title and source could not be separated and the "
                             "text matched no record -- check by hand"]
            res["verdict"], res["severity"] = "UNPARSED", "WARN"
            res["lookup"] = {"ok": "NOT_FOUND_INCOMPLETE", "error": "UNAVAILABLE"}.get(st, "")
        else:
            res["verdict"], res["severity"] = "GHOST", "ERROR"
        return res

    # ---------- online, DOI present ----------
    if doi and not bad_syntax:
        st, item = cr_get_work(doi)
        res["lookup"] = "FOUND" if st == 200 else ("" if st == 404 else "UNAVAILABLE")
        if st == -1:
            res["verdict"], res["severity"] = "NETWORK_ERROR", "WARN"
            res["issues"].append("[WARN] could not reach api.crossref.org")
            return res
        if st == 200 and item:
            meta = cr_extract(item)
            sc = match_scores(ref, meta)
            res.update({
                "title_sim": sc["title"], "journal_sim": sc["journal"],
                "author_ok": "yes" if (sc["first_author"] or sc["author_frac"] >= 0.5) else "no",
                "year_found": meta["year"] or "", "found_title": meta["title"][:300],
                "found_journal": meta["container"], "doi_status": "crossref:200",
                "source": "crossref", "url": "https://doi.org/" + doi,
            })
            ret, detail = retraction_status(doi, meta)
            if ret == "RETRACTED":
                res["retraction"] = "RETRACTED (%s)" % detail
                res["verdict"], res["severity"] = "RETRACTED", "ERROR"
                res["issues"].append("[ERROR] RETRACTED: " + detail)
                return res
            if ret == "CONCERN":
                res["retraction"] = "EXPRESSION_OF_CONCERN (%s)" % detail
                res["issues"].append("[WARN] expression of concern: " + detail)
            elif ret == "CORRECTED":
                res["retraction"] = "HAS_CORRECTION (%s)" % detail
                res["issues"].append("[INFO] has correction/erratum: " + detail)
            elif ret == "UNCHECKED":
                res["retraction"] = "NOT_CHECKED (%s)" % detail
                res["issues"].append("[INFO] retraction status not checked: " + detail)

            # some records hold only the words before the colon: 'NeRF' (v3.3.0)
            head = norm_text(re.split(r"[:?]", ref.get("title") or "")[0])
            if head and head != norm_text(ref["title"]) and head == norm_text(meta.get("title")) and sc["first_author"] \
                    and sc["author_frac"] >= 0.5:
                sc["title"] = max(sc["title"], TITLE_STRONG)
            title_given = bool(ref.get("title"))
            authors_ok = sc["first_author"] or sc["author_frac"] >= 0.5 or not ref.get("authors")
            year_ok = sc["year_diff"] is None or sc["year_diff"] <= 1
            journal_given = bool(ref.get("journal"))

            # the DOI, first author, journal and year agree: a misquoted title, not another work
            misquoted = (TITLE_WEAK <= sc["title"] < TITLE_STRONG and sc["first_author"] and year_ok
                         and journal_given and sc["journal"] >= JOURNAL_OK)
            if (not title_given) or sc["title"] >= TITLE_STRONG or misquoted:
                _attach_correction(res, ref, meta)
                if title_given and _author_disjoint(ref, meta):
                    res["issues"].append(
                        "[ERROR] AUTHOR_MISMATCH: the DOI and title are real, but none of the cited "
                        "authors appear on the record (actual authors: %s) -- typical of a "
                        "chimeric, AI-generated citation" % ", ".join((meta.get("authors_full") or [])[:4]))
                    res["verdict"], res["severity"] = "AUTHOR_MISMATCH", "ERROR"
                    return res
                if title_given and not authors_ok:
                    res["issues"].append("[WARN] cited authors do not match Crossref authors")
                if sc["year_diff"] is not None and sc["year_diff"] > 1:
                    res["issues"].append("[WARN] year differs: cited %s vs %s"
                                         % (ref.get("year"), meta["year"]))
                if sc["journal"] < JOURNAL_OK and venue_unconfirmed(ref, meta):
                    _venue_note(res, ref, meta)
                    res["verdict"], res["severity"] = "VERIFIED_WARN", "WARN"
                    return res
                acr = journal_given and sc["journal"] < JOURNAL_BAD and unknown_acronym(ref)
                if journal_given and sc["journal"] < JOURNAL_BAD and not acr:
                    reg = cr_journal_registry(ref["journal"])
                    extra = ""
                    if reg is not None:
                        rsc, rtitle, rissn = reg
                        if rsc < REGISTRY_MIN:
                            extra = ("; cited journal not found in Crossref registry "
                                     "-> possibly fabricated journal name")
                            res["issues"].append("[ERROR] JOURNAL_UNRECOGNIZED: '%s' has no close "
                                                 "match in Crossref journal registry" % ref["journal"])
                        else:
                            extra = ("; registry knows '%s' (ISSN %s) but this paper "
                                     "was NOT published there" % (rtitle, rissn))
                    res["issues"].append("[ERROR] JOURNAL_MISMATCH: cited '%s' but DOI is in '%s'%s"
                                         % (ref["journal"], meta["container"], extra))
                    res["verdict"], res["severity"] = "JOURNAL_MISMATCH", "ERROR"
                    return res
                diffs = field_differences(ref, meta, sc)
                res["issues"] += diffs
                if journal_given and sc["journal"] < JOURNAL_OK:
                    res["issues"].append("[WARN] journal name only loosely matches '%s' -- check abbreviation"
                                         % meta["container"])
                    res["verdict"] = "VERIFIED_WARN"
                elif not authors_ok or (sc["year_diff"] or 0) > 1:
                    res["verdict"] = "VERIFIED_WARN"
                elif diffs and journal_given and title_given:
                    res["verdict"] = "VERIFIED_WARN"
                elif not journal_given or not title_given:
                    res["verdict"] = "VERIFIED_WARN"
                    res["issues"].append("[WARN] verified by DOI but reference is missing %s"
                                         % ("journal" if not journal_given else "title"))
                else:
                    res["verdict"] = "VERIFIED"
                res["severity"] = "OK" if res["verdict"] == "VERIFIED" else "WARN"
                return res

            other = _not_comparable(ref, meta)
            if other:                     # v3.2.0
                res["issues"].append("[WARN] the DOI leads to '%s', %s -- compare by hand" % (norm_space(meta["title"])[:120], other))
                res["verdict"], res["severity"] = "PARTIAL_MATCH", "WARN"
                return res
            if sc["title"] < TITLE_WEAK or (ref.get("authors") and _author_disjoint(ref, meta)):
                res["issues"].append("[ERROR] DOI_MISMATCH: DOI resolves to a DIFFERENT paper: '%s'"
                                     % meta["title"][:120])
                agg = multi_search(ref)
                _record_search(res, agg)
                cand = agg["best"]
                if cand:
                    csc, cmeta = cand
                    res["suggested_doi"] = cmeta["doi"]
                    _attach_correction(res, ref, cmeta, agg)
                    res["issues"].append("[FIX] correct DOI is probably %s ('%s', %s) [%s]"
                                         % (cmeta["doi"], cmeta["container"], cmeta["year"],
                                            cmeta.get("source", "")))
                elif _fabrication_consensus(agg):
                    res["issues"].append(
                        "[ERROR] the cited title was not found in %s either: the DOI was "
                        "borrowed from an unrelated paper and the cited work itself is probably "
                        "fabricated" % "/".join(agg["answered"]))
                res["verdict"], res["severity"] = "DOI_MISMATCH", "ERROR"
                return res

            res["issues"].append("[WARN] partial title match (%.2f) -- verify manually" % sc["title"])
            res["verdict"], res["severity"] = "PARTIAL_MATCH", "WARN"
            return res

        if st == 404:
            res["doi_status"] = "crossref:404"
            hx = handle_exists(doi)
            if hx is True:
                dc = datacite_get(doi)
                if dc:
                    sc = match_scores(ref, dc)
                    res.update({"title_sim": sc["title"], "found_title": dc["title"][:300],
                                "found_journal": dc["container"], "year_found": dc["year"] or "",
                                "source": "datacite", "doi_status": "datacite:200",
                                "url": "https://doi.org/" + doi})
                    if ref.get("title") and sc["title"] >= TITLE_STRONG and _author_disjoint(ref, dc):
                        res["author_ok"] = "no"
                        res["verdict"], res["severity"] = "AUTHOR_MISMATCH", "ERROR"
                        res["issues"].append("[ERROR] AUTHOR_MISMATCH: the DOI and title are real, but none of "
                                             "the cited authors appear on the DataCite record")
                    elif (not ref.get("title")) or sc["title"] >= TITLE_STRONG:
                        res["verdict"], res["severity"] = "VERIFIED_DATACITE", "WARN"
                        res["issues"].append("[INFO] registered at DataCite (dataset/preprint), not Crossref")
                        if sc["journal"] < JOURNAL_OK and venue_unconfirmed(ref, dc):
                            _venue_note(res, ref, dc)
                    elif _not_comparable(ref, dc) or sc["title"] >= TITLE_WEAK:      # as for Crossref records (v3.2.0)
                        res["verdict"], res["severity"] = "PARTIAL_MATCH", "WARN"
                        res["issues"].append("[WARN] the DOI leads to '%s'%s -- compare by hand" % (
                            norm_space(dc["title"])[:120], ", " + _not_comparable(ref, dc) if _not_comparable(ref, dc) else ""))
                    else:
                        res["verdict"], res["severity"] = "DOI_MISMATCH", "ERROR"
                        res["issues"].append("[ERROR] DataCite record does not match cited title")
                    return res
                if dc is False:
                    res["lookup"] = "UNAVAILABLE"
                    res["verdict"], res["severity"] = "NETWORK_ERROR", "WARN"
                    res["issues"].append("[WARN] DOI exists (doi.org), is not in Crossref, and DataCite "
                                         "did not answer -- rerun later")
                    return res
                res["verdict"], res["severity"] = "DOI_NOT_IN_CROSSREF", "WARN"
                res["issues"].append("[WARN] DOI exists (doi.org) but is not in Crossref/DataCite -- verify manually")
                res["url"] = "https://doi.org/" + doi
                return res
            if hx is False:
                res["issues"].append("[ERROR] DOI_NOT_FOUND: DOI does not exist in the DOI system at all (fake DOI)")
                agg = multi_search(ref)
                _record_search(res, agg)
                cand = agg["best"]
                if cand:
                    csc, cmeta = cand
                    res["suggested_doi"] = cmeta["doi"]
                    res["found_title"] = cmeta["title"][:300]
                    res["found_journal"] = cmeta["container"]
                    _attach_correction(res, ref, cmeta, agg)
                    res["issues"].append("[FIX] real DOI is probably %s ('%s', %s) [%s]"
                                         % (cmeta["doi"], cmeta["container"], cmeta["year"],
                                            cmeta.get("source", "")))
                elif _fabrication_consensus(agg):
                    res["issues"].append(
                        "[ERROR] no work with this title exists in %s: the whole reference is "
                        "probably fabricated" % "/".join(agg["answered"]))
                res["verdict"], res["severity"] = "DOI_NOT_FOUND", "ERROR"
                res["doi_status"] = "handle:404"
                return res
            res["verdict"], res["severity"] = "NETWORK_ERROR", "WARN"
            res["lookup"] = "UNAVAILABLE"
            res["issues"].append("[WARN] Crossref 404 and doi.org unreachable -- rerun later")
            return res

        res["verdict"], res["severity"] = "NETWORK_ERROR", "WARN"
        res["issues"].append("[WARN] Crossref returned HTTP %s -- rerun later" % st)
        return res

    # ---------- online, no (valid) DOI ----------
    agg = multi_search(ref)
    _record_search(res, agg)
    cand = agg["best"]
    if cand:
        sc, cmeta = cand
        res.update({
            "title_sim": sc["title"], "journal_sim": sc["journal"],
            "author_ok": "yes" if (sc["first_author"] or sc["author_frac"] >= 0.5) else "no",
            "found_title": cmeta["title"][:300], "found_journal": cmeta["container"],
            "year_found": cmeta["year"] or "", "suggested_doi": cmeta["doi"],
            "source": cmeta.get("source", "crossref") + "-search", "doi_status": "no-doi",
            "url": ("https://doi.org/" + cmeta["doi"]) if cmeta["doi"] else "",
        })
        _attach_correction(res, ref, cmeta, agg)
        rec_is_book = (cmeta.get("type") or "") in (
            "book-chapter", "book", "monograph", "reference-entry", "edited-book", "reference-book")
        no_venue = ref.get("venue_is_publisher")
        if sc["journal"] < JOURNAL_OK and venue_unconfirmed(ref, cmeta):
            _venue_note(res, ref, cmeta)
        elif sc["journal"] < JOURNAL_BAD and cmeta.get("container") and (
                (no_venue and not rec_is_book) or (not no_venue and rec_is_book and (sc["year_diff"] or 0) > 1)):
            # a review of the book cited, or a later reprint of the article cited: not the same record
            res["corrected"], res["corrected_apa"], res["suggested_doi"] = None, "", ""
            res["issues"].append("[WARN] the closest record (%s, '%s', %s) looks like a reprint or a review of "
                                 "the work cited -- compare by hand"
                                 % (cmeta["doi"] or cmeta.get("source"), cmeta["container"], cmeta["year"]))
            res["verdict"], res["severity"] = "PARTIAL_MATCH", "WARN"
            return res
        elif no_venue:
            pass                              # a publisher was cited, so there is no journal to compare
        elif ref.get("journal") and cmeta.get("container") and sc["journal"] < JOURNAL_BAD \
                and unknown_acronym(ref):
            res["issues"].append("[WARN] journal name only loosely matches '%s' -- check abbreviation" % cmeta["container"])
        elif ref.get("journal") and cmeta.get("container") and sc["journal"] < JOURNAL_BAD:
            res["issues"].append("[ERROR] found the paper (%s) but in journal '%s', not the cited '%s'"
                                 % (cmeta["doi"] or cmeta.get("source"), cmeta["container"], ref["journal"]))
            res["verdict"], res["severity"] = "JOURNAL_MISMATCH", "ERROR"
            return res
        if sc["year_diff"] is not None and sc["year_diff"] > 1:
            res["issues"].append("[WARN] year differs: cited %s vs %s" % (ref.get("year"), cmeta["year"]))
        if not is_repository_copy(cmeta):
            res["issues"] += field_differences(ref, cmeta, sc)
        if bad_syntax:
            res["issues"].append("[FIX] malformed DOI; the work exists -> use DOI %s" % cmeta["doi"])
            res["verdict"], res["severity"] = "BAD_DOI_SYNTAX", "ERROR"
            return res
        if cmeta["doi"]:
            res["issues"].append("[FIX] no DOI cited; %s match found -> back-fill DOI %s"
                                 % (cmeta.get("source", "crossref"), cmeta["doi"]))
            res["verdict"], res["severity"] = "NO_DOI_SUGGESTED", "WARN"
        else:
            res["issues"].append("[INFO] found in %s (record has no DOI)" % cmeta.get("source"))
            res["verdict"], res["severity"] = "VERIFIED_NO_DOI", "WARN"
        return res

    if agg["chimera"] and any(x in SCHOLARLY_GENERAL for x in agg["failed"]):
        # v3.1.1: the index that did not answer may hold the work under the cited authors
        sc, cmeta = agg["chimera"]
        res["lookup"] = "NOT_FOUND_INCOMPLETE"
        res["issues"].append("[WARN] LOOKUP_INCOMPLETE: a work with this title exists under other authors (%s: %s), "
                             "but %s did not answer -- undecided, rerun later"
                             % (cmeta["doi"] or cmeta.get("source"), ", ".join((cmeta.get("authors_full") or [])[:3]),
                                ", ".join(x for x in agg["failed"] if x in SCHOLARLY_GENERAL)))
        res["verdict"], res["severity"] = "LOOKUP_INCOMPLETE", "WARN"
        return res
    if agg["chimera"] and weak_author_evidence(ref, agg["chimera"][1]):
        # v3.1.1: a repository record without a DOI, or an institution as author, is no ground to accuse
        sc, cmeta = agg["chimera"]
        res.update({"title_sim": sc["title"], "found_title": cmeta["title"][:300],
                    "found_journal": cmeta["container"], "year_found": cmeta["year"] or ""})
        res["issues"].append("[WARN] a work with this title is filed under other authors (%s: %s), but the record is a "
                             "repository entry or the cited author is an institution -- compare by hand"
                             % (cmeta["doi"] or cmeta.get("source"), ", ".join((cmeta.get("authors_full") or [])[:4])))
        res["verdict"], res["severity"] = "PARTIAL_MATCH", "WARN"
        return res
    if agg["chimera"]:
        sc, cmeta = agg["chimera"]
        res.update({"title_sim": sc["title"], "found_title": cmeta["title"][:300],
                    "found_journal": cmeta["container"], "year_found": cmeta["year"] or "",
                    "suggested_doi": cmeta["doi"], "author_ok": "no",
                    "source": cmeta.get("source", "") + "-search", "doi_status": "no-doi"})
        _attach_correction(res, ref, cmeta, agg)
        res["issues"].append(
            "[ERROR] AUTHOR_MISMATCH: a work with this title exists (%s) but none of the cited "
            "authors wrote it (actual: %s)" % (cmeta["doi"] or cmeta.get("source"),
                                               ", ".join((cmeta.get("authors_full") or [])[:4])))
        res["verdict"], res["severity"] = "AUTHOR_MISMATCH", "ERROR"
        return res

    # nothing found by title: read the printed entry once more as a whole
    if ref.get("raw") and not bad_syntax:
        st, meta = raw_text_search(ref)
        if meta:
            _accept_raw_match(res, ref, meta, agg)
            return res

    # nothing found by search
    if bad_syntax:
        res["verdict"], res["severity"] = "BAD_DOI_SYNTAX", "ERROR"
        return res
    if not agg["answered"] and agg["failed"]:
        res["verdict"], res["severity"] = "NETWORK_ERROR", "WARN"
        res["issues"].append("[WARN] no bibliographic index answered (%s) -- rerun later"
                             % "/".join(agg["failed"]))
        return res
    _closest_hint(res, agg)
    general_failed = [x for x in agg["failed"] if x in SCHOLARLY_GENERAL]
    if ref.get("journal"):
        reg = cr_journal_registry(ref["journal"])
        # v3.1.0: every absence verdict, including NOT_FOUND_ANYWHERE, now passes the
        # same gate; an unanswered service leads to LOOKUP_INCOMPLETE, never to ERROR.
        if general_failed or (reg is None and _fabrication_consensus(agg)):
            down = general_failed + (["journal registry"] if reg is None else [])
            res["lookup"] = "NOT_FOUND_INCOMPLETE"
            res["issues"].append("[WARN] LOOKUP_INCOMPLETE: nothing found in %s, but %s did not answer "
                                 "-- undecided, rerun later"
                                 % ("/".join(agg["answered"]) or "any index", ", ".join(down)))
            res["verdict"], res["severity"] = "LOOKUP_INCOMPLETE", "WARN"
            return res
        rsc, rtitle, rissn = reg if reg is not None else (0.0, None, None)
        kind = ref.get("type") or ""
        if kind in NON_ARTICLE_TYPES or (kind == "other" and rsc < REGISTRY_MIN):
            # books, chapters, theses, reports and web pages are covered too unevenly for
            # an absence to mean anything (v3.1.0)
            res["issues"].append("[WARN] %s not found in %s; these indexes cover such sources unevenly "
                                 "-- check by hand" % ("source" if kind == "other" else kind,
                                                       "/".join(agg["answered"]) or "any index"))
            res["verdict"], res["severity"] = "UNVERIFIABLE_TYPE", "WARN"
            return res
        if rsc < REGISTRY_MIN and _fabrication_consensus(agg) and ref.get("title"):
            st, meta = last_witness(ref)
            if meta:
                res.update({"title_sim": 1.0, "author_ok": "yes", "found_title": meta["title"][:300], "found_journal": meta["container"],
                            "year_found": meta["year"] or "", "source": "openreview", "url": meta["url"], "lookup": "FOUND",
                            "found_in": "openreview"})
                res["issues"].append("[INFO] found in OpenReview (%s); the record has no DOI%s"
                                     % (meta["url"], ", venue '%s'" % meta["container"] if meta["container"] else ""))
                sc = match_scores(ref, meta)
                res["title_sim"], res["journal_sim"] = sc["title"], sc["journal"]
                if norm_text(ref["title"]) != norm_text(meta["title"]):
                    res["issues"].append("[WARN] FIELD_DIFFERS: title is worded differently on the record: '%s'" % meta["title"][:200])
                if meta["containers"] and sc["journal"] < JOURNAL_BAD \
                        and not re.search(r"\bmachine learning research\b", norm_text(ref["journal"])):      # the series of ICML, AISTATS, COLT
                    res["issues"].append("[ERROR] JOURNAL_MISMATCH: cited '%s', but OpenReview names '%s'"
                                         % (ref["journal"], meta["container"]))
                    res["verdict"], res["severity"] = "JOURNAL_MISMATCH", "ERROR"
                    return res
                res["verdict"], res["severity"] = "VERIFIED_NO_DOI", "WARN"
                return res
            if st == "error":
                res["sources_failed"] = "/".join(agg["failed"] + ["openreview"])
                res["lookup"] = "NOT_FOUND_INCOMPLETE"
                res["issues"].append("[WARN] LOOKUP_INCOMPLETE: nothing found in %s, but OpenReview did not answer -- undecided, "
                                     "rerun later" % "/".join(agg["answered"]))
                res["verdict"], res["severity"] = "LOOKUP_INCOMPLETE", "WARN"
                return res
        gap = coverage_gap(ref, rsc)
        if gap:
            res["issues"].append("[WARN] not found in %s, but %s; the indexes cover such works unevenly, so their silence says "
                                 "little -- check by hand" % ("/".join(agg["answered"]) or "any index", gap))
            res["verdict"], res["severity"] = "UNVERIFIABLE_TYPE", "WARN"
            return res
        if UNREGISTERED_VENUE_RE.search(norm_text(ref["journal"])):
            res["issues"].append("[WARN] not found in %s, but USENIX proceedings carry no DOI and are indexed "
                                 "unevenly -- look the paper up at usenix.org" % ("/".join(agg["answered"]) or "any index"))
            res["verdict"], res["severity"] = "UNVERIFIABLE_TYPE", "WARN"
            return res
        if _fabrication_consensus(agg):
            if rsc < REGISTRY_MIN:
                res["issues"].append("[ERROR] article not found in %s AND journal '%s' is not in the "
                                     "Crossref registry -- possibly fabricated reference/journal, or a "
                                     "source these indexes do not cover"
                                     % ("/".join(agg["answered"]), ref["journal"]))
                res["verdict"], res["severity"] = "NOT_FOUND_ANYWHERE", "ERROR"
                return res
            res["issues"].append(
                "[ERROR] LIKELY_FABRICATED: journal '%s' exists (ISSN %s) but no article with this "
                "title is indexed in %s" % (rtitle, rissn, "/".join(agg["answered"])))
            res["verdict"], res["severity"] = "LIKELY_FABRICATED", "ERROR"
            return res
        known = ("journal '%s' exists (ISSN %s)" % (rtitle, rissn) if rsc >= REGISTRY_MIN else
                 "journal '%s' was not confirmed in the Crossref registry" % ref["journal"])
        res["issues"].append("[WARN] %s and this article was not found, but fewer than two general "
                             "indexes were consulted (%s) -- verify manually"
                             % (known, "/".join(agg["answered"]) or "none"))
        res["verdict"], res["severity"] = "NOT_FOUND_IN_CROSSREF", "WARN"
        return res
    if general_failed:
        res["issues"].append("[WARN] LOOKUP_INCOMPLETE: %s did not answer -- undecided, rerun later"
                             % ", ".join(general_failed))
        res["verdict"], res["severity"] = "LOOKUP_INCOMPLETE", "WARN"
        return res
    res["issues"].append("[WARN] non-journal or web reference not found in %s -- automatic "
                         "verification limited; check the book/web source by hand"
                         % ("/".join(agg["answered"]) or "any index"))
    res["verdict"], res["severity"] = "UNVERIFIABLE_TYPE", "WARN"
    return res


REPORT_RE = re.compile(r"\b(technical (paper|report|note|bulletin)|working paper|discussion paper|report no|bulletin no|preprint no|press release)\b")


def coverage_gap(ref, registry_score):
    """Why the silence of Crossref and OpenAlex is weak evidence for this entry, or '' (v3.2.0).
    A journal that Crossref has registered deposits its articles there, so silence keeps its weight."""
    if registry_score >= REGISTRY_MIN:
        return ""
    if not_english(ref.get("title")) or not_english(ref.get("journal")):
        return "the work is not in English and its journal is not registered with Crossref"
    if ref.get("year") and int(ref["year"]) < 1980:
        return "the work appeared before 1980 in a journal not registered with Crossref"
    if REPORT_RE.search(norm_text(ref.get("journal") or "")):
        return "it is a report"
    if re.search(r"https?://|\bretrieved from\b", str(ref.get("journal") or ""), re.I):
        return "it is a web page"
    if unknown_abbreviation(ref, registry_score):
        return "its journal is given only by an abbreviation that the register does not recognise"
    if unknown_acronym(ref, lambda j: (registry_score, "", "")):
        return "its journal is given only by an acronym that no register expands"
    return ""


def last_witness(ref):
    """OpenReview, asked before a work in a journal or conference unknown to Crossref is reported
    as not found (v3.3.0).  A record counts only when title and authors both agree."""
    import sources as _src
    status, items = _src.openreview_search(ref["title"])
    good = [(match_scores(ref, m), m) for m in items]
    good = [(sc["journal"], bool(m["containers"]), k, m) for k, (sc, m) in enumerate(good)
            if sc["title"] >= 0.90 and m["families"] and (sc["first_author"] or sc["author_frac"] >= 0.5)]
    if not good:
        return status, None
    # one paper may be held several times (submission, DBLP mirror): the record that agrees on the venue speaks
    return "ok", max(good, key=lambda g: (g[0], g[1], -g[2]))[3]


def _record_search(res, agg):
    """Record which indexes answered and what the search as a whole established:
    FOUND, NOT_FOUND_COMPLETE (both general indexes answered, nothing matched),
    NOT_FOUND_INCOMPLETE (a general index failed or was switched off) or UNAVAILABLE."""
    res["sources_answered"] = "/".join(agg["answered"])
    res["sources_failed"] = "/".join(agg["failed"])
    if agg["best"] or agg["chimera"]:
        res["lookup"] = "FOUND"
    elif _fabrication_consensus(agg):
        res["lookup"] = "NOT_FOUND_COMPLETE"
    else:
        res["lookup"] = "NOT_FOUND_INCOMPLETE" if agg["answered"] else "UNAVAILABLE"
    res["found_in"] = "/".join(agg["found_in"])


def _fabrication_consensus(agg):
    """'Not found' counts as evidence of fabrication only when both general-purpose
    indexes (Crossref and OpenAlex) answered the query.  A failed index is never
    evidence.  PubMed can confirm a work but cannot testify to its absence, because it
    covers only biomedicine (v3.1.0; until v3.0.3 any two answering indexes sufficed)."""
    return all(x in agg["answered"] for x in SCHOLARLY_GENERAL)


def _closest_hint(res, agg):
    if agg.get("closest"):
        sc, m = agg["closest"]
        res["closest_match"] = "%s | %s | %s | %s" % (
            m.get("doi") or m.get("source"), (m.get("title") or "")[:150],
            m.get("container") or "", m.get("year") or "")
        res["issues"].append("[HINT] closest real work (title similarity %.2f, NOT a verified "
                             "correction): %s" % (sc["title"], res["closest_match"]))


# --------------------------------------------------------------------------
# cross-reference (duplicates) + manuscript orphan scan
# --------------------------------------------------------------------------
def find_duplicates(refs):
    """Returns list of issue strings keyed by ref id."""
    issues = {}
    by_doi = {}
    for r in refs:
        d = r.get("doi")
        if d:
            by_doi.setdefault(d, []).append(r["id"])
    for d, ids in by_doi.items():
        if len(ids) > 1:
            for i in ids:
                issues.setdefault(i, []).append(
                    "[WARN] DUPLICATE: DOI %s also used by ref(s) %s"
                    % (d, ",".join(x for x in ids if x != i)))
    titles = [(r["id"], norm_text(r.get("title") or "")) for r in refs if r.get("title")]
    for i in range(len(titles)):
        for k in range(i + 1, len(titles)):
            if titles[i][1] and len(titles[i][1]) > 20 and \
               seq_ratio(titles[i][1], titles[k][1]) >= 0.92:
                issues.setdefault(titles[i][0], []).append(
                    "[WARN] DUPLICATE: title nearly identical to ref %s" % titles[k][0])
                issues.setdefault(titles[k][0], []).append(
                    "[WARN] DUPLICATE: title nearly identical to ref %s" % titles[i][0])
    return issues


def read_manuscript_text(path):
    if path.lower().endswith(".docx"):
        import zipfile
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "ignore")
        return re.sub(r"<[^>]+>", " ", xml)
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


CITE_RE = re.compile(r"\[(\d{1,3}(?:\s*[-–]\s*\d{1,3})?(?:\s*,\s*\d{1,3}(?:\s*[-–]\s*\d{1,3})?)*)\]")


def manuscript_citations(text):
    cited = set()
    for m in CITE_RE.finditer(text):
        for part in m.group(1).split(","):
            part = part.strip()
            if re.match(r"^\d+\s*[-–]\s*\d+$", part):
                a, b = re.split(r"[-–]", part)
                a, b = int(a), int(b)
                if 0 < a <= b <= a + 50:
                    cited.update(range(a, b + 1))
            elif part.isdigit():
                cited.add(int(part))
    return cited


def orphan_check(refs, manuscript_path):
    text = read_manuscript_text(manuscript_path)
    cited = manuscript_citations(text)
    ids = set()
    for r in refs:
        try:
            ids.add(int(r["id"]))
        except (ValueError, TypeError):
            pass
    orphans = sorted(c for c in cited if c not in ids)      # cited but no entry
    uncited = sorted(i for i in ids if i not in cited)      # entry but never cited
    return orphans, uncited


# --------------------------------------------------------------------------
# output
# --------------------------------------------------------------------------
CSV_COLS = ["id", "verdict", "severity", "title_sim", "journal_sim", "author_ok",
            "year_cited", "year_found", "cited_title", "found_title",
            "cited_journal", "found_journal", "doi", "doi_status",
            "suggested_doi", "retraction", "lookup", "sources_answered", "sources_failed",
            "first_pass_verdict", "found_in", "closest_match", "alternative_records", "corrected_apa", "issues", "url"]


def write_csv(results, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLS, extrasaction="ignore")
        w.writeheader()
        for r in results:
            row = dict(r)
            row["issues"] = " | ".join(r.get("issues") or [])
            row["alternative_records"] = " || ".join(r.get("alternative_records") or [])
            w.writerow(row)


CORRECTABLE = {"NO_DOI_SUGGESTED", "DOI_NOT_FOUND", "DOI_MISMATCH", "JOURNAL_MISMATCH",
               "AUTHOR_MISMATCH", "BAD_DOI_SYNTAX", "VERIFIED_WARN", "VERIFIED_NO_DOI"}
REMOVE_VERDICTS = {"LIKELY_FABRICATED", "NOT_FOUND_ANYWHERE", "GHOST"}
_FIELD_ALIASES = {"doi": _DOI_KEYS, "title": _TITLE_KEYS, "journal": _JOURNAL_KEYS,
                  "authors": _AUTHOR_KEYS, "year": _YEAR_KEYS, "volume": _VOL_KEYS,
                  "issue": _ISSUE_KEYS, "pages": _PAGE_KEYS}


def _key_for(orig, field):
    if isinstance(orig, dict):
        for k in orig:
            if k.lower().replace("-", "_").replace(" ", "_") in _FIELD_ALIASES[field]:
                return k
    return field


def _same(a, b):
    return norm_text(str(a or "")) == norm_text(str(b or ""))


def write_fixed(refs, results, path):
    """Write a corrected copy of the refs file.

    * correctable verdicts with a confirmed registry record: every bibliographic
      field is replaced by the registry's value (changes listed in _fix_note);
    * a suggested DOI without a full record: the DOI is back-filled;
    * RETRACTED: flagged for replacement;
    * LIKELY_FABRICATED / NOT_FOUND_ANYWHERE / GHOST, and fake DOIs with no real
      counterpart: flagged REMOVE_OR_REPLACE (nothing is invented).
    Returns the number of entries changed."""
    by_id = {r["id"]: r for r in results}
    out, fixed = [], 0
    for ref in refs:
        orig = ref.get("_orig")
        entry = dict(orig) if isinstance(orig, dict) else {
            k: v for k, v in ref.items() if not k.startswith("_") and k != "raw" and v not in (None, "")}
        res = by_id.get(ref["id"], {})
        verdict = res.get("verdict")
        rec = res.get("corrected")
        sug = res.get("suggested_doi")
        if rec and verdict in CORRECTABLE:
            changes, before = [], {}
            for field in ("authors", "year", "title", "journal", "volume", "issue", "pages", "doi"):
                new = rec.get(field)
                if new in (None, ""):
                    continue
                old = ref.get(field)
                if field == "authors" and old and cited_families(old)[:1] == cited_families(new)[:1] \
                        and verdict not in ("AUTHOR_MISMATCH",):
                    continue          # same first author: keep the user's author formatting
                if not _same(old, new):
                    entry[_key_for(orig, field)] = new
                    before[field] = old if old not in (None, "") else ""
                    changes.append("%s: '%s' -> '%s'" % (field, str(old or "")[:60], str(new)[:60]))
            if changes:
                # full, untruncated trail from the original citation to the proposal
                entry["_original"] = before
                entry["_source_record"] = {"index": rec.get("source_index") or "", "doi": rec.get("doi") or ""}
                if res.get("alternative_records"):
                    entry["_alternative_records"] = res["alternative_records"]
                entry["_fix_note"] = ("corrected from %s record (%s): %s"
                                      % (rec.get("source_index") or "registry", verdict, "; ".join(changes)))
                fixed += 1
        elif sug and verdict in ("NO_DOI_SUGGESTED", "DOI_NOT_FOUND", "DOI_MISMATCH"):
            old = ref.get("doi") or ""
            entry[_key_for(orig, "doi")] = sug
            entry["_fix_note"] = ("auto back-filled DOI %s (was '%s'); verify journal/volume/pages "
                                  "against: %s" % (sug, old, res.get("found_title", "")[:120]))
            fixed += 1
        if verdict == "RETRACTED":
            entry["_fix_note"] = ("NEEDS HUMAN FIX (RETRACTED): replace or justify citing a retracted "
                                  "work; %s" % res.get("retraction", ""))
        elif verdict in REMOVE_VERDICTS or (verdict == "DOI_NOT_FOUND" and not sug):
            entry["_fix_note"] = ("REMOVE_OR_REPLACE (%s): no such work could be found; do not keep "
                                  "this citation unless you hold the source in hand. %s"
                                  % (verdict, ("Closest real work: " + res["closest_match"])
                                     if res.get("closest_match") else ""))
        elif verdict == "JOURNAL_MISMATCH" and not rec:
            entry["_fix_note"] = ("NEEDS HUMAN FIX (JOURNAL_MISMATCH): actual journal per registry = '%s'"
                                  % res.get("found_journal", ""))
        out.append(entry)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    return fixed


def write_apa(refs, results, path):
    """Corrected APA 7 reference list (Markdown).  Verified/corrected entries use the
    registry record; entries that could not be confirmed are listed separately and
    are never silently 'repaired'."""
    by_id = {r["id"]: r for r in results}
    good, bad, seen = [], [], {}
    for ref in refs:
        res = by_id.get(ref["id"], {})
        if res.get("corrected") and res.get("verdict") not in REMOVE_VERDICTS | {"RETRACTED"}:
            key = res["corrected"].get("doi") or norm_text(res["corrected"].get("title"))
            if key in seen:     # two cited entries resolved to the same work
                bad.append("- [%s] same work as entry [%s] after correction; keep one"
                           % (ref["id"], seen[key]))
                continue
            seen[key] = ref["id"]
            good.append(res["corrected_apa"])
        else:
            bad.append("- [%s] %s -- %s" % (ref["id"], (ref.get("title") or ref.get("raw") or "")[:160],
                                           res.get("verdict", "")))
    good.sort(key=lambda x: norm_text(x))
    with open(path, "w", encoding="utf-8") as f:
        f.write("# Corrected reference list (APA 7)\n\n")
        f.write("\n\n".join(good) + "\n")
        if bad:
            f.write("\n## Entries that could NOT be confirmed (remove, replace, or verify by hand)\n\n")
            f.write("\n".join(bad) + "\n")
    return len(good), len(bad)


def p(msg=""):
    if not QUIET:
        print(msg)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
KNOWN_LONG_FLAGS = {"offline", "csv", "json", "fix", "mailto", "manuscript",
                    "limit", "only", "sleep", "timeout", "no-cache", "quiet",
                    "version", "help", "live", "sources", "apa", "cache", "cache-days", "recheck", "recheck-wait"}


def fix_argv(argv):
    """Tolerate en/em-dash typos like '–offline' pasted from rich text."""
    out = []
    for a in argv:
        b = a.replace("–", "-").replace("—", "-").replace("−", "-")
        m = re.match(r"^-([A-Za-z][A-Za-z\-]+)(=.*)?$", b)
        if m and m.group(1).lower() in KNOWN_LONG_FLAGS:
            b = "-" + b
        out.append(b)
    return out


def main(argv=None):
    global MAILTO, CACHE, CACHE_PATH, CACHE_DIRTY, CACHE_MAX_AGE_S, SLEEP_S, TIMEOUT_S, QUIET, SOURCES
    import argparse
    ap = argparse.ArgumentParser(
        description="Forensic reference checker: fabricated references, fake DOIs, chimeric "
                    "author lists, wrong/forged journals, retractions, ghost/orphan refs "
                    "(Crossref + OpenAlex + PubMed + doi.org + DataCite).")
    ap.add_argument("refs", help="reference list: .json, .bib, .ris, .txt/.md (pasted list) or "
                                 ".docx (manuscript; the References section is extracted)")
    ap.add_argument("--offline", action="store_true",
                    help="offline checks only (no network): DOI syntax, fake-DOI "
                         "patterns, ghost entries, duplicates, years")
    ap.add_argument("--mailto", default="",
                    help="your real e-mail for the Crossref polite pool (recommended)")
    ap.add_argument("--csv", dest="csv_path", default="",
                    help="write the full report to this CSV (Excel-friendly UTF-8)")
    ap.add_argument("--json", dest="json_path", default="", help="write full JSON report")
    ap.add_argument("--fix", dest="fix_path", default="",
                    help="write a corrected refs file with suggested DOIs back-filled")
    ap.add_argument("--manuscript", default="",
                    help="manuscript text (.txt/.tex/.md/.docx) for orphan/uncited check")
    ap.add_argument("--apa", dest="apa_path", default="",
                    help="write a corrected APA 7 reference list (Markdown) to this file")
    ap.add_argument("--sources", default=",".join(SOURCES),
                    help="indexes searched to FIND a reference, in order "
                         "(default: crossref,openalex,pubmed)")
    ap.add_argument("--cache", default="", help="path of the response cache "
                    "(default: .refcheck_cache.json next to the input)")
    ap.add_argument("--cache-days", type=float, default=7.0,
                    help="cached answers older than this many days are fetched again (default 7)")
    ap.add_argument("--only", default="", help="comma-separated ref ids to re-check")
    ap.add_argument("--limit", type=int, default=0, help="check only the first N refs")
    ap.add_argument("--sleep", type=float, default=1.0, help="seconds between API calls")
    ap.add_argument("--timeout", type=float, default=30, help="per-request timeout")
    ap.add_argument("--recheck", type=int, default=1, metavar="N",
                    help="check references left undecided by a service failure again, up to N times "
                         "(default 1; 0 = off)")
    ap.add_argument("--recheck-wait", type=float, default=20.0, metavar="S",
                    help="pause before each recheck round, seconds (default 20)")
    ap.add_argument("--no-cache", action="store_true", help="ignore the local response cache (neither read nor written)")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--version", action="version", version="%(prog)s " + __version__)
    args = ap.parse_args(fix_argv(list(sys.argv[1:] if argv is None else argv)))

    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass

    MAILTO = args.mailto.strip()
    SLEEP_S = max(0.0, args.sleep)
    TIMEOUT_S = args.timeout
    CACHE_MAX_AGE_S = max(0.0, args.cache_days) * 86400
    QUIET = args.quiet
    online = not args.offline
    SOURCES = [x.strip().lower() for x in args.sources.split(",") if x.strip()]
    bad_src = [x for x in SOURCES if x not in ("crossref", "openalex", "pubmed")]
    if bad_src:
        p("!! unknown source(s): %s" % ", ".join(bad_src))
        return 2

    if online and requests is None:
        p("!! `requests` is not installed -- run:  pip install requests")
        p("   (falling back to --offline mode)")
        online = False
    if online and not MAILTO:
        p("NOTE: no --mailto given; using Crossref anonymous pool (slower, may throttle).")

    import refinput
    try:
        refs = refinput.load_any(args.refs)
    except ImportError as e:              # v3.1.0: .docx input needs python-docx
        sys.stderr.write("!! reading %s needs an extra package (%s).\n   Install it with:  pip install "
                         "python-docx\n" % (args.refs, e))
        return 2
    except (OSError, ValueError) as e:    # v3.0.3: plain message instead of a traceback
        sys.stderr.write("!! cannot read the reference list %s: %s\n" % (args.refs, e))
        return 2
    if args.only:
        wanted = {x.strip() for x in args.only.split(",") if x.strip()}
        refs = [r for r in refs if r["id"] in wanted]
    if args.limit:
        refs = refs[:args.limit]
    p("verify_references v%s -- %d reference(s) from %s  [%s mode]"
      % (__version__, len(refs), args.refs, "ONLINE" if online else "OFFLINE"))

    if online and not args.no_cache:
        CACHE_PATH = args.cache or os.path.join(os.path.dirname(os.path.abspath(args.refs)),
                                                ".refcheck_cache.json")
        try:
            with open(CACHE_PATH, "r", encoding="utf-8") as f:
                CACHE = json.load(f)
        except Exception:
            CACHE = {}
    elif online:
        CACHE = {}

    dup_issues = find_duplicates(refs)

    results = []
    try:
        _check_all(refs, online, dup_issues, results, p)
    except KeyboardInterrupt:          # v3.0.3: keep the cache of an interrupted run
        _save_cache()
        p("\nInterrupted: %d of %d reference(s) checked; responses so far are cached, "
          "rerun the same command to resume." % (len(results), len(refs)))
        return 130
    if online and args.recheck > 0:
        recheck_undecided(refs, results, dup_issues, args.recheck, args.recheck_wait, p)
    net_fail = sum(1 for r in results if r["verdict"] in UNDECIDED_VERDICTS)

    orphans = uncited = None
    if args.manuscript:
        try:
            orphans, uncited = orphan_check(refs, args.manuscript)
        except Exception as e:
            p("!! manuscript orphan check failed: %s" % e)

    _save_cache()

    # ------------------ summary ------------------
    p("\n===== SUMMARY =====")
    counts = {}
    for r in results:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    for v in sorted(counts, key=lambda x: (x not in ERROR_VERDICTS, x)):
        p("  %-22s %d" % (v, counts[v]))
    bad = [r for r in results if r["verdict"] in ERROR_VERDICTS]
    if bad:
        p("\n-- references needing fixes (ERROR level) --")
        for r in bad:
            first = next((i for i in r["issues"] if "[ERROR]" in i), r["verdict"])
            p("  ref %-4s %-18s %s" % (r["id"], r["verdict"], first[:150]))
            if r.get("suggested_doi"):
                p("           -> suggested DOI: %s" % r["suggested_doi"])
    if orphans is not None:
        if orphans:
            p("\nORPHAN citations (cited in manuscript, missing from list): %s"
              % ", ".join(map(str, orphans)))
        if uncited:
            p("UNCITED entries (in list, never cited in manuscript): %s"
              % ", ".join(map(str, uncited)))
        if not orphans and not uncited:
            p("\nOrphan check: citations and reference list are consistent.")

    if args.csv_path:
        write_csv(results, args.csv_path)
        p("\nCSV report written: %s" % args.csv_path)
    if args.json_path:
        with open(args.json_path, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        p("JSON report written: %s" % args.json_path)
    if args.fix_path:
        n = write_fixed(refs, results, args.fix_path)
        p("Corrected refs written: %s (%d DOI(s) back-filled; entries marked "
          "_fix_note need human review)" % (args.fix_path, n))

    if args.apa_path:
        ng, nb = write_apa(refs, results, args.apa_path)
        p("Corrected APA 7 list written: %s (%d confirmed entries, %d needing removal/"
          "replacement or manual check)" % (args.apa_path, ng, nb))
    if online:
        p("HTTP requests: %d (cache hits: %d)" % (STATS["http_calls"], STATS["cache_hits"]))

    if net_fail and net_fail >= max(1, len(results) // 2):
        p("\nNETWORK PROBLEM: most Crossref calls failed. If you run this inside a "
          "sandbox, api.crossref.org / doi.org must be allowed by the egress proxy.")
        return 3
    return 1 if bad else 0


UNDECIDED_VERDICTS = ("NETWORK_ERROR", "LOOKUP_INCOMPLETE")


def recheck_undecided(refs, results, dup_issues, rounds=1, wait_s=20.0, p=lambda m="": None):
    """Self-correction pass (v3.1.0).  References left undecided because a service failed
    are checked again, up to `rounds` times, after a pause.  Failed answers are never
    cached, so only the failed queries are repeated.  The first verdict is kept in
    first_pass_verdict; a reference that stays undecided stays undecided.
    Returns the number of references whose verdict was settled."""
    by_id, settled = {}, 0
    for r in refs:
        by_id[r["id"]] = r
    for _ in range(int(rounds)):
        todo = [k for k, r in enumerate(results) if r["verdict"] in UNDECIDED_VERDICTS]
        if not todo:
            break
        p("\n%d reference(s) undecided because a service did not answer; rechecking in %g s ..."
          % (len(todo), wait_s))
        time.sleep(max(0.0, wait_s))
        for k in todo:
            again = []
            first = results[k].get("first_pass_verdict") or results[k]["verdict"]
            _check_all([by_id[results[k]["id"]]], True, dup_issues, again, p)
            again[0]["first_pass_verdict"] = first
            results[k] = again[0]
            settled += again[0]["verdict"] not in UNDECIDED_VERDICTS
    return settled


def _check_all(refs, online, dup_issues, results, p):
    """Check every reference, appending to `results` (so a partial list survives Ctrl-C)."""
    for i, ref in enumerate(refs, 1):
        res = check_reference(ref, online=online)
        for extra in dup_issues.get(ref["id"], []):
            res["issues"].append(extra)
            if res["verdict"] in ("VERIFIED", "OFFLINE_PASS"):
                res["verdict"] = "VERIFIED_WARN" if online else "OFFLINE_SUSPECT"
                res["severity"] = "WARN"
        results.append(res)
        mark = {"OK": " ok ", "WARN": "WARN", "ERROR": "FAIL"}.get(res["severity"], "????")
        p("[%s] ref %-4s %-20s %s" % (mark, res["id"], res["verdict"],
                                      (res["issues"][0] if res["issues"] else "")[:110]))
        if CACHE_DIRTY and CACHE_PATH and i % 10 == 0:
            _save_cache()


def _save_cache():
    global CACHE_DIRTY
    if CACHE_DIRTY and CACHE_PATH and CACHE is not None:
        try:
            with open(CACHE_PATH, "w", encoding="utf-8") as f:
                json.dump(CACHE, f)
            CACHE_DIRTY = False
        except Exception:
            pass


if __name__ == "__main__":
    # sources.py / refinput.py do `import verify_references`; make that name refer to
    # THIS module so that settings (mailto, cache, sources) are shared, not duplicated.
    sys.modules.setdefault("verify_references", sys.modules[__name__])
    sys.exit(main())
