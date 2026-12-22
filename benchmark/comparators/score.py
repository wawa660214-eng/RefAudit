#!/usr/bin/env python3
"""score.py [-v] -- RefAudit, RefChecker, Hallucinator and HalRef on data/headtohead.json (240 entries).

Flagged    = the tool says the reference is wrong or does not exist.
Unresolved = the tool says it could not decide (a lookup failed, or it only asks for a manual check).
"""
import glob, json, math, os, re, sys
R = os.path.dirname(os.path.abspath(__file__)) + "/"; H = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "heldout") + "/"
I = {i["id"]: i for i in json.load(open(H + "data/headtohead.json"))["items"]}
INVENTED = {"plausible_fabrication", "hybrid_fabrication", "chimeric_title"}
def wil(k, n, z=1.96):
    if not n: return (0, 0)
    p = k / n; d = 1 + z*z/n; c = p + z*z/2/n; h = z*math.sqrt(p*(1-p)/n + z*z/4/n/n); return ((c-h)/d, (c+h)/d)
rows = lambda p: [json.loads(l) for l in open(p)] if os.path.exists(p) else []
ID = {k.replace("_", "-"): k for k in I}
norm = lambda t: re.sub(r"\W", "", re.sub(r"[{}\\]", "", str(t)).lower())
T = {}
def chunk_ids(b): return [ID[k] for k in re.findall(r"^@\w+\{([^,]+),", open(b).read(), re.M)]
# ---- HalRef: score >= 0.5 is its own default threshold
d, note = {}, {}
for f in sorted(glob.glob(R + "halref_headtohead/c*.bib.out/report.json")):
    ids = chunk_ids(f.split(".out/")[0]); by = {}
    for i in ids: by.setdefault(norm(I[i]["ref"]["title"]), []).append(i)      # two entries of a chunk may share a title
    for x in [x for rep in json.load(open(f))["reports"] for x in rep["results"]]:
        q = by.get(norm(x["reference"]["title"]))
        if not q: print("HalRef: no id for", x["reference"]["title"]); continue
        i = q.pop(0)                                                            # reported in the order of the file
        d[i] = "flag" if x["hallucination_score"] >= .5 else "ok"; note[i] = "%.2f %s" % (x["hallucination_score"], sorted({m["source"] for m in x["api_matches"]}))
T["HalRef 0.1.0"] = (d, note)
# ---- RefChecker: errors; 'unverified' separately; warnings and hints are not flags
d, d2, note = {}, {}, {}
for b in sorted(glob.glob(R + "refchecker_headtohead/c*.bib")):
    if not os.path.exists(b + ".done"): continue
    for i in chunk_ids(b): d[i] = "ok"; note[i] = ""
    for x in rows(b + ".jsonl"):
        i = ID[x["original_reference"]["bibtex_key"]]
        e = {y["error_type"] for y in x["_original_errors"] if "error_type" in y}
        note[i] = x["error_type"] + ": " + x["error_details"].replace("\n", " ")[:160]
        d[i] = "unverified" if e == {"unverified"} else "flag" if e else "ok"
T["RefChecker 3.1.23"] = (d, note)
# ---- Hallucinator
d, note = {}, {}
for x in rows(R + "hallucinator_headtohead.jsonl"):
    d[x["id"]] = "ok" if x["status"] == "verified" else "flag"; note[x["id"]] = x["status"] + " " + str(x["source"]) + " failed:" + ",".join(x["failed_dbs"])
T["Hallucinator 0.2.2"] = (d, note)
# ---- RefAudit: ERROR = flagged; undecided verdicts are unresolved
def ra(name, files):
    d, note = {}, {}
    for f in files:
        for x in rows(H + "results/" + f):
            if x["id"] in I:
                d[x["id"]] = "flag" if x["severity"] == "ERROR" else "unresolved" if x["verdict"] in ("LOOKUP_INCOMPLETE", "UNDETERMINED") else "ok"; note[x["id"]] = x["verdict"]
    T[name] = (d, note)
for name, files in json.load(open(R + "refaudit_files.json")).items(): ra(name, files)
common = set(I)
if "-c" in sys.argv:
    for n in ("HalRef 0.1.0", "RefChecker 3.1.23", "Hallucinator 0.2.2"): common &= set(T[n][0])
G = {"real (120)": lambda i: i["label"] == "real", "invented (61)": lambda i: i["label"] != "real" and i["stratum"] in INVENTED,
     "altered (59)": lambda i: i["label"] != "real" and i["stratum"] not in INVENTED}
res = {}
for n, (d, note) in T.items():
    ids = [i for i in d if i in common]
    print("%-24s n=%d" % (n, len(ids)), end="")
    for g, f in G.items():
        s = [d[i] for i in ids if f(I[i])]; k = s.count("flag"); u = len(s) - k - s.count("ok"); a = wil(k, len(s)); b = wil(k + u, len(s))
        res.setdefault(n, {})[g] = {"n": len(s), "flagged": k, "unresolved": u, "ci": a}
        print(" | %s %d/%d (%.3f-%.3f)" % (g.split()[0], k, len(s), *a) + (" +%d unresolved" % u if u else ""), end="")
    print()
json.dump(res, open(R + "head_to_head.json", "w"), indent=1)
st = {}
for n, (d, note) in T.items():
    for i, x in d.items():
        if I[i]["label"] != "real":
            o = st.setdefault(n, {}).setdefault(I[i]["stratum"], {"n": 0, "flag": 0, "und": 0}); o["n"] += 1; o["flag"] += x == "flag"; o["und"] += x not in ("flag", "ok")
json.dump(st, open(R + "strata.json", "w"), indent=1)
if "-v" in sys.argv:
    for i in I:
        if i in common and (I[i]["label"] == "real") == ("-real" in sys.argv):
            print("\n" + i, I[i]["stratum"], "|", I[i]["ref"]["title"][:70], "|", (I[i].get("explanation") or "")[:140])
            for n, (d, note) in T.items():
                if i in d: print("    %-20s %-10s %s" % (n[:20], d[i], note[i][:170]))
