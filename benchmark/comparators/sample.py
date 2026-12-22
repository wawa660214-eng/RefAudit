"""sample.py -- the shared sample of the head-to-head: 60 real and 60 problem references each from sets A and F (fixed seed)."""
import json, os, random
H = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "heldout") + "/data/"; out = []
R = random.Random(20261222)
for s, l in (("walters_wilder", "A"), ("confirm", "F")):
    its = json.load(open(H + s + ".json"))["items"]
    for lab in (True, False):
        out += [dict(i, set=l) for i in R.sample([i for i in its if (i["label"] == "real") == lab], 60)]
R.shuffle(out)
json.dump({"_note": "shared sample for the comparison of checkers, seed 20261222; drawn before any other checker was run on it", "items": out}, open(H + "headtohead.json", "w"), ensure_ascii=False, indent=1)
