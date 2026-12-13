"""Writes every number, table and figure of the manuscript from the saved result files, then compiles the manuscript with Tectonic.
Nothing in paper/generated/ is typed by hand. Usage: python3 scripts/paper-build.py [--no-compile]
"""
import json, math, os, statistics, subprocess, sys
R = os.path.expanduser("~/.glpai/experience-library"); F = f"{R}/penn/funnel"; G = os.environ.get("PAPER_GENERATED", f"{R}/paper/generated")  # PAPER_GENERATED: write somewhere else, for checks
J = lambda name: json.load(open(f"{F}/{name}"))
funnel, pace, fair = J("data.json"), J("pace.json"), J("fair-compare.json")
n = lambda v: f"{int(round(v)):,}".replace(",", "{,}")
p1 = lambda v: f"{v:.1f}"
macros = {}
def M(name, value): assert name.isalpha() and name not in macros, name; macros[name] = str(value)

# ---- funnel
for w, tag in (("paper", "Paper"), ("all", "All")):
    d, t = funnel["drops"][w], funnel["windows"][w]["dims"]["total"]
    M(f"downloaded{tag}", n(d["downloaded"])); M(f"kept{tag}", n(funnel["kept"][w])); M(f"keptShare{tag}", p1(100 * funnel["kept"][w] / d["downloaded"]))
    M(f"own{tag}", n(t["own"])); M(f"ownShare{tag}", p1(100 * t["own"] / t["kept"])); M(f"ownUsers{tag}", n(t["own_users"]))
    M(f"noDrug{tag}", n(d["no_drug"])); M(f"noDrugShare{tag}", p1(100 * d["no_drug"] / d["downloaded"]))
M("fileRows", n(funnel["drops"]["all"]["file_rows"])); M("crossposts", n(funnel["drops"]["all"]["file_rows"] - funnel["drops"]["all"]["downloaded"])); M("unparsedOwn", n(funnel["unparsed_own_use"]))
# ---- share of rows dropped for not naming a medication, by kind of community (from the full raw scan)
_MED = {"mounjaro", "ozempic", "semaglutide", "zepbound", "wegovyweightloss", "tirzepatidecompound", "glp1"}; _rows = {True: 0, False: 0}; _nodrug = {True: 0, False: 0}
for _f in J("raw-tally.json")["files"].values():
    for _sub, _states in _f["bySub"].items():
        for _state, _v in _states.items(): _rows[_sub.lower() in _MED] += _v; _nodrug[_sub.lower() in _MED] += _v if _state == "drop:no_drug" else 0
assert sum(_nodrug.values()) == funnel["drops"]["all"]["no_drug"] and sum(_rows.values()) == funnel["drops"]["all"]["downloaded"]
M("noDrugMedShare", p1(100 * _nodrug[True] / _rows[True])); M("noDrugGenShare", p1(100 * _nodrug[False] / _rows[False]))

# ---- pace
S, E = pace["sets"]["strict"], pace["sets"]["extended"]
M("pacePosts", n(S["tally"]["usable_items"])); M("pacePeople", n(S["people_total"])); M("pacePostsExt", n(E["tally"]["usable_items"])); M("pacePeopleExt", n(E["people_total"])); M("paceCandidates", n(S["tally"]["sema_or_tirz"])); M("paceBoth", n(S["tally"]["has_percent_and_weeks"]))
M("paceDropBefore", n(S["tally"]["dropped_counted_from_before"])); M("paceDropRange", n(S["tally"]["dropped_out_of_range"])); M("paceSemaPeople", n(S["people"]["all|semaglutide"])); M("paceTirzPeople", n(S["people"]["all|tirzepatide"])); M("paceBothDrugs", n(S["people"]["all|semaglutide"] + S["people"]["all|tirzepatide"] - S["people_total"]))
name = {1: "One", 3: "Three", 6: "Six", 12: "Twelve"}
rows = []
for m in (1, 3, 6, 9, 12, 18, 24):
    for drug, tag in (("semaglutide", "Sema"), ("tirzepatide", "Tirz")):
        r = next(x for x in S["series"]["all"][drug] if x["month"] == m); e = next(x for x in E["series"]["all"][drug] if x["month"] == m)
        if m in name: M(f"pace{tag}{name[m]}", p1(r["median"])); M(f"trial{tag}{name[m]}", p1(r["trial"])); M(f"above{tag}{name[m]}", r["above_trial"])
        if m == 12: M(f"underFive{tag}", r["under5"]); M(f"paceExt{tag}Twelve", p1(e["median"]))
        rows.append(f"{m if drug == 'semaglutide' else ''} & {drug.capitalize()} & {n(r['n'])} & {r['median']:.1f} & {r['mean']:.1f} & {r['p25']:.1f}--{r['p75']:.1f} & {'--' if r['trial'] is None else p1(r['trial'])} & {'--' if r['above_trial'] is None else r['above_trial']} & {e['median']:.1f} \\\\")
open(f"{G}/table-pace.tex", "w").write("\n".join(rows))
M("meanMedianMaxGap", p1(max(abs(x["mean"] - x["median"]) for d in ("semaglutide", "tirzepatide") for x in S["series"]["all"][d] if x["month"] in (1, 3, 6, 9, 12, 18, 24))))
fig = []
for drug, col in (("semaglutide", "colA"), ("tirzepatide", "colB")):
    r = [x for x in S["series"]["all"][drug] if x["month"] <= 24]; c = lambda k: " ".join(f"({x['month']},{x[k]})" for x in r)
    trial = " ".join(f"({w / 4.345:.2f},{v})" for w, v in pace["trials"][drug]["curve"])
    fig.append("\\nextgroupplot[title={%s}]\n\\addplot[name path=hi, draw=none] coordinates {%s};\n\\addplot[name path=lo, draw=none] coordinates {%s};\n\\addplot[%s, opacity=0.18] fill between[of=hi and lo];\n\\addplot[%s, very thick] coordinates {%s};\n\\addplot[black, thick, dashed] coordinates {%s};" % (drug.capitalize(), c("p75"), c("p25"), col, col, c("median"), trial))
open(f"{G}/fig-pace.tex", "w").write("\n".join(fig))

# ---- fair comparisons
by = {c["title"]: c for c in fair["comparisons"]}; long = by["Tirzepatide vs semaglutide, people 12 to 24 months on the drug"]; allc = by["Tirzepatide vs semaglutide"]; trial5 = fair["trial_surmount5_72wk"]
M("cmpPeople", n(fair["people"])); M("cmpLongTirz", n(long["n_a"])); M("cmpLongSema", n(long["n_b"])); rows = []
for key, label in (("lost 10% or more", "$\\geq$10\\%"), ("lost 15% or more", "$\\geq$15\\%"), ("lost 20% or more", "$\\geq$20\\%"), ("lost 25% or more", "$\\geq$25\\%"), ("average percent lost", "Mean \\% lost")):
    o, a, t = long["outcomes"][key], allc["outcomes"][key], trial5[key]
    rows.append(f"{label} & {a['weighted']:+.1f} ({a['weighted_range'][0]:.1f}, {a['weighted_range'][1]:.1f}) & {o['a']:.1f} & {o['b']:.1f} & {o['weighted']:+.1f} ({o['weighted_range'][0]:.1f}, {o['weighted_range'][1]:.1f}) & {t[0]:.1f} & {t[1]:.1f} & {t[0] - t[1]:+.1f} \\\\")
open(f"{G}/table-compare.tex", "w").write("\n".join(rows))
avg = long["outcomes"]["average percent lost"]; M("cmpLongGap", p1(avg["weighted"])); M("cmpLongLow", p1(avg["weighted_range"][0])); M("cmpLongHigh", p1(avg["weighted_range"][1])); M("cmpAllGap", p1(allc["outcomes"]["average percent lost"]["weighted"]))
t2d = by["Type 2 diabetes vs no diabetes (both drugs)"]["outcomes"]["average percent lost"]; M("tTwoDRaw", f"{t2d['raw']:+.1f}"); M("tTwoDAdj", f"{t2d['weighted']:+.1f}"); M("tTwoDLow", p1(t2d["weighted_range"][0])); M("tTwoDHigh", p1(t2d["weighted_range"][1]))

# ---- supplement: prompts and the term list
esc = lambda s: s
open(f"{G}/prompt-numbers.txt", "w").write(open(f"{R}/scripts/numbers-prompt-v3.txt").read())
sys.path.insert(0, f"{R}/scripts")
# ---- hand check of the numbers step (labels saved by scripts/label-server.mjs, tab 3; marks were made without sight of the second model's)
_rl = lambda f: [json.loads(l) for l in open(f"{R}/penn/{f}") if l.strip()]
hand = {r["id"]: r for r in _rl("labels/numbers3.jsonl")}; judge = {r["id"]: r for r in _rl("labels/opus-numbers-v3-haiku-think.jsonl")}
_num = lambda r: (r.get("derived") or {}).get("weeks") is not None or any(r["numbers"].get(k) is not None for k in ("start_weight", "current_weight", "weight_lost", "percent_lost"))
pilot = [r for r in _rl("pilot/numbers-v3-haiku-think.jsonl") if r.get("numbers")]; assert all(i in {r["id"] for r in pilot if _num(r)} for i in hand), "a checked item is outside the pool described in the paper"
marks = [(i, k, v) for i, r in hand.items() for k, v in r["marks"].items()]; differ = [(i, k) for i, k, v in marks if judge[i]["marks"].get(k) not in (None, v)]
_FIELD = {"drug": "medication", "weeks_on_drug": "time on treatment", "dose_mg": "dose", "start_weight": "start weight", "current_weight": "current weight", "weight_lost": "weight lost", "percent_lost": "percentage lost", "loss_counted_from": "origin of the loss", "type2_diabetes": "diabetes status"}
_WORD = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]; _w = lambda k: _WORD[k] if k < 10 else str(k)
wrong = [k for _, k, v in marks if v == "wrong"]; right = lambda f: sum(k == f and v == "right" for _, k, v in marks); total = lambda f: sum(k == f for _, k, _ in marks)
_list = sorted({k for k in wrong}, key=list(_FIELD).index); _parts = [f"{_w(wrong.count(k))} {_FIELD[k]}{'s' if wrong.count(k) > 1 and not _FIELD[k].endswith('s') else ''}" for k in _list]
_join = lambda a: a[0] if len(a) == 1 else ", ".join(a[:-1]) + " and " + a[-1]
missed = sum(bool(r["missed"]) for r in hand.values())
def _jc(f): shown = [r for r in judge.values() if r["shown"].get(f) is not None]; return len(shown), sum(r["marks"].get(f) == "wrong" for r in shown), sum(r["marks"].get(f) == "wrong" and r["shown"].get(f) is None for r in judge.values())
(_ws, _ww, _wm), (_ls, _lw, _lm) = _jc("weeks_on_drug"), _jc("weight_lost")
M("judgeItems", len(judge)); M("judgeResult", f"of {_ws} computed times on treatment it judged {_w(_ww)} wrong, and of {_ls} weights lost {_w(_lw)}; it judged that a stated time had been missed in {_w(_wm)} further item{'s' if _wm != 1 else ''} and a stated loss in {_w(_lm)}")
_di = len({i for i, _ in differ})
M("handJudge", "The second model's marks agreed with the author's on every value." if not differ else f"The second model's marks differed from the author's on {_w(len(differ))} of these values, in {_w(_di)} item{'s' if _di > 1 else ''}.")
# The sentence is written here, not in weight.tex, so it cannot disagree with the labels.
M("handResult", (f"All {len(marks)} recorded values in these items were marked correct" if not wrong else f"Of {len(marks)} recorded values in these items, {len(marks) - len(wrong)} were marked correct") + f", including {right('weeks_on_drug')} of {total('weeks_on_drug')} computed times on treatment and {right('weight_lost')} of {total('weight_lost')} weights lost"
  + (f"; marked wrong: {_join(_parts)}" if wrong else "") + ". " + ("No stated value was marked as missed." if not missed else f"In {_w(missed)} item{'s' if missed > 1 else ''} the model had missed a stated value."))
M("handItems", len(hand)); M("handPool", sum(_num(r) for r in pilot)); M("handValues", len(marks)); M("handWrong", sum(v == "wrong" for _, _, v in marks)); M("handMissed", sum(bool(r["missed"]) for r in hand.values()))
M("handWeeks", sum(k == "weeks_on_drug" for _, k, _ in marks)); M("handLost", sum(k == "weight_lost" for _, k, _ in marks)); M("handDiffer", len(differ)); M("handDifferItems", len({i for i, _ in differ}))
# Supplementary subgroup table (weight paper): median percent lost at months 6 and 12, from the explorer rows (scripts/explore-build.py).
import statistics as _st
ex = json.load(open(f"{R}/penn/funnel/explore.json"))
_months = {}
for _r in ex["rows"]: _months.setdefault(_r[8], set()).add(_r[1])
M("oneMonthShare", round(100 * sum(len(v) == 1 for v in _months.values()) / len(_months)))  # people who appear in a single month (extended set, months 1 to 24)
def cell(drug, month, col=None, val=None):
    v = [r[2] for r in ex["rows"] if r[0] == drug and r[1] == month and (col is None or r[col] == val)]
    return f"{len(v):,}".replace(",", "{,}") + f" & {_st.median(v):.1f}" if len(v) >= 20 else f"{len(v)} & --"
SUB = [("All people", None, None, ""), ("Under 200 lb", 3, 1, "Starting weight"), ("200 to 249 lb", 3, 2, ""), ("250 to 299 lb", 3, 3, ""), ("300 lb or more", 3, 4, ""), ("Women", 5, 1, "Sex"), ("Men", 5, 2, ""),
       ("Under 30", 7, 1, "Age, years"), ("30 to 39", 7, 2, ""), ("40 to 49", 7, 3, ""), ("50 to 59", 7, 4, ""), ("60 or older", 7, 5, ""), ("Type 2 diabetes", 6, 1, "Diabetes status"), ("States no diabetes", 6, 2, "")]
lines = []
for label, col, val, head in SUB:
    if head: lines.append(f"\\addlinespace \\multicolumn{{9}}{{l}}{{\\emph{{{head}}}}} \\\\")
    lines.append(("\\quad " if col is not None else "") + label + " & " + " & ".join(cell(d, m, col, val) for d in (0, 1) for m in (6, 12)) + " \\\\")
open(f"{G}/table-subgroups.tex", "w").write("\n".join(lines) + "\n")
_all = {(d, m): _st.median([r[2] for r in ex["rows"] if r[0] == d and r[1] == m]) for d in (0, 1) for m in (6, 12)}
assert f"{_all[(0, 12)]:.1f}" == macros["paceExtSemaTwelve"] and f"{_all[(1, 12)]:.1f}" == macros["paceExtTirzTwelve"], _all  # same people as the extended pace set
M("subSex", f"{ex['cover']['sex']:,}".replace(",", "{,}")); M("subAge", f"{ex['cover']['age']:,}".replace(",", "{,}")); M("subDiabetes", f"{ex['cover']['diabetes']:,}".replace(",", "{,}")); M("subStart", f"{ex['cover']['start']:,}".replace(",", "{,}"))
# ---- figures of the weight paper
raw = lambda k: int(macros[k].replace("{,}", ""))
fmt = lambda v: f"{v:,}".replace(",", "{,}")
flow = [("Posts and comments downloaded from 13 communities", raw("downloadedAll"), "Did not pass the keyword rules", raw("downloadedAll") - raw("keptAll")),
        ("Mention semaglutide or tirzepatide", raw("keptAll"), "Not the author's own use, or no usable answer", raw("keptAll") - raw("ownAll")),
        ("Describe the author's own use", raw("ownAll"), "Figures refer to another or no medication", raw("ownAll") - raw("paceCandidates")),
        ("Figures refer to semaglutide or tirzepatide", raw("paceCandidates"), "No time on treatment, or no percentage lost", raw("paceCandidates") - raw("paceBoth")),
        ("State time on treatment and percentage lost", raw("paceBoth"), "Loss counted from before the first dose, or out of range", raw("paceBoth") - raw("pacePosts")),
        (f"Analyzed: {macros['pacePosts']} items from {macros['pacePeople']} people", None, None, None)]
t = ["\\begin{tikzpicture}[node distance=11mm, box/.style={draw, rounded corners=2pt, align=center, text width=7.4cm, inner sep=5pt, font=\\small}, side/.style={draw=gray, rounded corners=2pt, align=left, text width=6.2cm, inner sep=4pt, font=\\footnotesize, text=black!75}, >=stealth]"]
for i, (label, count, why, dropped) in enumerate(flow):
    body = label if count is None else f"{label}\\\\ \\textbf{{{fmt(count)}}}"
    t.append(f"\\node[box{', fill=colA!12' if count is None else ''}] (b{i}) " + (f"[below=of b{i - 1}] " if i else "") + f"{{{body}}};")
    if i: t.append(f"\\draw[->] (b{i - 1}) -- (b{i});")
for i, (label, count, why, dropped) in enumerate(flow):
    if why: t.append(f"\\coordinate (m{i}) at ($(b{i}.south)!0.5!(b{i + 1}.north)$); \\node[side, anchor=west] (s{i}) at ($(m{i})+(4.6cm,0)$) {{{why}: \\textbf{{{fmt(dropped)}}}}}; \\draw[->, gray] (m{i}) -- (s{i}.west);")
t.append("\\end{tikzpicture}")
open(f"{G}/fig-flow.tex", "w").write("\n".join(t) + "\n")

sd = json.load(open(f"{R}/penn/funnel/strict-dist.json")); t = []
for d, title, key, color in (("semaglutide", "Semaglutide", "Sema", "colA"), ("tirzepatide", "Tirzepatide", "Tirz", "colB")):
    v = sd[d]["12"]; assert f"{_st.median(v):.1f}" == macros[f"pace{key}Twelve"]
    trial = float(macros[f"trial{key}Twelve"]); edges = [x * 2.5 for x in range(-2, 23)]  # -5 to 55 in steps of 2.5; values outside go to the end bins
    counts = [0] * (len(edges) - 1)
    for x in v: counts[min(len(counts) - 1, max(0, int((x - edges[0]) // 2.5)))] += 1
    pts = " ".join(f"({edges[i]},{100 * c / len(v):.2f})" for i, c in enumerate(counts)) + f" ({edges[-1]},0)"
    above = round(100 * sum(x > trial for x in v) / len(v))
    med = macros[f"pace{key}Twelve"]
    t.append(f"\\nextgroupplot[title={{{title} ({fmt(len(v))} people)}}]\n\\addplot[ybar interval, fill={color}, fill opacity=0.75, draw=white, line width=0.6pt] coordinates {{{pts}}};\n"
        f"\\draw[black, thick, dashed] (axis cs:{trial},0) -- (axis cs:{trial},14.2);\n\\node[anchor=south east, inner sep=2pt, font=\\footnotesize, align=right] at (axis cs:{trial},14.2) {{Trial\\\\mean {trial:.1f}\\%}};\n"
        f"\\draw[black, thick] (axis cs:{med},0) -- (axis cs:{med},14.2);\n\\node[anchor=south west, inner sep=2pt, font=\\footnotesize, align=left] at (axis cs:{med},14.2) {{Posters\\\\median {med}\\%}};\n"
        f"\\node[anchor=north east, font=\\footnotesize, align=right] at (axis cs:55,12.6) {{{above}\\% above\\\\the trial mean}};")
open(f"{G}/fig-dist.tex", "w").write("\n".join(t) + "\n")

t = []; keys = [("lost 10% or more", "$\\geq$10\\%"), ("lost 15% or more", "$\\geq$15\\%"), ("lost 20% or more", "$\\geq$20\\%"), ("lost 25% or more", "$\\geq$25\\%")]
def gap_series(items):
    ours = " ".join(f"({long['outcomes'][k]['weighted']:.1f},{len(items) - i}) += ({long['outcomes'][k]['weighted_range'][1] - long['outcomes'][k]['weighted']:.1f},0) -= ({long['outcomes'][k]['weighted'] - long['outcomes'][k]['weighted_range'][0]:.1f},0)" for i, (k, _) in enumerate(items))
    theirs = " ".join(f"({trial5[k][0] - trial5[k][1]:.1f},{len(items) - i})" for i, (k, _) in enumerate(items))
    return (f"\\addplot[only marks, mark=*, mark size=2.6pt, black, error bars/.cd, x dir=both, x explicit, error bar style={{thick}}] coordinates {{{ours}}};\n"
            f"\\addplot[only marks, mark=diamond, mark size=4pt, thick, black!55] coordinates {{{theirs}}};")
labels = lambda items: ",".join(f"{{{l}}}" for _, l in reversed(items))
t.append(f"\\nextgroupplot[title={{Share of people reaching each loss}}, xlabel={{Tirzepatide minus semaglutide (percentage points)}}, xmin=0, xmax=28, ymin=0.4, ymax=4.6, ytick={{1,2,3,4}}, yticklabels={{{labels(keys)}}}, legend to name=gapleg, legend columns=2, legend style={{font=\\footnotesize, draw=none, /tikz/every even column/.append style={{column sep=10pt}}}}]\n" + gap_series(keys) + "\n\\legend{Posters at 12--24 months (95\\% interval), SURMOUNT-5 at 72 weeks}")
t.append("\\nextgroupplot[title={Mean body weight lost}, xlabel={Tirzepatide minus semaglutide (points of body weight)}, xmin=0, xmax=10, ymin=0.4, ymax=1.6, ytick={1}, yticklabels={Mean}]\n" + gap_series([("average percent lost", "Mean")]))
open(f"{G}/fig-gap.tex", "w").write("\n".join(t) + "\n")

t = []; yl = []; y = len(SUB) + 4
for label, col, val, head in SUB:
    if head: y -= 1; yl.append((y, f"\\textit{{{head}}}")); y -= 1
    yl.append((y, label)); pts = {}
    for d in (0, 1):
        v = sorted(r[2] for r in ex["rows"] if r[0] == d and r[1] == 12 and (col is None or r[col] == val))
        if len(v) >= 20: pts[d] = (_st.median(v), _st.quantiles(v, n=4, method="inclusive"))
    for d, color, off in ((0, "colA", 0.17), (1, "colB", -0.17)):
        if d in pts: m, qs = pts[d]; t.append((d, f"({m:.1f},{y + off:.2f}) += ({qs[2] - m:.1f},0) -= ({m - qs[0]:.1f},0)"))
    if col is None: y -= 0.4
    else: y -= 0
    y -= 1
ymin = y + 0.3; ymax = len(SUB) + 6.6
series = "\n".join(f"\\addplot[only marks, mark=*, mark size=2.2pt, {c}, error bars/.cd, x dir=both, x explicit, error bar style={{line width=0.9pt, {c}!70}}] coordinates {{{' '.join(p for dd, p in t if dd == d)}}};" for d, c in ((0, "colA"), (1, "colB")))
open(f"{G}/fig-subgroups.tex", "w").write(f"\\begin{{axis}}[width=0.78\\textwidth, height=0.72\\textwidth, xmin=10, xmax=42, ymin={ymin:.1f}, ymax={ymax:.1f}, xlabel={{Body weight lost at 12 months (\\%)}}, ytick={{{','.join(str(a) for a, _ in yl)}}}, yticklabels={{{','.join('{' + b + '}' for _, b in yl)}}}, yticklabel style={{font=\\small, align=right}}, ytick style={{draw=none}}, xmajorgrids, grid style={{gray!20}}, legend style={{font=\\footnotesize, draw=none, at={{(0.98,0.03)}}, anchor=south east}}]\n"
    f"\\draw[colA, dashed, thick] (axis cs:{macros['trialSemaTwelve']},{ymin:.1f}) -- (axis cs:{macros['trialSemaTwelve']},{ymax - 1.9:.1f}) node[above left, inner sep=1pt, font=\\footnotesize, align=right] {{Trial mean\\\\ {macros['trialSemaTwelve']}\\%}};\n\\draw[colB, dashed, thick] (axis cs:{macros['trialTirzTwelve']},{ymin:.1f}) -- (axis cs:{macros['trialTirzTwelve']},{ymax - 1.9:.1f}) node[above right, inner sep=1pt, font=\\footnotesize, align=left] {{Trial mean\\\\ {macros['trialTirzTwelve']}\\%}};\n{series}\n\\legend{{Semaglutide, Tirzepatide}}\n\\end{{axis}}\n")
open(f"{G}/numbers.tex", "w").write("".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in sorted(macros.items())))
print(len(macros), "numbers,", len(os.listdir(G)), "generated files")
PAPERS = ["weight.tex"]
if "--no-compile" not in sys.argv:
    for name in PAPERS:
        out = subprocess.run(["tectonic", "-X", "compile", name, "--keep-logs"], cwd=f"{R}/paper", capture_output=True, text=True)
        print(name, (out.stdout + out.stderr)[-900:]); print(name, "exit", out.returncode)
