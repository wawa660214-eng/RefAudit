"""mcnemar.py -- paired exact tests, RefAudit against each checker on the same references"""
import sys, math
sys.argv=['x']; exec(open('score.py').read().split('common = set(I)')[0])
def p(b,c):
    n=b+c; return min(1,2*sum(math.comb(n,k) for k in range(min(b,c)+1))/2**n) if n else 1
G={"real":lambda i:I[i]["label"]=="real","invented":lambda i:I[i]["label"]!="real" and I[i]["stratum"] in INVENTED,"altered":lambda i:I[i]["label"]!="real" and I[i]["stratum"] not in INVENTED}
for ra_ in ("RefAudit first contact","RefAudit 3.3.0"):
    for n in ("RefChecker 3.1.23","HalRef 0.1.0","Hallucinator 0.2.2"):
        for mode in ("flag only","flag or unresolved"):
            f=lambda d,i:d.get(i)=="flag" or (mode!="flag only" and d.get(i) not in("ok","flag"))
            o=[]
            for g,q in G.items():
                b=sum(f(T[ra_][0],i) and not f(T[n][0],i) for i in I if q(i)); c=sum(f(T[n][0],i) and not f(T[ra_][0],i) for i in I if q(i)); o.append("%s %d/%d p=%.3g"%(g,b,c,p(b,c)))
            print(ra_,"vs",n,mode,"|"," | ".join(o))
import statistics as st
for s in ("walters_wilder","confirm"):
    w=[x["wall_s"] for x in rows(H+"results/%s.jsonl"%s) if x["id"] in I]; print(s,len(w),round(sum(w)/len(w),1),st.median(w))
