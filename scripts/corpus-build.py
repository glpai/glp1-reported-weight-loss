"""Stage 0: apply the Penn paper's filters (penn-ref/01_data_collection.py) to every monthly file.
Output: penn/corpus/<month file>.jsonl.zst, one kept item per line, plus penn/corpus/counts.json.
A ripgrep pass on the 69 drug spellings runs first so only candidate lines are parsed; every rule is
then re-checked on the message itself. Resumable: a month with a .done marker is skipped.
Usage: python3 -I corpus-build.py [--workers 8]"""
import collections, glob, json, os, re, subprocess, sys
from multiprocessing import Pool

ROOT = os.path.expanduser("~/.glpai/experience-library")
SRC, OUT = f"{ROOT}/penn/dump/out", f"{ROOT}/penn/corpus"
REF = open(f"{ROOT}/scripts/penn-ref/01_data_collection.py").read()
TERMS = re.findall(r'"([a-z]+)"', REF.split("DRUG_TERMS = [")[1].split("]")[0])
DRUG = re.compile("|".join(re.escape(t) for t in TERMS), re.I)
PAPER9 = {s.lower() for s in ["mounjaro", "ozempic", "fasting", "intermittentfasting", "keto", "loseit", "Semaglutide", "SuperMorbidlyObese", "PlusSize"]}
EXTRA = {"zepbound", "wegovyweightloss", "tirzepatidecompound", "glp1"}
TERM_FILE = f"{OUT}/terms.txt"

def one(path):
    name = os.path.basename(path).replace(".jsonl.zst", "")
    marker, out = f"{OUT}/{name}.done", f"{OUT}/{name}.jsonl.zst"
    if os.path.exists(marker):
        return json.load(open(marker))
    kind = "post" if name.startswith("RS_") else "comment"
    c = collections.Counter()
    src = subprocess.Popen(["bash", "-c", f"zstd -dc '{path}' | (rg -i -F --no-line-number -f '{TERM_FILE}' || [ $? -eq 1 ])"], stdout=subprocess.PIPE)
    sink = subprocess.Popen(["zstd", "-q", "-6", "-f", "-o", out + ".tmp"], stdin=subprocess.PIPE)
    seen = set()
    for line in src.stdout:
        try: r = json.loads(line)
        except Exception: c["unparsed"] += 1; continue
        sub = str(r.get("subreddit", "")).lower()
        if sub not in PAPER9 and sub not in EXTRA: c["other_subreddit"] += 1; continue
        c["candidates"] += 1
        if r.get("id") in seen: c["duplicate"] += 1; continue
        seen.add(r.get("id"))
        user = r.get("author") or ""
        if kind == "post":
            title, body = r.get("title"), r.get("selftext")
            if title is None or body is None or body in ("[removed]", "[deleted]"): c["deleted"] += 1; continue
            if " " not in title[:2048]: c["one_token"] += 1; continue
            msg = title + " " + body
        else:
            msg = r.get("body")
            if msg is None or msg in ("[removed]", "[deleted]"): c["deleted"] += 1; continue
            if " " not in msg[:2048]: c["one_token"] += 1; continue
        if len(msg.split()) < 10: c["short"] += 1; continue
        if sum(ch.isalpha() for ch in msg) / max(len(msg), 1) < 0.5: c["not_text"] += 1; continue
        if "bot" in user.lower(): c["bot"] += 1; continue
        if not DRUG.search(msg): c["no_drug_in_text"] += 1; continue
        ts = int(float(r.get("created_utc", 0)))
        row = {"id": ("t3_" if kind == "post" else "t1_") + str(r.get("id")), "kind": kind, "user": user, "subreddit": r.get("subreddit"),
               "utc": ts, "paper9": sub in PAPER9, "message": msg}
        if kind == "comment": row["link_id"], row["parent_id"] = r.get("link_id"), r.get("parent_id")
        sink.stdin.write((json.dumps(row, ensure_ascii=False) + "\n").encode())
        c["kept"] += 1; c["kept_" + sub] += 1; c["chars"] += len(msg)
        if sub in PAPER9: c["kept_paper9"] += 1
    sink.stdin.close(); sink.wait(); src.wait()
    if src.returncode != 0 or sink.returncode != 0:
        raise RuntimeError(f"{name}: pipe failed ({src.returncode}, {sink.returncode})")
    os.replace(out + ".tmp", out)
    result = {"name": name, "kind": kind, **c}
    json.dump(result, open(marker, "w"))
    return result

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    open(TERM_FILE, "w").write("\n".join(TERMS) + "\n")
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 8
    files = sorted(glob.glob(f"{SRC}/R?_*.jsonl.zst"))
    results = []
    with Pool(workers) as pool:
        for i, r in enumerate(pool.imap_unordered(one, files), 1):
            results.append(r)
            print(f"{i}/{len(files)} {r['name']} kept {r.get('kept', 0)}", flush=True)
    json.dump(sorted(results, key=lambda r: r["name"]), open(f"{OUT}/counts.json", "w"), indent=1)
    total = collections.Counter()
    for r in results:
        for k, v in r.items():
            if isinstance(v, int): total[k] += v
    window = sum(r.get("kept_paper9", 0) for r in results if r["name"][3:] <= "2025-06")
    print(json.dumps(total, indent=1)); print("paper window (9 subreddits, to 2025-06):", window, "paper: 410198")
