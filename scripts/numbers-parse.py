"""Numbers run (prompt v3) -> one row per self-use item, with weeks on the drug worked out in code.
Reads penn/numbers/results/<chunk>.jsonl and penn/selfuse/parsed/<name>.jsonl.zst.
Writes penn/numbers/parsed/<name>.jsonl.zst rows {id, user, subreddit, utc, paper9, numbers, weeks, weeks_source, lost, percent},
penn/numbers/unparsed.jsonl and penn/numbers/summary.json (coverage per field).
weeks: same rule as scripts/numbers-v3.mjs weeksOnDrug. lost: weight_lost in the post's unit. percent: stated percent, else lost / start weight.
Usage: python3 scripts/numbers-parse.py
"""
import calendar, collections, datetime, glob, json, os, subprocess
from multiprocessing import Pool
ROOT = os.path.expanduser("~/.glpai/experience-library")
OWN, RES, OUT = f"{ROOT}/penn/selfuse/parsed", f"{ROOT}/penn/numbers/results", f"{ROOT}/penn/numbers/parsed"
PER = {"days": 1 / 7, "weeks": 1, "months": 4.345, "years": 52.18}

def weeks_on_drug(n, utc):
    d, unit = n.get("duration_number"), n.get("duration_unit")
    if d is not None and unit in PER and d >= 0: return round(d * PER[unit], 1), "stated"
    m, y, day = n.get("start_month") or 0, n.get("start_year") or 0, n.get("start_day") or 0
    if 1 <= m <= 12:
        posted = datetime.datetime.fromtimestamp(utc, datetime.timezone.utc)
        day = day if 1 <= day <= 31 else 15
        def at(year): return datetime.datetime(year, m, min(day, calendar.monthrange(year, m)[1]), tzinfo=datetime.timezone.utc)
        start = at(y) if y >= 2005 else at(posted.year)
        if y < 2005 and start > posted: start = at(posted.year - 1)
        w = (posted - start).total_seconds() / (7 * 86400)
        if -2.5 <= w < 600: return max(0, round(w, 1)), "from_date"
    return None, "none"

def one(name):
    answers = {}
    for path in glob.glob(f"{RES}/{name}.*.jsonl"):
        for line in open(path):
            if not line.strip(): continue
            row = json.loads(line)
            if row.get("failed") and row["id"] in answers: continue
            answers[row["id"]] = row
    src = subprocess.Popen(["zstd", "-dc", f"{OWN}/{name}.jsonl.zst"], stdout=subprocess.PIPE)
    sink = subprocess.Popen(["zstd", "-q", "-6", "-f", "-o", f"{OUT}/{name}.jsonl.zst"], stdin=subprocess.PIPE)
    tally, bad = collections.Counter(), []
    for line in src.stdout:
        item = json.loads(line)
        if not item["self_use"]: continue
        tally["items"] += 1
        got, n = answers.get(item["id"]), None
        if got and not got.get("failed"):
            try: n = json.loads(got["text"])
            except Exception: pass
        if not isinstance(n, dict) or "drug" not in n:
            tally["no_answer"] += 1; bad.append({"id": item["id"], "file": name, "why": "missing" if not got else "failed" if got.get("failed") else "unparsed"}); continue
        weeks, source = weeks_on_drug(n, item["utc"])
        lost, start = n.get("weight_lost"), n.get("start_weight")
        percent = n.get("percent_lost")
        if percent is None and lost is not None and start: percent = round(100 * lost / start, 1)
        tally["parsed"] += 1
        for key, hit in (("drug_named", n["drug"] not in ("unknown", "other")), ("weeks", weeks is not None), ("dose", n.get("dose_mg") is not None), ("start_weight", start is not None), ("current_weight", n.get("current_weight") is not None),
                         ("weight_lost", lost is not None), ("percent", percent is not None), ("pace_usable", percent is not None and weeks is not None and weeks > 0), ("pace_usable_from_start", percent is not None and weeks is not None and weeks > 0 and n.get("loss_counted_from") != "before_medication"),
                         ("age", n.get("age") is not None), ("sex", n.get("sex") != "not_stated"), ("height_or_bmi", n.get("height_cm") is not None or n.get("bmi") is not None), ("t2d_stated", n.get("type2_diabetes") != "not_stated"), ("hba1c", n.get("hba1c_current") is not None or n.get("hba1c_start") is not None)):
            tally[key] += bool(hit)
        tally["drug:" + n["drug"]] += 1
        sink.stdin.write((json.dumps({"id": item["id"], "user": item["user"], "subreddit": item["subreddit"], "utc": item["utc"], "paper9": item.get("paper9"), "numbers": n, "weeks": weeks, "weeks_source": source, "lost": lost, "percent": percent}) + "\n").encode())
    sink.stdin.close(); sink.wait(); src.wait()
    return dict(tally), bad

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    names = sorted(os.path.basename(p).replace(".jsonl.zst", "") for p in glob.glob(f"{OWN}/R?_*.jsonl.zst"))
    total, bad_all = collections.Counter(), []
    with Pool(8) as pool:
        for tally, bad in pool.imap_unordered(one, names): total.update(tally); bad_all += bad
    with open(f"{ROOT}/penn/numbers/unparsed.jsonl", "w") as f:
        for row in bad_all: f.write(json.dumps(row) + "\n")
    json.dump(dict(total), open(f"{ROOT}/penn/numbers/summary.json", "w"), indent=1)
    p = max(1, total["parsed"])
    print(json.dumps({k: (v, f"{100 * v / p:.1f}%") if k not in ("items",) else v for k, v in total.most_common()}, indent=1))
