"""rerun.py -- second run of Hallucinator on the real references it flagged (stability check)"""
import json, os
from hallucinator import Reference, Validator, ValidatorConfig
I={i["id"]:i for i in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "heldout") + "/data/headtohead.json"))["items"]}
rows=[json.loads(l) for l in open("hallucinator_headtohead.jsonl")]
ids=[r["id"] for r in rows if r["status"]!="verified" and I[r["id"]]["label"]=="real"]
v=Validator(ValidatorConfig())
with open("hallucinator_rerun_real.jsonl","w") as f:
    for k in range(0,len(ids),4):
        p=[I[i] for i in ids[k:k+4]]
        R=[Reference(i["ref"]["title"],authors=[a.strip() for a in i["ref"].get("authors","").split(";") if a.strip()],doi=i["ref"].get("doi") or None) for i in p]
        for i,x in zip(p,v.check(R)):
            f.write(json.dumps({"id":i["id"],"status":x.status,"source":x.source,"failed_dbs":x.failed_dbs,"mismatch_kind":str(x.mismatch_kind)})+"\n"); f.flush()
