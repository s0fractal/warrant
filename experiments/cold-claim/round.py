# The driver of the round of 2026-12-20 evening, as it ran (its paths are of the machine it ran on). It read the right
# answer with the published 3.0.0a13 (`warrant-agent rely`) just before and just after each run of run.py and kept both
# words; readings.jsonl holds them for the ten runs.
import json,os,subprocess,sys,time
S="/private/tmp/claude-501/s/802760151724/scratchpad"; A=os.path.expanduser("~/Projects/.worktrees/venv-wg-a13/bin/warrant-agent"); R=os.path.expanduser("~/Projects/.worktrees/warrant-next/experiments/cold-claim/run.py")
MODELS=["qwen4:35b-a3b","gemma4:26b-a4b-it-q4_K_M"]
CASES=[("0243df8a7a20",None),("104b14187e59","claude/build-comment"),("8645639c1464",None),("01c289b93a89",None),("5f9c7de3ea1d",None)]
def right(rec,br):
    for _ in range(4):
        e={k:v for k,v in os.environ.items() if k!="PYTHONPATH"}
        r=subprocess.run([A,"rely","github.com/s0fractal/warrant"+(f"/tree/{br}" if br else ""),rec],capture_output=True,text=True,cwd=S,env=e)
        w=next((l.split(":")[0] for l in r.stdout.splitlines()[1:] if l.split(":")[0].isupper() and ":" in l),None)
        if w: return w
        time.sleep(30)
out=open(S+"/round2.jsonl","a")
for m in MODELS:
    for rec,br in CASES:
        d=f"{S}/cold2/{m.split(':')[0]}-{rec}"; os.makedirs(d,exist_ok=True)
        e=dict(os.environ,COLD_VERSION="3.0.0a13",COLD_PUBLISHED="1"); e.pop("PYTHONPATH",None)
        if br: e["COLD_BRANCH"]=br
        a=right(rec,br); t=time.time(); p=subprocess.run([sys.executable,R,m,rec,d],capture_output=True,text=True,env=e); b=right(rec,br)
        s=json.load(open(d+"/summary.json")) if os.path.exists(d+"/summary.json") else {"error":p.stderr[-300:]}
        out.write(json.dumps({"model":m,"record":rec,"branch":br,"before":a,"after":b,**s})+"\n"); out.flush()
    subprocess.run(["/opt/homebrew/bin/ollama","stop",m])
out.write('{"finished":true}\n')
