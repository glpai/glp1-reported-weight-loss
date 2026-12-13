"""Fair comparisons on the Reddit pace data, no model calls. Follows the idea of the NeurIPS paper (compare like with like),
using standard statistics on stated details (a missing detail is its own category), not the paper's language-model step.

For each comparison A vs B: the raw gap, the gap matched on time on the drug, and the gap weighted on all stated details
(time on the drug, age, sex, BMI, start weight, diabetes, and the drug where both are pooled).
Outcomes: share losing at least 5 / 10 / 15 / 20 / 25 percent, and average percent lost.
One row per person: their latest usable report. Percent lost: stated, or from weights in the post, or with the person's own start
weight from another post (all their stated start weights within 8%). Range: 1 to 106 weeks on the drug, -10% to 60%.
Writes penn/funnel/fair-compare.json.  Usage: python3 scripts/fair-compare.py
"""
import collections, glob, json, os, statistics, subprocess
import numpy as np
P = os.path.expanduser("~/.glpai/experience-library/penn")
LB = lambda v, unit: v * 2.2046 if unit == "kg" else v
def rows(path):
    proc = subprocess.Popen(["zstd", "-dc", path], stdout=subprocess.PIPE)
    for line in proc.stdout: yield json.loads(line)
files = glob.glob(f"{P}/numbers/parsed/*.jsonl.zst")
stated = collections.defaultdict(list)
for f in files:
    for r in rows(f):
        n = r["numbers"]
        if n["drug"] in ("semaglutide", "tirzepatide") and n.get("start_weight") and n["weight_unit"] in ("lb", "kg") and n["loss_counted_from"] != "before_medication" and 90 <= LB(n["start_weight"], n["weight_unit"]) <= 700: stated[r["user"]].append(LB(n["start_weight"], n["weight_unit"]))
own_start = {u: statistics.median(v) for u, v in stated.items() if max(v) / min(v) <= 1.08}
latest, latest_by = {}, {"3 to 6 months": {}, "6 to 12 months": {}, "12 to 24 months": {}}  # latest_by: the person's latest report inside each time window
for f in files:
    for r in rows(f):
        n = r["numbers"]
        if n["drug"] not in ("semaglutide", "tirzepatide") or n["loss_counted_from"] == "before_medication" or r["weeks"] is None: continue
        pct, start_lb = r["percent"], LB(n["start_weight"], n["weight_unit"]) if n.get("start_weight") and n["weight_unit"] in ("lb", "kg") else None
        if pct is None and r["lost"] is not None and n["weight_unit"] in ("lb", "kg"):
            cw = n.get("current_weight")
            if cw and cw + r["lost"] > 0: pct, start_lb = 100 * r["lost"] / (cw + r["lost"]), LB(cw + r["lost"], n["weight_unit"])
            elif r["user"] in own_start: pct, start_lb = 100 * LB(r["lost"], n["weight_unit"]) / own_start[r["user"]], own_start[r["user"]]
        if pct is None or not (1 <= r["weeks"] <= 106 and -10 <= pct <= 60): continue
        bmi = n.get("bmi") or ((start_lb / 2.2046) / (n["height_cm"] / 100) ** 2 if n.get("height_cm") and start_lb else None)
        row = {"utc": r["utc"], "drug": n["drug"], "pct": pct, "weeks": r["weeks"], "age": n.get("age"), "sex": n["sex"], "bmi": bmi, "start_lb": start_lb, "t2d": n["type2_diabetes"], "dose": n.get("dose_mg"),
               "taking": n["currently_taking"]}
        if r["user"] not in latest or r["utc"] > latest[r["user"]]["utc"]: latest[r["user"]] = row
        window = "3 to 6 months" if 13 <= r["weeks"] < 26 else "6 to 12 months" if 26 <= r["weeks"] < 52 else "12 to 24 months" if r["weeks"] >= 52 else None
        if window and (r["user"] not in latest_by[window] or r["utc"] > latest_by[window][r["user"]]["utc"]): latest_by[window][r["user"]] = row
people = list(latest.values())
# The percent lost of each person 12 to 24 months in, for the "move the target" section of the pace page. --dist-only stops here.
import sys as _sys
json.dump({d: sorted(round(v["pct"], 3) for v in latest_by["12 to 24 months"].values() if v["drug"] == d) for d in ("semaglutide", "tirzepatide")}, open(f"{P}/funnel/compare-dist.json", "w"), separators=(",", ":"))
if "--dist-only" in _sys.argv: _sys.exit()

def band(v, cuts, labels):
    if v is None: return "unknown"
    for c, l in zip(cuts, labels):
        if v < c: return l
    return labels[-1]
TIME = [4, 8, 13, 17, 22, 26, 35, 44, 52, 65, 78]
def features(d, with_drug):
    f = {"time": band(d["weeks"], TIME, [f"t{i}" for i in range(len(TIME) + 1)]), "age": band(d["age"], [35, 50], ["under 35", "35-49", "50+"]), "sex": d["sex"], "bmi": band(d["bmi"], [30, 35, 40], ["under 30", "30-34", "35-39", "40+"]),
         "start": band(d["start_lb"], [200, 250, 300], ["under 200", "200-249", "250-299", "300+"]), "t2d": d["t2d"]}
    if with_drug: f["drug"] = d["drug"]
    return f
def logit_fit(X, y, ridge=1.0):
    b = np.zeros(X.shape[1]); R = ridge * np.eye(X.shape[1]); R[0, 0] = 0
    for _ in range(50):
        p = 1 / (1 + np.exp(-X @ b)); step = np.linalg.solve((X * (p * (1 - p))[:, None]).T @ X + R, X.T @ (y - p) - R @ b); b += step
        if np.abs(step).max() < 1e-8: break
    return b
OUTCOMES = {"lost 5% or more": lambda p: p >= 5, "lost 10% or more": lambda p: p >= 10, "lost 15% or more": lambda p: p >= 15, "lost 20% or more": lambda p: p >= 20, "lost 25% or more": lambda p: p >= 25, "average percent lost": lambda p: p}
def prepare(data, with_drug, exclude):
    feats = [{k: v for k, v in features(d, with_drug).items() if k != exclude} for d in data]; cols = sorted({(k, v) for f in feats for k, v in f.items()})
    base = {k: min(v for kk, v in cols if kk == k) for k in {k for k, _ in cols}}; cols = [c for c in cols if c[1] != base[c[0]]]
    X = np.array([[1.0] + [float(f[k] == v) for k, v in cols] for f in feats]); t = np.array([d["a"] for d in data]); pct = np.array([d["pct"] for d in data])
    codes = {v: i for i, v in enumerate(sorted({f["time"] for f in feats}))}; time = np.array([codes[f["time"]] for f in feats])
    return X, t, pct, time
def estimate(X, t, pct, time):
    ps = np.clip(1 / (1 + np.exp(-X @ logit_fit(X, t.astype(float)))), 0.02, 0.98); w1, w0 = t / ps, (1 - t) / (1 - ps); out = {}
    for name, fn in OUTCOMES.items():
        y = fn(pct).astype(float); scale = 1 if name.startswith("average") else 100
        num = den = 0
        for level in np.unique(time):
            m = time == level; a, b = m & (t == 1), m & (t == 0)
            if a.sum() >= 5 and b.sum() >= 5: num += m.sum() * (y[a].mean() - y[b].mean()); den += m.sum()
        out[name] = {"a": scale * y[t == 1].mean(), "b": scale * y[t == 0].mean(), "raw": scale * (y[t == 1].mean() - y[t == 0].mean()), "time_matched": scale * num / den if den else None, "weighted": scale * ((w1 * y).sum() / w1.sum() - (w0 * y).sum() / w0.sum())}
    return out
def compare(title, data, a_label, b_label, is_a, with_drug=False, exclude=None, boots=200):  # exclude: the detail that defines the two groups
    data = [dict(d, a=int(is_a(d))) for d in data if is_a(d) is not None]
    X, t, pct, time = prepare(data, with_drug, exclude); point = estimate(X, t, pct, time); rng = np.random.default_rng(11); draws = collections.defaultdict(list)
    for _ in range(boots):
        i = rng.integers(0, len(t), len(t))
        if 0 < t[i].sum() < len(i):
            for name, v in estimate(X[i], t[i], pct[i], time[i]).items():
                for k in ("time_matched", "weighted"):
                    if v[k] is not None: draws[(name, k)].append(v[k])
    res = {"title": title, "a": a_label, "b": b_label, "n_a": int(t.sum()), "n_b": int((1 - t).sum()), "median_weeks_a": float(np.median([d["weeks"] for d in data if d["a"]])), "median_weeks_b": float(np.median([d["weeks"] for d in data if not d["a"]])), "outcomes": {}}
    for name, v in point.items():
        res["outcomes"][name] = {k: (None if x is None else round(float(x), 1)) for k, x in v.items()}
        for k in ("time_matched", "weighted"):
            if draws[(name, k)]: res["outcomes"][name][k + "_range"] = [round(float(np.percentile(draws[(name, k)], 2.5)), 1), round(float(np.percentile(draws[(name, k)], 97.5)), 1)]
    return res

sema, tirz = [d for d in people if d["drug"] == "semaglutide"], [d for d in people if d["drug"] == "tirzepatide"]
results = [
    compare("Tirzepatide vs semaglutide", people, "tirzepatide", "semaglutide", lambda d: d["drug"] == "tirzepatide"),
    *[compare(f"Tirzepatide vs semaglutide, people {w} on the drug", list(v.values()), "tirzepatide", "semaglutide", lambda d: d["drug"] == "tirzepatide") for w, v in latest_by.items()],
    compare("Tirzepatide vs semaglutide, people who say they have no diabetes or do not mention it", [d for d in people if d["t2d"] != "yes"], "tirzepatide", "semaglutide", lambda d: d["drug"] == "tirzepatide"),
    compare("Type 2 diabetes vs no diabetes (both drugs)", people, "type 2 diabetes", "says no diabetes", lambda d: True if d["t2d"] == "yes" else False if d["t2d"] == "no" else None, with_drug=True, exclude="t2d"),
    compare("High dose vs low dose, tirzepatide (12.5-15 mg vs 2.5-5 mg)", tirz, "12.5 to 15 mg", "2.5 to 5 mg", lambda d: None if d["dose"] is None else True if d["dose"] >= 12.5 else False if d["dose"] <= 5 else None),
    compare("High dose vs low dose, semaglutide (2 mg or more vs 1 mg or less)", sema, "2 mg or more", "1 mg or less", lambda d: None if d["dose"] is None else True if d["dose"] >= 2 else False if d["dose"] <= 1 else None),
    compare("Women vs men (both drugs)", people, "women", "men", lambda d: True if d["sex"] == "female" else False if d["sex"] == "male" else None, with_drug=True, exclude="sex"),
]
json.dump({"people": len(people), "trial_surmount5_72wk": {"lost 10% or more": [81.6, 60.5], "lost 15% or more": [64.6, 40.1], "lost 20% or more": [48.4, 27.3], "lost 25% or more": [31.6, 16.1], "average percent lost": [20.2, 13.7]}, "comparisons": results}, open(f"{P}/funnel/fair-compare.json", "w"), indent=1)
print("people", len(people))
for r in results:
    print(f"\n== {r['title']}  | {r['a']} n={r['n_a']} (median {r['median_weeks_a']:.0f} wk) vs {r['b']} n={r['n_b']} (median {r['median_weeks_b']:.0f} wk)")
    for name, v in r["outcomes"].items(): print(f"   {name:22s} A {v['a']:5.1f}  B {v['b']:5.1f}  raw {v['raw']:+5.1f}  time-matched {v['time_matched']:+5.1f} {v.get('time_matched_range')}  weighted {v['weighted']:+5.1f} {v.get('weighted_range')}")
