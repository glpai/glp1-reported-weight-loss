"""Explorer: reported weight loss by month for people "like me" (medication, start weight, sex, age, diabetes, dose).
Reads penn/numbers/parsed (numbers run v3). No model calls. Writes penn/funnel/explore.json and strict-dist.json.

The rows are the "extended" set of pace-curves-build.py (same rules; the totals are asserted against pace.json), one row per person and
month on the medication (their latest post in that month). Start weight and dose come from the post. Sex, age and diabetes are taken
from the post, and when the post does not say, from another post by the same person:
  sex       only if every post where they state it agrees
  diabetes  "yes" if any post says yes, else "no" if any post says no
  age       the age in their nearest-dated post, moved by the whole years between the two posts
The page holds no usernames, post ids or text. Each row carries a running person number so the page can count people.
Usage: python3 scripts/explore-build.py
"""
import collections, datetime, glob, json, os, statistics, subprocess
ROOT = os.path.expanduser("~/.glpai/experience-library"); P = f"{ROOT}/penn"
pace = json.load(open(f"{P}/funnel/pace.json")); TRIALS = pace["trials"]; DRUGS = ["semaglutide", "tirzepatide"]
def rows(path):
    proc = subprocess.Popen(["zstd", "-dc", path], stdout=subprocess.PIPE)
    for line in proc.stdout: yield json.loads(line)
names = sorted(os.path.basename(p).replace(".jsonl.zst", "") for p in glob.glob(f"{P}/numbers/parsed/R?_*.jsonl.zst"))
LB = lambda v, unit: v * 2.2046 if unit == "kg" else v

stated, sexes, ages, dm = collections.defaultdict(list), collections.defaultdict(set), collections.defaultdict(list), collections.defaultdict(set)
for name in names:
    for r in rows(f"{P}/numbers/parsed/{name}.jsonl.zst"):
        n = r["numbers"]; u = r["user"]
        if n["drug"] in TRIALS and n.get("start_weight") and n["weight_unit"] in ("lb", "kg") and n["loss_counted_from"] != "before_medication" and 90 <= LB(n["start_weight"], n["weight_unit"]) <= 700: stated[u].append(LB(n["start_weight"], n["weight_unit"]))
        if n["sex"] in ("female", "male"): sexes[u].add(n["sex"])
        if n.get("age") and 16 <= n["age"] <= 90: ages[u].append((r["utc"], n["age"]))
        if n["type2_diabetes"] in ("yes", "no"): dm[u].add(n["type2_diabetes"])
own_start = {u: statistics.median(v) for u, v in stated.items() if max(v) / min(v) <= 1.08}

latest, usable, strict = {}, 0, {}  # (drug, month, user) -> row; strict: same, only items that give the percent or the weights themselves
for name in names:
    for r in rows(f"{P}/numbers/parsed/{name}.jsonl.zst"):
        n = r["numbers"]
        if n["drug"] not in TRIALS: continue
        start_lb = LB(n["start_weight"], n["weight_unit"]) if n.get("start_weight") and n["weight_unit"] in ("lb", "kg") else None
        own_figure = r["percent"] is not None
        if r["weeks"] is not None and r["lost"] is not None and r["percent"] is None and n["weight_unit"] in ("lb", "kg") and n["loss_counted_from"] != "before_medication":
            cw = n.get("current_weight")
            if cw and cw + r["lost"] > 0: r["percent"], start_lb = round(100 * r["lost"] / (cw + r["lost"]), 1), LB(cw + r["lost"], n["weight_unit"])
            elif r["user"] in own_start: r["percent"], start_lb = round(100 * LB(r["lost"], n["weight_unit"]) / own_start[r["user"]], 1), own_start[r["user"]]
        if r["percent"] is None or r["weeks"] is None or n["loss_counted_from"] == "before_medication": continue
        if not (1 <= r["weeks"] <= 106 and -10 <= r["percent"] <= 60): continue
        usable += 1
        month = max(1, int(round(r["weeks"] / 4.345))); key = (n["drug"], month, r["user"])
        if own_figure and (key not in strict or r["utc"] > strict[key][0]): strict[key] = (r["utc"], r["percent"])
        if key in latest and r["utc"] <= latest[key]["utc"]: continue
        u = r["user"]; start_lb = start_lb or own_start.get(u)
        sex = n["sex"] if n["sex"] in ("female", "male") else (next(iter(sexes[u])) if len(sexes[u]) == 1 else None)
        age = n["age"] if n.get("age") and 16 <= n["age"] <= 90 else None
        if age is None and ages[u]:
            utc0, a0 = min(ages[u], key=lambda x: abs(x[0] - r["utc"])); age = a0 + round((r["utc"] - utc0) / 31557600)
        d = n.get("dose_mg"); dose = 0
        if d: dose = (1 if d <= 5 else 2 if d <= 10 else 3) if n["drug"] == "tirzepatide" else (1 if d <= 0.5 else 2 if d <= 1.7 else 3)
        latest[key] = {"utc": r["utc"], "pct": r["percent"], "start": 0 if not start_lb else 1 if start_lb < 200 else 2 if start_lb < 250 else 3 if start_lb < 300 else 4, "dose": dose,
            "sex": {"female": 1, "male": 2}.get(sex, 0), "dm": 1 if "yes" in dm[u] else 2 if "no" in dm[u] else 0,
            "age": 0 if not age else 1 if age < 30 else 2 if age < 40 else 3 if age < 50 else 4 if age < 60 else 5}

ext = pace["sets"]["extended"]
people = sorted({u for (_, _, u) in latest}); index = {u: i for i, u in enumerate(people)}
assert usable == ext["tally"]["usable_items"], (usable, ext["tally"]["usable_items"])
assert len(people) == ext["people_total"], (len(people), ext["people_total"])
out = [[DRUGS.index(d), m, v["pct"], v["start"], v["dose"], v["sex"], v["dm"], v["age"], index[u]] for (d, m, u), v in sorted(latest.items(), key=lambda x: (x[0][0], x[0][1], x[0][2])) if m <= 24]
cover = {k: len({r[8] for r in out if r[i]}) for k, i in (("start", 3), ("dose", 4), ("sex", 5), ("diabetes", 6), ("age", 7))}
data = {"built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "trials": TRIALS, "rows": out, "people": len({r[8] for r in out}), "cover": cover}
json.dump(data, open(f"{P}/funnel/explore.json", "w"), separators=(",", ":"))
dist = {d: {str(m): sorted(v[1] for (dd, mm, _), v in strict.items() if dd == d and mm == m) for m in (3, 6, 12)} for d in DRUGS}
assert len({u for (_, _, u) in strict}) == pace["sets"]["strict"]["people_total"]
json.dump(dist, open(f"{P}/funnel/strict-dist.json", "w"), separators=(",", ":"))
print("rows", len(out), "people (months 1-24)", data["people"], "of", len(people), "cover", cover)
