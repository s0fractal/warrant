"""A witness that signs a real repository's store at real commits, day after day, in a scratch clone with scratch keys."""
import json, random, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from warrant import snapshot as SN, repo as RP, records as R, keys as K, verify as V, engine as E, graph as G
from warrant.store import Snapshot
src, br, every, since = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
S = Path(tempfile.mkdtemp(prefix="witness-days-")); name = Path(src).name; root = S/name; t0 = time.time()
shutil.rmtree(root, ignore_errors=True)
sh = lambda *a: subprocess.run(["git","-C",str(root),*a],check=True,capture_output=True,text=True).stdout
subprocess.run(["git","clone","-q","--shared","--no-checkout",src,str(root)],check=True)
log = subprocess.run(["git","-C",src,"log","--first-parent","--format=%H %cs",br,"--",".warrant/records.jsonl"],capture_output=True,text=True).stdout.split("\n")
day = {}
for l in log:
    if l:
        h, d = l.split(); day.setdefault(d, h)
days = [d for d in sorted(day) if d >= since]; days = days[::every] + ([days[-1]] if (len(days)-1) % every else [])
sh("checkout","-q","--orphan","camp"); sh("rm","-rq","--cached","."); 
dot = root/".warrant"; dot.mkdir(exist_ok=True)
cfg = json.loads(subprocess.run(["git","-C",src,"show",f"{br}:.warrant/v3.json"],capture_output=True,text=True).stdout)
W, X = K.Key.from_seed_hex("a1"*32), K.Key.from_seed_hex("b2"*32)
cfg["trust"]["keys"].update(w=[W.public], x=[X.public]); ro = cfg["profile"]["roles"]
ro["schema/author"] = ro.get("schema/author", []) + ["w","x"]; ro["witness"] = ["w"]
(dot/"v3.json").write_text(json.dumps(cfg)); own = b""
def commit(m): sh("add","-A",".warrant"); sh("commit","-qm",m); return sh("rev-parse","HEAD").strip()
rp = RP.Repo(root); chain = []; times = []
for d in days:
    base = subprocess.run(["git","-C",src,"show",f"{day[d]}:.warrant/records.jsonl"],capture_output=True).stdout
    mine = [l for l in (dot/"records.jsonl").read_bytes().splitlines(True) if json.loads(l)["record"]["actor"] in ("w","x")] if (dot/"records.jsonl").exists() else []
    (dot/"records.jsonl").write_bytes(b"".join(sorted(set(base.splitlines(True)) | set(mine))))
    if not chain:
        s = rp.file("w", W, [R.record("schema","w",0,SN.SCHEMA)])[0]
        rp.file("x", X, [R.record("attest","x",0,{"target":s,"verdict":"accept"},None,refs=[s])])
    commit(d); t = time.time()
    try: chain.append((d, SN.witness(rp, "w", W)))
    except RP.Failed as e: print(name, d, "REFUSED", e.code, str(e)[:200]); break
    times.append(time.time()-t); commit(d+" witnessed")
rep = rp.report(); lin = [l for l in rep["lineages"].values() if l["schema"]==SN.NAME]
print(name, "snapshots", len(chain), "lineages", len(lin), "forks", sum(len(l["forks"]) for l in lin), "schema", "snapshot@1" in rep["schemas"], f"slowest witness {max(times):.1f}s")
print(name, "check_snapshot bad:", [(d, b) for d, s in chain[::max(1,len(chain)//8)] if (b := SN.check_snapshot(rp, s))])
trust, prof, _ = rp.config(); snap = rp.store.snapshot(); last = chain[-1][1]; mid = chain[len(chain)//2][1]
then = SN.at_commit(root, rep["_recs"][last]["body"]["commit"])
random.seed(7); ls = sorted(L for L in rep["lineages"] if L in then.lines and rep["lineages"][L]["schema"]!=SN.NAME); pick = random.sample(ls, min(12, len(ls)))
ch = {r["body"]["target"]: i for i, r in rep["_recs"].items() if r["kind"]=="challenge"}
root_of = {v: L for L, l in rep["lineages"].items() for v in l["versions"]}
withc = sorted({root_of[t] for t in ch if t in root_of and root_of[t] in then.lines})
pick += random.sample(withc, min(6, len(withc)))
bad = []; mx = 0
for L in pick:
    doc = SN.prove(rp, last, [L]); mx = max(mx, len(json.dumps(doc)))
    a = V.absence(doc, snap, rep, [L], trust, prof, extends=chain[0][1])
    if not a["holds"]: bad.append((L[:12], a["why"], a["missing"][:3], len(a["unproved"])))
print(name, "whole store against last snapshot:", len(pick), "roots, not held", bad[:4], "largest witness/1", mx)
r2 = V.absence(SN.prove(rp, mid, [chain and pick[0]]), snap, rep, [pick[0]], trust, prof, extends=last)
print(name, "rollback:", r2["why"])
miss = []; n = 0
for L in pick[-6:]:
    if L not in withc: continue
    c = next(i for t, i in ch.items() if root_of.get(t) == L)
    if c not in then.lines: continue
    cut = Snapshot([l for l in snap.raw if R.rid(json.loads(l)["record"]) != c], snap.blobs); n += 1
    rc = E.View(cut, trust, prof).report()
    a = V.absence(SN.prove(rp, last, [L]), cut, rc, [L], trust, prof)
    if c not in a["missing"]: miss.append((L[:12], c[:12], a["holds"], a["why"], a["missing"][:2]))
print(name, "a challenge left out:", n, "tried, not named", miss, f"{time.time()-t0:.0f}s")
