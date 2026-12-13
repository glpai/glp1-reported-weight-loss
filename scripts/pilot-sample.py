"""Draw a repeatable random sample from the corpus. Lowest sha1(seed:id) wins, so a bigger n extends a smaller one.
Usage: python3 -I pilot-sample.py --n 2000 [--seed 1] [--scope paper|all]   -> penn/pilot/sample-<scope>.jsonl"""
import glob, hashlib, heapq, json, os, subprocess, sys
arg = lambda k, d: sys.argv[sys.argv.index("--" + k) + 1] if "--" + k in sys.argv else d
N, SEED, SCOPE = int(arg("n", 2000)), arg("seed", "1"), arg("scope", "paper")
ROOT = os.path.expanduser("~/.glpai/experience-library/penn")
os.makedirs(f"{ROOT}/pilot", exist_ok=True)
heap, population = [], 0
for f in sorted(glob.glob(f"{ROOT}/corpus/R?_*.jsonl.zst")):
    month = os.path.basename(f)[3:10]
    if SCOPE == "paper" and month > "2025-06": continue
    for line in subprocess.Popen(["zstd", "-dc", f], stdout=subprocess.PIPE).stdout:
        r = json.loads(line)
        if SCOPE == "paper" and not r["paper9"]: continue
        population += 1
        key = -int(hashlib.sha1(f"{SEED}:{r['id']}".encode()).hexdigest()[:15], 16)
        if len(heap) < N: heapq.heappush(heap, (key, r["id"], line))
        elif key > heap[0][0]: heapq.heapreplace(heap, (key, r["id"], line))
out = f"{ROOT}/pilot/sample-{SCOPE}.jsonl"
with open(out, "wb") as fh:
    for _, _, line in sorted(heap, reverse=True): fh.write(line)
print(f"population {population}, sampled {len(heap)} -> {out}")
