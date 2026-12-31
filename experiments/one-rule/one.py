"""Does one table (paths, families, both, alone, brake) decide what the gate's three tiers decide? Real _watched/_solo_window/_solo against `one`."""
import itertools,json,subprocess,collections,sys
from warrant import gate as G
P=sys.argv[1].rstrip('/')+'/'       # the directory that holds the clones
def policy(r):
    b=subprocess.run(["git","-C",P+r,"rev-parse","--abbrev-ref","origin/HEAD"],capture_output=True,text=True).stdout.strip()
    return json.loads(subprocess.run(["git","-C",P+r,"show",b+":.warrant/merge.json"],capture_output=True,text=True).stdout)
FAM={"a1":"A","a2":"A","b1":"B","c1":"C","x":"X"}; HOLD={"a1","a2","b1","c1"}
class B:
    def __init__(s,g): s.gate={**g,"actor_families":FAM,"required":[{"check":"t","workflow":"ci.yml"}]}
    def holders(s,role): return HOLD if role=="pr/acceptor" else set()
def old(g,touched,author,by,met,find,h,present):
    b=B(g); a=G.Assessment({"number":1,"head":"h"},"b"); a.facts["present"]=present
    rep={"_recs":{"v":{"actor":author,"body":{"commit":"x"}},**({"f":{"actor":"b1","at":0,"body":{}}} if find else {})},"versions":{"v":{"accepted_by":by,"challenged_by":["f"] if find else [],"guard":"MET" if met else "PENDING","waiting":[]}},
         "challenges":{"f":{"target":"v","counted":True,"stands":True}} if find else {}}
    lin={"leaf":"v"}; now=1e6
    G.checks_completed=lambda *_:now-h*3600 if h is not None else None
    if h is None: a.shared.append(("CHECK_RED","")); a.reasons.append(("CHECK_RED",""))
    G._verdict(a,b,rep,lin,"x")
    tiers=[(t,b.gate[t]) for t in G.TIERS if t in b.gate]
    ready=[G._watched(a,b,rep,lin,w,["p"],{},"h",now,t) for t,w in tiers if t in touched]
    if ready: ok=all(r for r,_ in ready)
    else: ok=G._solo_window(a,b,rep,lin,b.gate["solo"],{},"h",now)[0] if "solo" in b.gate else False
    if ok and any(c in("NO_ACCEPT","WATCHED_FAMILIES") for c,_ in a.reasons): G._solo(a,rep,lin,"x")
    return (a.eligible, bool(a.eligible and a.facts.get("solo")), a.facts.get("brake_hours",0) if a.eligible else 0)
def table(g,present):
    """A policy as rows; `present` is brake "after" or the owner's presence."""
    after=g.get("brake")=="after"; s=g.get("solo",{}).get("window_hours")
    rows={None:dict(families=1,both=0,alone=s,bb=0,ba=0)}
    for t in G.TIERS:
        if t in g:
            w=g[t]; r=dict(families=w["families"],both=w["window_hours"],alone=w["solo_window_hours"],bb=0,ba=0)
            if present: r.update(both=0,bb=w["window_hours"])
            if present and not(after and t=="constitutional"): r.update(alone=(s or 0) if after else 0,ba=w["solo_window_hours"])
            rows[t]=r
    return rows
def one(rows,touched,author,by,met,find,h):
    said={FAM[x] for x in set(by)|{author} if x in HOLD}; accepted=met and any(x in HOLD for x in by)
    if find or h is None or not said: return (False,False,0)
    ok,solo,brake=True,False,0
    for t in touched or [None]:
        r=rows[t]; both=accepted and len(said)>=r["families"]; wait=r["both"] if both else r["alone"]
        ok=ok and wait is not None and h>=wait; solo=solo or not both; brake=max(brake,r["bb"] if len(said)>=r["families"] else r["ba"])
    if not touched and solo and author not in HOLD: ok=False
    return (ok,ok and solo,brake if ok else 0)
if __name__=="__main__":
    n=0; bad=collections.Counter(); ex={}
    for repo in ("warrant","minds","myc","primitives","manifesto","interdict-mesh","sigma-glyph"):
        g=policy(repo); hs=sorted({None,0,*[x for t in(*G.TIERS,"solo") if t in g for k,v in g[t].items() if k.endswith("window_hours") for x in(v,max(0,v-.01))]},key=lambda x:-1 if x is None else x)
        T=[t for t in G.TIERS if t in g]
        for present in ({True} if g.get("brake")=="after" else {False,True} if "presence" in g else {False}):
            rows=table(g,present)
            print(repo,"present" if present else "",json.dumps({str(k):v for k,v in rows.items()}))
            for k in range(len(T)+1):
              for touched in itertools.combinations(T,k):
                for author in FAM:
                  for m in range(4):
                    for by in itertools.combinations([x for x in FAM if x!=author],m):
                      for met in (True,False):
                        for find in (False,True):
                          for h in hs:
                            n+=1; o=old(g,touched,author,list(by),met,find,h,present); w=one(rows,touched,author,list(by),met,find,h)
                            if o!=w: key=(repo,present,touched,met,o,w); bad[key]+=1; ex.setdefault(key,(author,by,h))
    print(n,"situations; differ:",sum(bad.values()))
    for k,v in bad.most_common(24): print(v,k,ex[k])
