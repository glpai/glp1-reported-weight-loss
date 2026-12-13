"""Pace of weight loss reported on Reddit, by weeks on the medication, set against the registration trials.
Reads penn/numbers/parsed (numbers run v3) and the corpus text for examples. No model calls.
Writes penn/funnel/pace.json.

A usable point: semaglutide or tirzepatide; percent of body weight lost (stated, or weight lost / start weight);
weeks on the medication; the loss is not counted from before the first dose; 1 <= weeks <= 106; -10 <= percent <= 60.
Two versions are built. "strict": the post itself gives the percent or the weights to work it out. "extended": also posts that give
time and weight lost but no start weight, when the start weight is in the same post as current weight + loss, or in another post by the
same person (only if all that person's stated start weights agree within 8%).
Each person counts once per month-on-the-medication bin (their latest post in that bin), so heavy posters do not dominate.
Usage: python3 scripts/pace-curves-build.py
"""
import collections, datetime, glob, hashlib, json, os, statistics, subprocess
ROOT = os.path.expanduser("~/.glpai/experience-library"); P = f"{ROOT}/penn"
PAPER_END = 1751328000
# Trial averages by week, read off the published figures (on-treatment means).
TRIALS = {"semaglutide": {"name": "STEP 1", "url": "https://doi.org/10.1056/NEJMoa2032183", "spread": 0.37, "curve": [[0, 0], [4, 2.3], [8, 4.1], [12, 6.0], [16, 7.8], [20, 9.7], [28, 12.0], [36, 13.8], [44, 15.2], [52, 16.2], [60, 16.6], [68, 16.9]]},
          "tirzepatide": {"name": "SURMOUNT-1", "url": "https://doi.org/10.1056/NEJMoa2206038", "spread": 0.34, "curve": [[0, 0], [4, 3.3], [8, 6.0], [12, 8.4], [16, 10.3], [20, 12.0], [24, 13.6], [36, 16.5], [48, 18.3], [60, 19.6], [72, 20.0]]}}
def trial_at(drug, week):
    c = TRIALS[drug]["curve"]
    if week > c[-1][0]: return None
    for (w0, v0), (w1, v1) in zip(c, c[1:]):
        if w0 <= week <= w1: return v0 + (v1 - v0) * (week - w0) / (w1 - w0)
def rows(path):
    proc = subprocess.Popen(["zstd", "-dc", path], stdout=subprocess.PIPE)
    for line in proc.stdout: yield json.loads(line)
names = sorted(os.path.basename(p).replace(".jsonl.zst", "") for p in glob.glob(f"{P}/numbers/parsed/R?_*.jsonl.zst"))

def groups(r):
    n = r["numbers"]; g = ["all"]
    if n["sex"] != "not_stated": g.append("sex:" + n["sex"])
    if n["type2_diabetes"] != "not_stated": g.append("diabetes:" + ("type 2 diabetes" if n["type2_diabetes"] == "yes" else "no diabetes"))
    sw = n.get("start_weight")
    if r.get("_start_lb") or (sw and n["weight_unit"] in ("lb", "kg")):
        lb = r.get("_start_lb") or sw * (2.2046 if n["weight_unit"] == "kg" else 1)
        g.append("start:" + ("under 200 lb" if lb < 200 else "200 to 249 lb" if lb < 250 else "250 to 299 lb" if lb < 300 else "300 lb or more"))
    d = n.get("dose_mg")
    if d:
        if n["drug"] == "tirzepatide": g.append("dose:" + ("low (2.5 to 5 mg)" if d <= 5 else "middle (7.5 to 10 mg)" if d <= 10 else "high (12.5 to 15 mg)"))
        else: g.append("dose:" + ("low (up to 0.5 mg)" if d <= 0.5 else "middle (1 to 1.7 mg)" if d <= 1.7 else "high (2 mg or more)"))
    g.append("figure:" + (r["_recovered"] if r.get("_recovered") else "percent written by the author" if n.get("percent_lost") is not None else "worked out from weights in the post"))
    g.append("period:" + ("to June 2025" if r["utc"] < PAPER_END else "July 2025 onward"))
    g.append("community:" + r["subreddit"])
    g.append("status:" + ("still taking it" if n["currently_taking"] == "yes" else "stopped" if n["currently_taking"] == "no" else "not said"))
    return g

LB = lambda v, unit: v * 2.2046 if unit == "kg" else v
# Each person's own start weight in lb, from every post where they state one (semaglutide or tirzepatide, not counted from before the first dose).
stated = collections.defaultdict(list)
for name in names:
    for r in rows(f"{P}/numbers/parsed/{name}.jsonl.zst"):
        n = r["numbers"]
        if n["drug"] in TRIALS and n.get("start_weight") and n["weight_unit"] in ("lb", "kg") and n["loss_counted_from"] != "before_medication" and 90 <= LB(n["start_weight"], n["weight_unit"]) <= 700: stated[r["user"]].append(LB(n["start_weight"], n["weight_unit"]))
own_start = {u: statistics.median(v) for u, v in stated.items() if max(v) / min(v) <= 1.08}
q = lambda v, p: statistics.quantiles(v, n=100, method="inclusive")[p - 1]

def build(extended):
    latest, tally = {}, collections.Counter()  # latest: (group, drug, bin, user) -> (utc, percent, id, how)
    for name in names:
        for r in rows(f"{P}/numbers/parsed/{name}.jsonl.zst"):
            n = r["numbers"]; tally["own_use_items"] += 1
            if n["drug"] not in TRIALS: tally["drug_" + n["drug"]] += 1; continue
            tally["sema_or_tirz"] += 1
            has_weeks, has_loss, has_pct = r["weeks"] is not None, r["lost"] is not None, r["percent"] is not None
            if extended and has_weeks and has_loss and not has_pct and n["weight_unit"] in ("lb", "kg") and n["loss_counted_from"] != "before_medication":
                cw = n.get("current_weight")
                if cw and cw + r["lost"] > 0: r["percent"], r["_recovered"], r["_start_lb"] = round(100 * r["lost"] / (cw + r["lost"]), 1), "start weight = current weight + loss, same post", LB(cw + r["lost"], n["weight_unit"])
                elif r["user"] in own_start: r["percent"], r["_recovered"], r["_start_lb"] = round(100 * LB(r["lost"], n["weight_unit"]) / own_start[r["user"]], 1), "start weight from another post by the same person", own_start[r["user"]]
                elif r["user"] in stated: tally["start_weights_disagree"] += 1
                if r.get("_recovered"): has_pct = True; tally["recovered"] += 1
            if not has_weeks and not has_loss and not has_pct: tally["no_time_no_loss"] += 1
            elif has_weeks and not has_loss and not has_pct: tally["time_only"] += 1
            elif not has_weeks: tally["loss_only"] += 1
            elif not has_pct: tally["time_and_loss_no_start_weight"] += 1
            if r["percent"] is None or r["weeks"] is None: continue
            tally["has_percent_and_weeks"] += 1
            if n["loss_counted_from"] == "before_medication": tally["dropped_counted_from_before"] += 1; continue
            if not (1 <= r["weeks"] <= 106 and -10 <= r["percent"] <= 60): tally["dropped_out_of_range"] += 1; continue
            tally["usable_items"] += 1; tally["usable_recovered"] += bool(r.get("_recovered"))
            b = max(1, int(round(r["weeks"] / 4.345)))  # months on the medication; people mostly state months
            for g in groups(r):
                key = (g, n["drug"], b, r["user"])
                if key not in latest or r["utc"] > latest[key][0]: latest[key] = (r["utc"], r["percent"], r["id"], r.get("_recovered"), r.get("_start_lb"))
    cells, people = collections.defaultdict(list), collections.defaultdict(set)
    for (g, drug, b, user), (utc, pct, item_id, how, start_lb) in latest.items(): cells[(g, drug, b)].append((pct, item_id, how, start_lb)); people[(g, drug)].add(user)
    series = collections.defaultdict(dict)
    for (g, drug, b), pts in sorted(cells.items()):
        v = [x[0] for x in pts]
        if len(v) < 20: continue
        t = trial_at(drug, b * 4.345)
        series[g].setdefault(drug, []).append({"month": b, "week": round(b * 4.345, 1), "n": len(v), "p10": round(q(v, 10), 1), "p25": round(q(v, 25), 1), "median": round(statistics.median(v), 1), "mean": round(statistics.mean(v), 1), "p75": round(q(v, 75), 1), "p90": round(q(v, 90), 1),
            "trial": None if t is None else round(t, 1), "above_trial": None if t is None else round(100 * sum(x > t for x in v) / len(v)), "under5": round(100 * sum(x < 5 for x in v) / len(v))})
    pick = {}  # example posts: 8 per drug and month, from the "all" group
    for (g, drug, b), pts in cells.items():
        if g == "all":
            for pct, item_id, how, start_lb in sorted(pts, key=lambda x: hashlib.sha1(x[1].encode()).hexdigest())[:8]: pick[item_id] = (drug, b, pct, how, start_lb)
    dims = collections.defaultdict(list)
    for g in series:
        if g != "all": dims[g.split(":")[0]].append(g)
    return {"tally": dict(tally), "series": series, "dims": {k: sorted(v) for k, v in dims.items()}, "people": {f"{g}|{d}": len(u) for (g, d), u in people.items()},
            "people_total": len(people[("all", "semaglutide")] | people[("all", "tirzepatide")])}, pick

sets, picks = {}, {}
for key in ("strict", "extended"): sets[key], picks[key] = build(key == "extended")
wanted = set(picks["strict"]) | set(picks["extended"])
text, detail = {}, {}
for name in names:
    for r in rows(f"{P}/corpus/{name}.jsonl.zst"):
        if r["id"] in wanted: text[r["id"]] = r
    for r in rows(f"{P}/numbers/parsed/{name}.jsonl.zst"):
        if r["id"] in wanted: detail[r["id"]] = r
for key in sets:
    samples = collections.defaultdict(list)
    for item_id, (drug, b, pct, how, start_lb) in picks[key].items():
        r, d = text[item_id], detail[item_id]; n = d["numbers"]
        samples[f"{drug}|{b}"].append({"id": item_id, "sub": r["subreddit"], "date": datetime.datetime.fromtimestamp(r["utc"], datetime.timezone.utc).strftime("%Y-%m-%d"), "kind": r["kind"], "text": r["message"][:1500], "cut": len(r["message"]) > 1500,
            "percent": pct, "weeks": d["weeks"], "weeks_source": d["weeks_source"], "lost": d["lost"], "unit": n["weight_unit"], "start": n.get("start_weight"), "start_lb": None if not how else round(start_lb),
            "figure": how or ("written" if n.get("percent_lost") is not None else "worked out from weights in the post"), "dose": n.get("dose_mg")})
    sets[key]["samples"] = samples
data = {"built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "trials": TRIALS, "sets": sets, "people_with_consistent_start_weight": len(own_start)}
json.dump(data, open(f"{P}/funnel/pace.json", "w"))
for key, v in sets.items():
    print(key, {k: v["tally"].get(k) for k in ("usable_items", "usable_recovered", "recovered", "time_and_loss_no_start_weight", "start_weights_disagree")}, "people", v["people_total"])
    for drug in TRIALS: print("  ", drug, [(r["month"], r["n"], r["median"]) for r in v["series"]["all"][drug] if r["month"] in (3, 6, 12)])
