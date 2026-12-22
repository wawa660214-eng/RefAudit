#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_apa7.py — render a refs JSON as a JSCM/APA-7 reference list.

Run it after the online Crossref pass has filled in the missing issue numbers:

    python verify_references.py refs_full_v2.json --mailto you@univ.edu \
        --csv report_online.csv --fix refs_full_fixed.json
    python make_apa7.py refs_full_fixed.json > references_APA7.md

Anything the record still does not supply is printed as a visible <...> marker
rather than guessed. Search the output for "<" before pasting into the
manuscript; if none remain, the list is complete.
"""
import json, os, re, sys

def apa_authors(a):
    if isinstance(a, str):
        a = [t.strip() for t in re.split(r";|(?<=\.),", a) if t.strip()]
    out = []
    for x in a:
        x = x.strip()
        if "," in x:
            fam, giv = [t.strip() for t in x.split(",", 1)]
        else:
            m = re.match(r"^(.*?)\s+([A-Z]{1,3}(?:-[A-Z])?)\.?$", x)
            if not m:
                out.append(x); continue
            fam, giv = m.group(1), m.group(2)
        giv = re.sub(r"\s+", "", giv).replace(".", "")
        giv = " ".join(c + "." for c in re.findall(r"[A-Z](?:-[A-Z])?", giv))
        out.append(f"{fam}, {giv}")
    if len(out) == 1: return out[0]
    if len(out) == 2: return f"{out[0]}, & {out[1]}"
    return ", ".join(out[:-1]) + f", & {out[-1]}"

def rng(p):
    return re.sub(r"\s*[-‐-―]\s*", "–", str(p)) if p else None

def entry(r):
    if r.get("apa_override"):
        return r["apa_override"]
    au  = apa_authors(r.get("authors") or ["<author?>"])
    yr  = r.get("year") or "<year?>"
    ti  = (r.get("title") or "<title?>").rstrip(".")
    jr  = r.get("journal") or r.get("venue") or "<source?>"
    vol = r.get("volume") or "<vol?>"
    iss = r.get("issue")  or "<iss?>"
    pg  = rng(r.get("pages"))
    doi = r.get("doi")
    s = f"{au} ({yr}). {ti}. *{jr}*, *{vol}*({iss})"
    s += f", {pg}." if pg else "."
    if doi: s += f" https://doi.org/{doi}"
    return s

def main():
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print("usage: make_apa7.py [refs.json]\n\n" + __doc__.strip())
        return 0
    path = sys.argv[1] if len(sys.argv) > 1 else "refs_full_v2.json"
    if not os.path.exists(path):
        print("make_apa7.py: no such file: %s (try --help)" % path, file=sys.stderr)
        return 2
    data = json.load(open(path, encoding="utf-8-sig"))
    refs = data["references"] if isinstance(data, dict) else data
    lines = sorted((entry(r) for r in refs), key=lambda s: s.lower())
    print("\n\n".join(lines))
    gaps = sum(1 for l in lines if "<" in l)
    print(f"\n\n<!-- {len(lines)} entries; {gaps} still carry a gap marker -->",
          file=sys.stderr)

if __name__ == "__main__":
    sys.exit(main())
