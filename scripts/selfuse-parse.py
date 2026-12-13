"""Step 1 results -> one row per item with the parsed self-use answer.
Reads penn/selfuse/results/<chunk>.jsonl and penn/corpus/<name>.jsonl.zst.
Writes penn/selfuse/parsed/<name>.jsonl.zst rows {id, kind, user, subreddit, utc, paper9, self_use, current, past, answer},
penn/selfuse/unparsed.jsonl (items to send again) and penn/selfuse/summary.json.
Usage: python3 scripts/selfuse-parse.py
"""
import collections, glob, json, os, subprocess, sys
from multiprocessing import Pool

ROOT = os.path.expanduser("~/.glpai/experience-library")
CORPUS, RES, OUT = f"{ROOT}/penn/corpus", f"{ROOT}/penn/selfuse/results", f"{ROOT}/penn/selfuse/parsed"
PAPER_END = 1751328000  # 2025-07-01 00:00 UTC
KEY = "currently_taking_weight_loss_medication"
dec = json.JSONDecoder()

def parse(text):
    """First JSON object in the text that carries the self-use field."""
    pos = text.find("{")
    while pos != -1:
        try:
            obj, _ = dec.raw_decode(text, pos)
            if isinstance(obj, dict) and KEY in obj: return obj
        except ValueError: pass
        pos = text.find("{", pos + 1)
    return None

yes = lambda v: str(v or "").strip().lower() == "yes"

def one(name):
    answers = {}
    for path in glob.glob(f"{RES}/{name}.*.jsonl"):
        for line in open(path):
            if line.strip():
                row = json.loads(line); answers[row["id"]] = row
    src = subprocess.Popen(["zstd", "-dc", f"{CORPUS}/{name}.jsonl.zst"], stdout=subprocess.PIPE)
    sink = subprocess.Popen(["zstd", "-q", "-6", "-f", "-o", f"{OUT}/{name}.jsonl.zst"], stdin=subprocess.PIPE)
    tally, bad = collections.Counter(), []
    users = {"paper": set(), "all": set()}
    for line in src.stdout:
        item = json.loads(line); tally["items"] += 1
        got = answers.get(item["id"])
        paper = bool(item.get("paper9")) and item["utc"] < PAPER_END
        if paper: tally["paper_items"] += 1
        if not got: tally["missing"] += 1; bad.append({"id": item["id"], "file": name, "why": "missing"}); continue
        if got.get("failed"): tally["failed"] += 1; bad.append({"id": item["id"], "file": name, "why": "failed", "error": got.get("error")}); continue
        answer = parse(got.get("text") or "")
        if answer is None:
            why = "truncated" if got.get("stop") == "max_tokens" else "refusal" if got.get("stop") == "refusal" else "unparsed"
            tally[why] += 1; bad.append({"id": item["id"], "file": name, "why": why, "stop": got.get("stop"), "text": (got.get("text") or "")[:600]}); continue
        current, past = yes(answer.get(KEY)), yes(answer.get("took_in_past"))
        self_use = current or past
        tally["parsed"] += 1
        if paper: tally["paper_parsed"] += 1
        if self_use:
            tally["self_use"] += 1; users["all"].add(item["user"])
            if paper: tally["paper_self_use"] += 1; users["paper"].add(item["user"])
            if answer.get("side_effects"): tally["self_use_side_effects"] += 1; tally["paper_self_use_side_effects"] += paper
        sink.stdin.write((json.dumps({"id": item["id"], "kind": item["kind"], "user": item["user"], "subreddit": item["subreddit"], "utc": item["utc"],
                                      "paper9": item.get("paper9"), "self_use": self_use, "current": current, "past": past, "answer": answer}) + "\n").encode())
    sink.stdin.close(); sink.wait(); src.wait()
    return name, dict(tally), bad, users

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    names = sorted(os.path.basename(p).replace(".jsonl.zst", "") for p in glob.glob(f"{CORPUS}/R?_*.jsonl.zst"))
    total, users, bad_all = collections.Counter(), {"paper": set(), "all": set()}, []
    with Pool(8) as pool:
        for name, tally, bad, u in pool.imap_unordered(one, names):
            total.update(tally); bad_all += bad
            for k in users: users[k] |= u[k]
    with open(f"{ROOT}/penn/selfuse/unparsed.jsonl", "w") as f:
        for row in bad_all: f.write(json.dumps(row) + "\n")
    summary = dict(total, users_self_use=len(users["all"]), paper_users_self_use=len(users["paper"]))
    json.dump(summary, open(f"{ROOT}/penn/selfuse/summary.json", "w"), indent=1)
    print(json.dumps(summary, indent=1))
