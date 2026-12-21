"""How the Ask-the-data page looks: turns a query result into a headline and a bar chart, as plain HTML."""

from html import escape

EXAMPLES = [
    "Which city loses the most per night order?",
    "Weekly lift of the experiment",
    "Repeat rate night vs day",
    "Orders by hour at night in Mumbai",
]
# column -> (name in a sentence, kind of number)
METRICS = {
    "repeat_rate_pct": ("repeat rate", "pct"),
    "lift_pct": ("lift from free delivery", "lift"),
    "refund_rate_pct": ("refund rate", "pct"),
    "on_time_pct": ("on-time rate", "pct"),
    "avg_delivery_minutes": ("average delivery time", "min"),
    "total_margin": ("total margin", "rs0"),
    "margin_per_order": ("margin per order", "rs"),
    "aov": ("average order value", "rs"),
    "net_gmv": ("net GMV", "rs0"),
    "gmv": ("GMV", "rs0"),
    "discount_per_order": ("discount per order", "rs"),
    "customers": ("customers", "int"),
    "forecast_night_orders": ("night orders", "int"),
    "cancelled_orders": ("cancelled orders", "int"),
    "duplicate_rows": ("duplicate rows", "int"),
    "test_orders": ("test orders", "int"),
    "largest_order": ("largest single order", "rs"),
    "smallest_order": ("smallest single order", "rs"),
    "orders_per_customer": ("orders per customer", "num"),
    "orders_per_night": ("average orders per night", "num"),
    "orders_per_day": ("average orders per day", "num"),
    "orders_per_week": ("average orders per week", "num"),
    "gmv_per_night": ("average GMV per night", "rs0"),
    "gmv_per_day": ("average GMV per day", "rs0"),
    "gmv_per_week": ("average GMV per week", "rs0"),
    "net_gmv_per_night": ("average net GMV per night", "rs0"),
    "net_gmv_per_day": ("average net GMV per day", "rs0"),
    "net_gmv_per_week": ("average net GMV per week", "rs0"),
    "margin_per_night": ("average margin per night", "rs0"),
    "margin_per_day": ("average margin per day", "rs0"),
    "margin_per_week": ("average margin per week", "rs0"),
    "refund_count": ("refunded orders", "int"),
    "refunded_gmv": ("refunded GMV", "rs0"),
    "late_orders": ("late orders", "int"),
    "late_pct": ("late rate", "pct"),
    "total_discount": ("total discount", "rs0"),
    "delivery_fee_per_order": ("delivery fee per order", "rs"),
    "night_share_pct": ("night share of orders", "pct"),
    "orders": ("orders", "int"),
}
NAMES = {"free_delivery": "Free delivery", "control": "Control"}

CSS = """<style>
@import url('https://fonts.googleapis.com/css2?family=Schibsted+Grotesk:wght@400;500;600;700;800&display=swap');
.block-container{padding-top:3.4rem;padding-bottom:3rem}
.stTabs [role=tab] p,.st-key-ask p,.st-key-ask button p,.st-key-ask textarea,.zo,.zo *{font-family:"Schibsted Grotesk",Inter,sans-serif}
.stTabs [role=tab] p{font-size:16px;font-weight:600}
.st-key-ask{max-width:1080px;margin:0 auto}
.st-key-ask .stButton button{border-radius:6px;border:1px solid #b9cccc;height:64px;color:#0c2a33;background:#fff}
.st-key-ask .stButton button:hover{background:#ffd27a;border-color:#ffd27a;color:#0c2a33}
.zo{color:#0c2a33;line-height:1.5}
.st-key-ask{padding-top:14px}
.zo-hero{background:#0c2a33;color:#eaf3f2;padding:34px clamp(18px,4vw,56px) 0;overflow:hidden}
.zo-hero .in{max-width:1080px;margin:0 auto;display:flex;gap:32px;justify-content:space-between;align-items:flex-end}
.zo-hero .t{font-size:clamp(30px,4.2vw,48px);line-height:1.06;font-weight:800;letter-spacing:-.025em;padding-bottom:10px}
.zo-hero .s{color:#c3d6d7;font-size:17px;max-width:56ch;padding-bottom:30px}
.zo-hero svg{flex:0 0 300px;width:300px;height:170px;display:block}
.zo-card{border-top:2px solid #0c2a33;padding:14px 0 4px;margin-top:18px}
.zo-q{color:#526a71;font-size:15px}
.zo-h{font-size:clamp(23px,2.8vw,32px);line-height:1.18;text-wrap:balance;font-weight:700;letter-spacing:-.02em;margin:2px 0 14px}
.zo-r{display:grid;grid-template-columns:minmax(84px,150px) minmax(0,1fr) minmax(84px,max-content);gap:14px;align-items:center;font-size:15px;margin:7px 0}
.zo-b{position:relative;height:22px}.zo-b i{position:absolute;top:0;height:22px;border-radius:3px}
.zo-b u{position:absolute;top:-4px;bottom:-4px;border-left:1px solid #87969a}
.zo-v{text-align:right;font-weight:600}.zo-v.n{color:#bf3d1d}
.zo-n{color:#526a71;font-size:14px;margin-top:12px}
@media(max-width:720px){.zo-hero svg{display:none}}
</style>"""


def lit_windows():
    """A small shop with an owl on the roof, matching the dashboard's skyline."""
    lit = {0, 1, 2, 4, 5, 7, 8, 9, 11, 12, 13, 15, 16, 18, 19, 20}
    win = "".join(
        f'<rect x="{88 + (k % 7) * 26}" y="{70 + (k // 7) * 24}" width="19" height="17" rx="1.5" fill="{"#ffd27a" if k in lit else "#24505c"}"/>'
        for k in range(21)
    )
    awning = "".join(
        f'<path d="M{78 + k * 24.5} 144h24.5v7a12.25 12.25 0 0 1 -24.5 0z" fill="{"#eaf3f2" if k % 2 else "#e2603f"}"/>'
        for k in range(8)
    )
    owl = (
        '<path d="M140 28l6 10q14-8 28 0l6-10q8 20 4 30q-4 0-10 0h-28q-6 0-10 0q-4-10 4-30z" fill="#a9784c"/>'
        '<circle cx="152" cy="44" r="8" fill="#fff"/><circle cx="168" cy="44" r="8" fill="#fff"/>'
        '<circle cx="153" cy="44" r="3.6" fill="#0c2a33"/><circle cx="167" cy="44" r="3.6" fill="#0c2a33"/>'
        '<path d="M156.500 50h7l-3.500 6.500z" fill="#f2a600"/>'
    )
    moon = (
        '<circle cx="268" cy="34" r="17" fill="#f3ead2"/><circle cx="261" cy="29" r="14.500" fill="#0c2a33"/>'
    )
    stars = '<circle cx="40" cy="30" r="2" fill="#9fc0c4"/><circle cx="96" cy="14" r="1.300" fill="#9fc0c4"/><circle cx="216" cy="18" r="2" fill="#9fc0c4"/>'
    return (
        f'<svg viewBox="0 0 300 170" aria-hidden="true">{moon}{stars}<rect x="78" y="60" width="196" height="110" fill="#0a1f26"/>'
        f'<rect x="73" y="56" width="206" height="6" fill="#3b6974"/>{owl}{win}{awning}</svg>'
    )


def hero():
    return (
        '<div class="zo zo-hero"><div class="in"><div><div class="t" role="heading" aria-level="1">Ask the data</div>'
        '<div class="s">Type a question in plain English. The answer comes from 316,981 clean orders, and the SQL behind it is one click away.</div></div>'
        f"{lit_windows()}</div></div>"
    )


def rupees(v, d=0):
    whole, _, frac = f"{abs(v):.{d}f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ("−" if v < 0 else "") + "₹" + ",".join(groups + [tail]) + ("." + frac if frac else "")


def fmt(v, kind):
    if kind == "rs":
        return rupees(v, 2)
    if kind == "rs0":
        return rupees(v)
    if kind == "min":
        return f"{v:.1f} min"
    if kind == "num":
        return rupees(v, 2).replace("₹", "")
    if kind == "int":
        return rupees(v).replace("₹", "")
    v = round(float(v), 2) + 0.0  # turns -0.0 into 0.0
    sign = "−" if v < 0 else "+" if kind == "lift" and v > 0 else ""
    return f"{sign}{abs(v):.2f}%"


def label(col, v):
    if col == "week":
        return f"Week {int(v)}"
    if col == "hour":
        return f"{int(v):02d}:00"
    return NAMES.get(v, str(v))


def read(table):
    """Return (metric column, breakdown columns), or None when the result has a shape we do not know."""
    metric = next((c for c in table.columns if c in METRICS), None)
    if metric is None or table.empty or table[metric].isna().any():
        return None
    at = list(table.columns).index(metric)
    return metric, [c for c in table.columns[:at] if not c.endswith("_per_user") and c != "starts"]


def headline(table):
    metric, dims = read(table)
    name, kind = METRICS[metric]
    val = lambda row: fmt(row[metric], kind)
    first, last = table.iloc[0], table.iloc[-1]
    if metric == "forecast_night_orders":
        return f"Expect about {val(first)} night orders " + (
            "in the week from 23 November" if len(table) == 1 else "a week"
        )
    if not dims:
        return f"{name[0].upper() + name[1:]}: {val(first)}"
    who = lambda row: ", ".join(label(c, row[c]) for c in dims)
    if len(table) == 1:
        return f"{who(first)}: {val(first)} {name}"
    if dims == ["week"] and table.week.is_monotonic_increasing:
        return f"{name[0].upper() + name[1:]} went from {val(first)} in week {int(first.week)} to {val(last)} in week {int(last.week)}"
    if len(table) == 2:
        return f"{name[0].upper() + name[1:]}: {val(first)} for {who(first)}, {val(last)} for {who(last)}"
    top = table.loc[table[metric].idxmax()] if dims == ["hour"] else first
    rank = "highest" if top[metric] == table[metric].max() else "lowest"
    if metric in ("largest_order", "smallest_order"):
        return f"{who(top)} has the {name}: {val(top)}"
    if kind == "int":
        return f"{who(top)} has the {'most' if rank == 'highest' else 'fewest'} {name}: {val(top)}"
    return f"{who(top)} has the {rank} {name}: {val(top)}"


def bars(table):
    metric, dims = read(table)
    if not dims or len(table) < 2:
        return ""
    kind = METRICS[metric][1]
    lo, hi = min(0, table[metric].min()), max(0, table[metric].max())
    span = (hi - lo) or 1
    pos = lambda v: 100 * (v - lo) / span
    out = []
    for _, row in table.iterrows():
        v = row[metric]
        left, width = pos(min(v, 0)), max(0.4, abs(v) / span * 100)
        who = escape(", ".join(label(c, row[c]) for c in dims))
        out.append(
            f'<div class="zo-r"><span>{who}</span><span class="zo-b"><i style="left:{left:.2f}%;width:{width:.2f}%;background:{"#f47230" if v < 0 else "#257de0"}"></i>'
            f'<u style="left:{pos(0):.2f}%"></u></span><span class="zo-v{" n" if v < 0 else ""}">{fmt(v, kind)}</span></div>'
        )
    return "".join(out)


def card(question, result):
    """The visible answer. Returns HTML and whether the chart already covers the table."""
    table, note = result["table"], escape(result["note"])
    ask = f'<div class="zo-q">{escape(question)}</div>'
    title, _, more = note.partition(". ")  # a refusal leads with its reason
    if table is None:
        return (
            f'<div class="zo zo-card">{ask}<div class="zo-h">{title.rstrip(".")}</div><div class="zo-n">{more}</div></div>',
            True,
        )
    if table.empty:
        return (
            f'<div class="zo zo-card">{ask}<div class="zo-h">No orders match that question</div><div class="zo-n">{note}</div></div>',
            True,
        )
    if read(table) is None:
        return f'<div class="zo zo-card">{ask}<div class="zo-n">{note}</div></div>', False
    return (
        f'<div class="zo zo-card">{ask}<div class="zo-h">{escape(headline(table))}</div>{bars(table)}<div class="zo-n">{note}</div></div>',
        True,
    )
