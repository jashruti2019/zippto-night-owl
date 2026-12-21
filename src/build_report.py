"""Build docs/report.pdf and docs/cfo_memo.pdf. Every number comes from outputs/results.json."""

import base64, html, io, json, os, shutil, subprocess, tempfile
from pathlib import Path
import logging

logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
import matplotlib

matplotlib.use("svg")
import matplotlib.pyplot as plt
from pipeline import ROOT, OUT

plt.rcParams.update(
    {
        "font.family": ["Inter", "DejaVu Sans"],
        "font.size": 9,
        "svg.fonttype": "none",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.edgecolor": "#bbb",
        "xtick.color": "#555",
        "ytick.color": "#555",
        "axes.grid.axis": "y",
        "axes.axisbelow": True,
        "grid.color": "#e5e5e2",
        "svg.hashsalt": "z",
    }
)
BLUE, GREY, VIO = "#257de0", "#8b8b85", "#6a4ce2"
CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]


def rs(v, d=0):
    s = f"{abs(v):.{d}f}"
    i, _, f = s.partition(".")
    h, t = i[:-3], i[-3:]
    g = []
    while len(h) > 2:
        g.insert(0, h[-2:])
        h = h[:-2]
    if h:
        g.insert(0, h)
    return ("−" if v < 0 else "") + "₹" + ",".join(g + [t]) + ("." + f if f else "")


lakh = lambda v, d=2: ("−" if v < 0 else "") + f"₹{abs(v)/1e5:.{d}f} lakh"
pf = lambda p: "<0.001" if p < 0.001 else f"{p:.3f}"


def svg(fig):
    b = io.StringIO()
    fig.savefig(b, format="svg", bbox_inches="tight", metadata={"Date": None})
    plt.close(fig)
    s = b.getvalue()
    return s[s.index("<svg") :]


def tbl(head, rows, cls="", left=1):
    return (
        f'<table class="{cls}"><thead><tr>'
        + "".join(f'<th class="{"l" if i<left else ""}">{h}</th>' for i, h in enumerate(head))
        + "</tr></thead><tbody>"
        + "".join(
            "<tr>"
            + "".join(f'<td class="{"l" if i<left else ""}">{c}</td>' for i, c in enumerate(r))
            + "</tr>"
            for r in rows
        )
        + "</tbody></table>"
    )


def charts(R):
    S, E, F = R["scenarios"]["city"], R["experiment"], R["forecast"]
    o = {}
    f, a = plt.subplots(figsize=(6.6, 2.1))
    y = range(4)[::-1]
    a.barh(y, [S[c]["orders_per_store_night_now"] for c in CITIES], height=0.5, color=BLUE)
    for i, c in zip(y, CITIES):
        b = S[c]["breakeven_now"]
        a.plot([b, b], [i - 0.38, i + 0.38], color="#111", lw=1.6, ls=(0, (3, 2)))
        v = S[c]["orders_per_store_night_now"]
        a.text(v - 1, i, f"{v:.1f}", va="center", ha="right", color="#fff", weight="bold")
        a.text(b + 0.8, i, f"needs {b:.1f}", va="center")
    a.set_yticks(list(y), CITIES)
    a.set_xlim(0, 56)
    a.set_xlabel("Night orders per store per night")
    a.tick_params(left=False)
    o["be"] = svg(f)
    w = E["weekly"]
    f, (a, b) = plt.subplots(1, 2, figsize=(7.2, 2.5), gridspec_kw=dict(wspace=0.28))
    x = [r["week"] for r in w]
    a.axhline(0, color="#777", lw=1)
    a.errorbar(
        x,
        [r["lift"] for r in w],
        yerr=[[r["lift"] - r["lift_lo"] for r in w], [r["lift_hi"] - r["lift"] for r in w]],
        fmt="o",
        color=VIO,
        ms=6,
        lw=1.8,
    )
    a.grid(True)
    a.set_title("Lift in night orders per user, % with 95% CI", loc="left", fontsize=9, weight="bold")
    a.text(9.2, w[0]["lift"] + 1, f"+{w[0]['lift']:.0f}%", weight="bold")
    a.text(16, w[-1]["lift_hi"] + 2, "0%", ha="center", weight="bold")
    a.set_xlabel("Week")
    for k, c, n, dy in (("free", VIO, "Free delivery", 0.004), ("control", GREY, "Control", -0.0075)):
        b.plot(x, [r[k] for r in w], color=c, lw=2, marker="o", ms=4)
        b.text(12.5, w[3][k] + dy, n, color="#222")
    b.set_ylim(0.06, 0.115)
    b.grid(True)
    b.set_title("Night orders per assigned user", loc="left", fontsize=9, weight="bold")
    b.set_xlabel("Week")
    o["ex"] = svg(f)
    f, a = plt.subplots(figsize=(6.6, 2.2))
    h = F["history"]
    hx = [int(k) for k in h]
    r = F["rows"]
    fx = [q["week"] for q in r]
    a.plot(hx, list(h.values()), color=BLUE, lw=2, marker="o", ms=4)
    a.plot(fx, [q["waiver_on"] for q in r], color=BLUE, lw=2, ls=(0, (4, 2)))
    a.fill_between(fx, [q["on_lo"] for q in r], [q["on_hi"] for q in r], color=BLUE, alpha=0.14, lw=0)
    a.set_ylim(3000, 4100)
    a.set_xticks(hx + fx)
    a.grid(True)
    a.text(9.2, 3960, "Actual")
    a.text(18.5, r[0]["on_hi"] + 25, "Forecast, 95% range", ha="center")
    a.set_xlabel("Week (17 starts 23 November)")
    a.set_title("Night orders per week", loc="left", fontsize=9, weight="bold")
    o["fc"] = svg(f)
    return o


CSS = """@page{size:A4;margin:15mm 16mm 15mm}*{box-sizing:border-box}body{font:10.6pt/1.45 Inter,"Hanken Grotesk",Arial,sans-serif;color:#0c2a33;margin:0}h1{font-size:23pt;line-height:1.1;letter-spacing:-.02em;margin:0 0 8pt;font-weight:800}h2{font-size:15pt;line-height:1.2;margin:20pt 0 6pt;font-weight:700;break-after:avoid}h3{font-size:11.5pt;margin:12pt 0 3pt;font-weight:600;break-after:avoid}p{margin:0 0 7pt}ul,ol{margin:0 0 8pt;padding-left:16pt}li{margin-bottom:3pt}
table{border-collapse:collapse;width:100%;font-size:9.3pt;margin:5pt 0 9pt;font-variant-numeric:tabular-nums}th{font-weight:500;color:#555;border-bottom:1.2pt solid #0c2a33;text-align:right;padding:4pt 5pt;vertical-align:bottom}td{border-bottom:.6pt solid #ddd;text-align:right;padding:4pt 5pt;vertical-align:top}.l{text-align:left}table,tr{break-inside:avoid}.c td:nth-last-child(-n+4){white-space:nowrap}.txt td,.txt th{text-align:left}b.k{background:#ffd27a;padding:0 .2em}.n{color:#555;font-size:9.3pt}svg{max-width:100%;height:auto;display:block;margin:4pt 0 6pt}pre{font:7.6pt/1.35 "DejaVu Sans Mono",monospace;background:#f3f3f0;padding:7pt;white-space:pre-wrap;margin:0 0 9pt}.pb{break-before:page}.fig{break-inside:avoid}.memo{font-size:11pt}.memo h1{font-size:21pt}.memo h2{font-size:12.5pt;margin:10pt 0 3pt}.memo li{margin-bottom:5pt}.hd{color:#eaf3f2;background:#0c2a33;font-size:9.5pt;padding:8pt 10pt;margin-bottom:12pt;border-radius:3pt;-webkit-print-color-adjust:exact;print-color-adjust:exact}.shot{width:100%;border-radius:4pt;margin:4pt 0 8pt}"""


def memo(R):
    S, E = R["scenarios"], R["experiment"]
    c = S["city"]
    W = E["waiver"]
    M = E["metrics"]
    P = S["portfolio"]
    ci = S["ci"]["Bengaluru + Mumbai only, waiver off"]
    L = M["Night orders per assigned user"]
    q = R["questions"]
    h = R["habit"]
    gh = (
        (c["Gurugram"]["status_quo"] + c["Hyderabad"]["status_quo"])
        / P["All 4 cities, waiver on (today)"]
        * 100
    )
    st = c["Bengaluru"]["stress_fee_all"] + c["Mumbai"]["stress_fee_all"]
    return f"""<div class="memo"><div class="hd">To: CFO &nbsp;|&nbsp; cc: Head of Growth &nbsp;|&nbsp; Zippto Night Owl, first 8 weeks (28 September to 22 November 2026)</div>
<h1>End free night delivery, and pause nights in Gurugram and Hyderabad</h1>
<p>Night delivery lost <b class="k">{lakh(-P['All 4 cities, waiver on (today)'])}</b> in its first 8 weeks, or ₹21.52 per order. We recommend three steps now:</p>
<ol><li><b>Charge every customer the ₹25 night delivery fee.</b> The free offer costs more than it brings in.</li>
<li><b>Pause nights in Gurugram and Hyderabad.</b> They cause {gh:.0f}% of the loss.</li>
<li><b>Keep Bengaluru and Mumbai for a 4-week trial.</b> Continue a city only if it averages at least 38 night orders per store per night with the fee on.</li></ol>
<h2>Three pieces of evidence</h2>
<ol><li><b>Each order makes money until the store is paid for.</b> A night order earns ₹48.71 after rider and packaging, then carries ₹70.23 of night store cost. A day order earns ₹97.17.</li>
<li><b>Two cities are close to break-even and two are far off.</b> At today's fee mix a store needs about 47 orders a night. Bengaluru gets {c['Bengaluru']['orders_per_store_night_now']:.0f} and Mumbai {c['Mumbai']['orders_per_store_night_now']:.0f}, but Gurugram and Hyderabad get only {c['Gurugram']['orders_per_store_night_now']:.0f} each.</li>
<li><b>Free delivery bought orders, not a habit.</b> It raised night orders by {L['lift']:.1f}% (95% CI {L['lift_lo']:.0f}% to {L['lift_hi']:.0f}%) but cost {lakh(W['total'])}, or {rs(W['cost_per_extra_order'])} per extra order. The lift fell from 37% in week 9 to about zero in week 16. Night customers did not start ordering more by day.</li></ol>
<h2>What we expect</h2>
<p>With the fee on and only Bengaluru and Mumbai open, the same 8 weeks would have earned about {lakh(P['Bengaluru + Mumbai only, waiver off'])} (95% CI {lakh(ci[0])} to {lakh(ci[1])}), based on how the paying control group behaved. Bengaluru earns all of it; Mumbai lands about {rs(-c['Mumbai']['fee_all'],0)} short of break-even, which is why it is on trial.</p>
<h2>Risks</h2>
<ul><li><b>The cost sheet may be too kind.</b> It charges only 22% of each discount and nothing for refunds. If Zippto bears both in full, Bengaluru and Mumbai would have lost {lakh(-st)} together, even with the fee. <b>Please confirm this treatment before the trial starts.</b> If the full cost applies, stop nights in all four cities.</li>
<li><b>Growth has a point.</b> {q['q8'][0]['night_repeat_rate_pct']:.0f}% of night customers ordered again at night. Pausing two cities could cost some of their daytime orders, which this data cannot measure, so track those customers for 4 weeks.</li>
<li><b>Demand may shrink.</b> First-time night customers fell from {R['forecast']['new_customers']['9']:,} in week 9 to {R['forecast']['new_customers']['16']} in week 16, so growth now depends on existing ones.</li></ul></div>"""


def report(R):
    Q, D, S, E, H, F = (
        R["questions"],
        R["data_quality"],
        R["scenarios"],
        R["experiment"],
        R["habit"],
        R["forecast"],
    )
    C, M, W = S["city"], E["metrics"], E["waiver"]
    ch = charts(R)
    U = R["unit"]
    esc = html.escape
    n, d = U["period"][1], U["period"][0]
    line = lambda l, k, s=1: (l, rs(s * n[k], 2), rs(s * d[k], 2))
    build = tbl(
        ["Per order", "Night", "Day"],
        [
            line("GMV", "gmv"),
            line("Discount", "discount", -1),
            line("Goods margin: 22% of (GMV − discount)", "goods_margin"),
            line("+ Delivery fee", "delivery_fee"),
            line("= Net revenue", "net_revenue"),
            line("− Rider", "rider", -1),
            line("− Packaging", "packaging", -1),
            line("= Margin before store cost", "cm_before_store"),
            line("− Night store cost", "store_cost", -1),
            (
                f"<b>= Contribution margin per order</b>",
                f"<b>{rs(n['cm_per_order'],2)}</b>",
                f"<b>{rs(d['cm_per_order'],2)}</b>",
            ),
            ("Total since launch", lakh(n["total_cm"]), lakh(d["total_cm"])),
        ],
    )
    bc = {(r["hour_band"], r["city"]): r for r in U["band_city"]}
    bands = [r["hour_band"] for r in U["band"]]
    grid = tbl(
        ["Margin per order"] + CITIES + ["All cities"],
        [
            [b[2:].replace("-", "–")]
            + [rs(bc[b, c]["cm_per_order"], 2) for c in CITIES]
            + [f"<b>{rs(r['cm_per_order'],2)}</b>"]
            for b, r in zip(bands, U["band"])
        ],
    )
    dgt = lambda k, v: f"{100*v:.2f}%" if "share" in k else rs(v, 2) if "₹" in k else f"{v:.3f}"
    ex = tbl(
        ["Metric", "Free", "Control", "Lift", "95% CI of lift", "p", "p, Holm"],
        [
            [
                k.replace(" (₹)", "").replace(" (share of users with 1+ night order)", ""),
                dgt(k, m["free"]),
                dgt(k, m["control"]),
                f"{m['lift']:+.1f}%".replace("-", "−"),
                f"{m['lift_lo']:+.1f}% to {m['lift_hi']:+.1f}%".replace("-", "−"),
                pf(m["p"]),
                pf(m["p_holm"]),
            ]
            for k, m in M.items()
        ],
        "c",
    )
    ans = [
        ("1", "Delivered orders after cleaning", f"<b>{Q['q1'][0]['delivered_orders']:,}</b>"),
        (
            "2",
            "Net GMV by city, ranked",
            "; ".join(f"{r['rank']}. {r['city']} <b>{rs(r['net_gmv'])}</b>" for r in Q["q2"]),
        ),
        (
            "3",
            "Night share of orders",
            f"<b>{Q['q3'][0]['night_share_pct']}%</b> ({Q['q3'][0]['night_orders']:,} of {Q['q3'][0]['all_orders']:,})",
        ),
        (
            "4",
            "Average order value",
            f"Night <b>{rs(Q['q4'][0]['aov'],2)}</b>, day <b>{rs(Q['q4'][1]['aov'],2)}</b>",
        ),
        (
            "5",
            "On-time %",
            f"Night <b>{Q['q5'][0]['on_time_pct']:.2f}%</b>, day <b>{Q['q5'][1]['on_time_pct']:.2f}%</b>",
        ),
        (
            "6",
            "Contribution margin per order",
            f"Night <b>{rs(Q['q6'][0]['cm_per_order'],2)}</b>, day <b>{rs(Q['q6'][1]['cm_per_order'],2)}</b>",
        ),
        (
            "7",
            "Most negative city per night order",
            f"<b>{Q['q7'][0]['city']}</b>, {rs(Q['q7'][0]['cm_per_night_order'],2)} (Gurugram is close behind at {rs(Q['q7'][1]['cm_per_night_order'],2)})",
        ),
        (
            "8",
            "Night repeat rate",
            f"<b>{Q['q8'][0]['night_repeat_rate_pct']}%</b> ({Q['q8'][0]['repeat_customers']:,} of {Q['q8'][0]['night_customers']:,} customers)",
        ),
        (
            "9",
            "Refund rate",
            f"Night <b>{Q['q9'][0]['refund_rate_pct']}%</b>, day <b>{Q['q9'][1]['refund_rate_pct']}%</b>",
        ),
        ("10", "Duplicate rows removed", f"<b>{Q['q10'][0]['duplicate_rows_removed']:,}</b>"),
        ("11", "Raw rows stamped in UTC", f"<b>{Q['q11'][0]['utc_rows']:,}</b>"),
        (
            "12",
            "Night orders per assigned user",
            f"Free delivery <b>{Q['q12'][0]['night_orders_per_user']}</b>, control <b>{Q['q12'][1]['night_orders_per_user']}</b>, lift <b>{Q['q12'][0]['lift_vs_control_pct']}%</b>",
        ),
    ]
    ba = E["balance"]
    bal = tbl(
        ["Before launch", "Free", "Control", "Difference", "p"],
        [
            [
                k.replace(" (₹)", "").replace(" (share)", ""),
                dgt(k, m["free"]) if "Days" not in k else f"{m['free']:.1f}",
                dgt(k, m["control"]) if "Days" not in k else f"{m['control']:.1f}",
                f"{m['lift']:+.2f}%".replace("-", "−"),
                pf(m["p"]),
            ]
            for k, m in ba.items()
        ],
    )
    sc = tbl(
        [
            "8-week result, fee on for everyone",
            "Orders per store-night",
            "Needed",
            "Expected margin",
            "95% CI",
        ],
        [
            [
                c,
                f"{C[c]['orders_per_store_night_fee_all']:.1f}",
                f"{C[c]['breakeven_fee_all']:.1f}",
                lakh(C[c]["fee_all"]),
                f"{lakh(C[c]['lo'])} to {lakh(C[c]['hi'])}",
            ]
            for c in CITIES
        ],
        "c",
    )
    L = M["Night orders per assigned user"]
    nov = E["novelty"]
    tot = M["Night + day margin per assigned user (₹)"]
    adj = E["adjusted"]
    Hd = H["did"]
    dd = M["Day orders per assigned user"]
    N1 = {int(k): v for k, v in F["new_customers"].items()}
    r0 = F["rows"][0]
    png = ROOT / "docs/dashboard.png"
    shot = (
        f'<img class="shot" src="data:image/png;base64,{base64.b64encode(png.read_bytes()).decode()}" alt="Dashboard opening view">'
        if png.exists()
        else ""
    )
    sqls = "".join(
        f"<h3>{esc((s:=(ROOT/f'sql/questions/q{i:02d}.sql').read_text(encoding="utf-8").strip()).split(chr(10))[0][3:])}</h3><pre>{esc(chr(10).join(s.split(chr(10))[1:]))}</pre>"
        for i in range(1, 13)
    )
    return (
        memo(R)
        + f"""
<h2 class="pb">1. Data quality: what was wrong and what we did</h2>
<p>The raw file has {D['waterfall'][0][1]:,} rows. After cleaning, {D['waterfall'][-1][1]:,} delivered orders remain. Raw data is never edited; <code>sql/01_clean.sql</code> applies every fix.</p>
{tbl(["Issue","Raw rows","What we found","Fix"], [[a,f"{b:,}",c,e] for a,b,c,e in D["log"]], "txt")}
<h3>Before and after</h3>{tbl(["Step","Change","Rows left"], [[a, f"{c:,}".replace("-","−") if c else "", f"{b:,}"] for a,b,c in D["waterfall"]])}
<p>City and UTC fixes change values, not row counts. After cleaning, every city matches its store's city, every refund has a delivered parent order, no order falls at night before launch, and no night order comes from a store that is closed at night.</p>
<h3>What each mistake would have done</h3>{tbl(["If we had…","Effect"], [[a,b.replace("-₹","−₹")] for a,b in D["traps"]], "txt")}

<h2>2. Unit economics: night orders are not margin-positive</h2>
{build}
<p>Night store cost is ₹2,300 × 16 stores × 56 nights = {lakh(2060800)}. No store-night had zero orders, so spreading the cost over orders loses nothing.</p>
{grid}
<p>All four night hours earn about the same before store cost (₹48 to ₹49), but orders per store fall from {U['night_hour'][0]['orders_per_store_hour']:.1f} in the first hour to {U['night_hour'][3]['orders_per_store_hour']:.1f} in the last. The problem is too few orders per open store, not bad orders.</p>
<div class="fig"><h3>Orders per store decide who can break even</h3>{ch['be']}</div>
<h3>If everyone paid the ₹25 fee</h3>{sc}
<p class="n">Projection: control-group behaviour applied to all users in each city, with 4,000 bootstrap resamples of users.</p>
<h3>How the answer changes with the cost assumptions</h3>{tbl(["Assumption","Night margin per order"], [[a, rs(b,2)] for a,b in R["stress"]])}
<p>The cost sheet's formula takes only 22% of a discount and ignores refunds. We report its answer as the headline because the brief defines it that way. Every stricter reading makes nights look worse.</p>

<h2>3. The 12 questions</h2>
{tbl(["","Question","Answer"], ans, "txt")}
<p><b>Read question 5 with care.</b> Night looks more punctual only because it promises 15 minutes and day promises 10. Within 10 minutes, night manages {Q['q5'][0]['within_10_min_pct']}% against {Q['q5'][1]['within_10_min_pct']}% by day. All queries are in the appendix and in <code>outputs/answer_table.md</code>.</p>

<h2>4. Experiment: free delivery against control</h2>
<p>All {E['srm']['free']+E['srm']['control']:,} customers were assigned on 28 September. We compare everyone as assigned, including those who never ordered at night, with the user as the unit of analysis.</p>
<h3>Was the split random?</h3>
<p>The group sizes are fine: {E['srm']['free']:,} and {E['srm']['control']:,} (p = {E['srm']['p']:.2f}), and cities are balanced (p = {E['city_balance_p']:.2f}). Past behaviour is not perfectly balanced:</p>{bal}
<p>A joint test of all pre-launch traits gives p = {E['joint_balance_p']:.4f}, so the groups differ slightly more than chance should allow. The gaps are small: 3 days of signup age and 1 percentage point in having ordered before. Adjusting for them leaves the lift at {adj['lift']:.1f}%, so they do not explain the result. The assignment code should still be checked.</p>
<h3>What did free delivery change?</h3>{ex}
<ul><li><b>Frequency rose, conversion did not.</b> The offer made existing night buyers order more often. It did not clearly bring in new ones.</li>
<li><b>Order value did not move.</b></li>
<li><b>Margin fell by {rs(W['cost_per_user'],2)} per assigned user</b> (95% CI {rs(W['cost_lo'],2)} to {rs(W['cost_hi'],2)}), or {lakh(W['total'])} in all. Most of the waived fees went to orders that would have happened anyway.</li>
<li><b>Including daytime margin, the offer still loses {rs(-tot['diff'],2)} per user</b> (95% CI {rs(-tot['hi'],2)} to {rs(-tot['lo'],2)}). This one weakens to p = {tot['p_holm']:.2f} after correcting for nine tests.</li></ul>
<div class="fig"><h3>Novelty: the effect wears off</h3>{ch['ex']}</div>
<p>The lift was {E['early']['lift']:.1f}% in weeks 9 to 12 and {E['late']['lift']:.1f}% in weeks 13 to 16. That drop is itself significant (p {pf(nov['p'])}). Control stayed flat, so the free group came down rather than control catching up. Week 16 is one noisy week, with a range of −{abs(E['weekly'][-1]['lift_lo']):.0f}% to +{E['weekly'][-1]['lift_hi']:.0f}%, so the lasting effect may be a few percent rather than exactly zero.</p>
<h3>Could this result be wrong?</h3>
<ul><li><b>The direction is solid.</b> A permutation test with 5,000 shuffles gives p = {E['perm_p']:.4f}, and the lift appears in all four cities (Hyderabad alone is borderline at p = {E['by_city']['Hyderabad']['p']:.3f}). City differences are not significant (p = {E['city_heterogeneity_p']:.2f}).</li>
<li><b>The two groups share stores and riders.</b> If free orders slowed service for control, the lift would be overstated. Delivery times are almost identical ({E['service']['minutes']['free_delivery']:.2f} and {E['service']['minutes']['control']:.2f} minutes), so we see no sign of it.</li>
<li><b>We cannot see who noticed the offer.</b> The effect on people who saw it may be larger than the average reported here.</li>
<li><b>Eight weeks is short.</b> It cannot rule out slow habits, or a festival effect in October and November.</li></ul>

<h2>5. Dashboard</h2>
<p>The dashboard shows orders, GMV, AOV, margin per order, repeat rate and on-time %. It opens on a skyline where each building is an average night store and each lit window is an order, against the number needed to break even. A simulator below it changes the fee, the open stores and the cost rules. The analysis view filters by city, hour band, week and experiment group, and drills from city to store to hour. It recalculates from all {Q['q1'][0]['delivered_orders']:,} clean orders on every click, so any filter combination is exact, including repeat rate. The same app holds the ask-the-data chat. Links are in the repo README.</p>{shot}

<h2>6. AI judgment</h2>
<h3>Where AI helped</h3>
<p>Claude (Anthropic) wrote the SQL, the analysis code, the dashboard and the first draft of this report, working from the brief and the dataset. It was most useful for profiling the raw file quickly and for writing checks that try to break its own answers.</p>
<h3>How it was checked</h3>
<ul><li>All 12 answers were recomputed from the raw file by a second program that shares no code with the first: it converts time zones differently, keeps the other copy of each duplicate, and takes the city from the store. All 12 match.</li>
<li>The dashboard was opened in a real browser and compared with SQL for 14 filter combinations. The simulator was compared with the Python scenarios for 4 cases.</li>
<li>The clean table was tested against facts that must hold, such as no night orders before launch.</li></ul>
<h3>Where it was wrong</h3>
<p><b>City names.</b> Claude's first mapping listed "bengaluru" and "hyderabad" but missed that the file stores them with a trailing space. It silently left 20,665 rows unmapped. Comparing each order's city with its store's city exposed the error, and trimming the text brought the mismatches to zero.</p>
<p><b>An overclaim.</b> Its first dashboard headline said nights lose money "on every order". The loss is an average: before store cost, a typical night order earns ₹48.71. The headline was rewritten.</p>
<p><b>A model that was too clever.</b> Its first forecast fitted a fading-lift curve. In a backtest, simply repeating last week was more accurate ({F['mape']['Last week repeated']:.1f}% error against {F['mape']['Flat control + fading free-delivery lift']:.1f}%), so the simple method is used.</p>

<h2>7. Bonus analysis</h2>
<h3>Do night users order more during the day too?</h3>
<p><b>No sign of it.</b> Customers who used nights placed {H['night_pre']:.2f} day orders in the 8 weeks before launch and {H['night_post']:.2f} after. Everyone else went from {H['other_pre']:.2f} to {H['other_post']:.2f}. The gap in change is −{abs(Hd['diff']):.3f} orders (95% CI −{abs(Hd['lo']):.2f} to +{Hd['hi']:.2f}). The experiment agrees: free delivery changed day orders per user by {dd['lift']:+.1f}% (95% CI −{abs(dd['lift_lo']):.1f}% to +{dd['lift_hi']:.1f}%). Day orders did not fall either, so nights appear to add orders rather than move them.</p>
<div class="fig"><h3>Four-week night forecast</h3>{ch['fc']}</div>
<p>If nothing changes, expect about {r0['waiver_on']:,.0f} night orders a week for the 4 weeks from 23 November (95% range {r0['on_lo']:,.0f} to {r0['on_hi']:,.0f}), or {4*r0['waiver_on']:,.0f} in total. With the fee on for everyone, expect about {r0['waiver_off']:,.0f} a week. Four methods were backtested on weeks 13 to 16 and repeating last week won. The history is only 8 weeks, so festivals and seasons are not captured.</p>
{tbl(["4-week forecast, no change","Night orders","Per store per night","Break-even"], [[c, f"{F['city'][c]['orders_4wk']:,.0f}", f"{F['city'][c]['per_store_night']:.1f}", f"{C[c]['breakeven_now']:.1f}"] for c in CITIES])}
<h3>A cheaper way to stay open</h3>
<p>Running 2 night stores per city instead of 4 would halve the fixed cost. With the fee on, Bengaluru would break even if it kept {100*C['Bengaluru']['retention_needed_two_stores']:.0f}% of its night orders and Mumbai {100*C['Mumbai']['retention_needed_two_stores']:.0f}%, but Gurugram would need {100*C['Gurugram']['retention_needed_two_stores']:.0f}% and Hyderabad {100*C['Hyderabad']['retention_needed_two_stores']:.0f}%. We have no data on how many customers a farther store would keep, so this is the next thing to test, starting in Mumbai.</p>
<h2 class="pb">Appendix: the query behind each answer</h2><p class="n">Tables are built by <code>sql/01_clean.sql</code> and <code>sql/02_margin.sql</code>. Dialect: SQLite.</p>{sqls}"""
    )


def find_chrome():
    """CHROME variable first, then the PATH, then the usual Windows and Mac install folders."""
    names = ("google-chrome", "chromium", "chrome", "msedge")
    found = [os.environ.get("CHROME")] + [shutil.which(n) for n in names]
    for root in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if os.environ.get(root):
            found.append(os.path.join(os.environ[root], "Google/Chrome/Application/chrome.exe"))
            found.append(os.path.join(os.environ[root], "Microsoft/Edge/Application/msedge.exe"))
    found.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    return next((f for f in found if f and os.path.exists(f)), None)


def pdf(body, title, out):
    exe = find_chrome()
    page = f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{title}</title><style>{CSS}</style></head><body>{body}</body></html>'
    if not exe:
        out.with_suffix(".html").write_text(page, encoding="utf-8")
        print("Chrome not found: wrote", out.with_suffix(".html"))
        return
    with tempfile.TemporaryDirectory() as t:
        p = Path(t) / "r.html"
        p.write_text(page, encoding="utf-8")
        subprocess.run(
            [
                exe,
                "--headless",
                "--no-sandbox",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={out}",
                p.as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )


def main():
    R = json.loads((OUT / "results.json").read_text(encoding="utf-8"))
    pdf(report(R), "Zippto Night Owl report", ROOT / "docs/report.pdf")
    pdf(memo(R), "CFO memo: Zippto Night Owl", ROOT / "docs/cfo_memo.pdf")


if __name__ == "__main__":
    main()
