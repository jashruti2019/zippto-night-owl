"""Ask-the-data: turns a plain-English question into SQL over the clean orders table.

Two modes. Without an API key, a small grammar (metric x breakdown x filters) writes the SQL.
If a word in the question cannot be used, it says so instead of ignoring the word and answering something else.
With LLM_API_KEY, LLM_BASE_URL and LLM_MODEL set (any OpenAI-compatible endpoint), a model writes the SQL. Either way the
database itself is locked to reads, and the SQL is always shown next to the answer."""

import json, re, sqlite3, time, urllib.request
from pathlib import Path
import pandas as pd

SCHEMA = """Table orders: one row per clean, delivered order.
order_id, customer_id, store_id, city ('Bengaluru','Mumbai','Gurugram','Hyderabad'), created_ist, order_date, week (1-16), hour (0-23, IST),
hour_band ('Night 00-04','Morning 06-12','Afternoon 12-17','Evening 17-22','Late 22-24'), is_night (0/1), since_launch (0/1, launch = week 9),
experiment_group ('free_delivery','control'), gmv, discount, delivery_fee, refund_gmv, promised_minutes, delivered_minutes, on_time (0/1),
contribution_margin (per order, after rider, packaging and night store cost).
Table users: customer_id, city, experiment_group, one row per ASSIGNED user including those who never ordered at night.
Table forecast: week (17-20), starts, waiver_on (night orders if nothing changes), on_lo and on_hi (95% range), waiver_off, off_lo, off_hi.
Table cleaning: step, rows_after, change. Counts of raw rows removed in cleaning."""

AVG = r"\b(average|avg|mean|typical)\b"
METRICS = [  # (pattern, column name, SQL); the first match wins
    (r"repeat( rate| customers?)?|c[ao]me back|return(ing)? customers?", "repeat_rate_pct", None),
    (
        r"\blift\b|\bexperiment\b|per assigned user|per user|a/?b test|(did|does|has|is) free.?delivery (work|help|increase|raise|boost)\w*( night)?( orders)?",
        "experiment",
        None,
    ),
    (
        r"(orders|order count) (per|for each|by each) customers?",
        "orders_per_customer",
        "ROUND(1.0*COUNT(*)/COUNT(DISTINCT customer_id),2)",
    ),
    (r"(how many|number of|count of) refund(s|ed orders)", "refund_count", "SUM(refund_gmv>0)"),
    (
        r"total refunds?|how much (was|is|did we|have we) refund(ed)?|refunded (gmv|amount|value)|refund amount",
        "refunded_gmv",
        "ROUND(SUM(refund_gmv),2)",
    ),
    (r"refunds?( rate| percentage| %)?", "refund_rate_pct", "ROUND(100.0*SUM(refund_gmv)/SUM(gmv),2)"),
    (r"on.?time( rate| percentage| ?%)?|sla", "on_time_pct", "ROUND(100.0*AVG(on_time),2)"),
    (r"late (rate|percentage|%)", "late_pct", "ROUND(100.0*(1-AVG(on_time)),2)"),
    (r"\b(late|delayed)\b(?!.?night)", "late_orders", "SUM(1-on_time)"),
    (
        r"deliver(y|ed)? (time|minutes|speed)s?|how fast|how long|minutes",
        "avg_delivery_minutes",
        "ROUND(AVG(delivered_minutes),2)",
    ),
    (r"delivery fees?", "delivery_fee_per_order", "ROUND(AVG(delivery_fee),2)"),
    (
        r"total discounts?( given)?|discount given|how much discount",
        "total_discount",
        "ROUND(SUM(discount),2)",
    ),
    (r"discounts?", "discount_per_order", "ROUND(AVG(discount),2)"),
    (
        r"(total|overall) (contribution )?(margin|profit|loss)|how much (money )?.*\b(lose|losing|lost|burn\w*)\b",
        "total_margin",
        "ROUND(SUM(contribution_margin),0)",
    ),
    (
        r"(contribution )?margins?|profit\w*|loss(es)?\b|losing( money)?|\bloses?\b( money)?|(mak|earn)(e|ing) money",
        "margin_per_order",
        "ROUND(AVG(contribution_margin),2)",
    ),
    (r"\b(max|maximum) (single )?(order( value)?|basket)", "largest_order", "MAX(gmv)"),
    (r"\b(min|minimum) (single )?(order( value)?|basket)", "smallest_order", "MIN(gmv)"),
    (
        r"\baov\b|average order(?!s)( value)?|(basket|order) (value|size)|sales per order|"
        + AVG
        + r" (sales?|revenue|gmv)(?! per (day|night|week))",
        "aov",
        "ROUND(AVG(gmv),2)",
    ),
    (r"net (gmv|sales|revenue)", "net_gmv", "ROUND(SUM(gmv-refund_gmv),2)"),
    (r"\bgmv\b|\bsales?\b|\brevenue\b", "gmv", "ROUND(SUM(gmv),2)"),
    (
        r"(share|percent(age)?|%|proportion) of (the )?(all )?orders|(share|percent(age)?|proportion) of night orders|night( order)? (share|percent(age)?)",
        "night_share_pct",
        "ROUND(100.0*AVG(is_night),2)",
    ),
    (r"customers?|(how many|number of) (people|users)", "customers", "COUNT(DISTINCT customer_id)"),
    (r"orders?|deliveries|demand|volume|busy|busiest|quietest|ordered", "orders", "COUNT(*)"),
]
BY = r"(by|per|each|which|what|across|every|for each|(best|worst|busiest|quietest|top|bottom|most profitable|least profitable)( \d+)?) "
DIMS = [
    (BY + r"(city|cities)\b|\bcities\b|\bcity.?wise\b", "city"),
    (BY + r"stores?\b", "store_id"),
    (BY + r"(hour.?bands?|times? of day)\b", "hour_band"),
    (BY + r"hours?\b|\bhourly\b", "hour"),
    (BY + r"weeks?\b(?! \d)|\bweekly\b|over time|\btrend\b", "week"),
    (
        BY
        + r"(experiment )?(groups?|arms?)\b|free.?delivery (vs\.?|versus|and|or|compared (to|with)) control|control (vs\.?|versus|and|or) free.?delivery",
        "experiment_group",
    ),
    (
        r"\bnights? (vs\.?|versus|and|or|compared (to|with)) days?\b|\bdays? (vs\.?|versus|and|or|compared (to|with)) nights?\b",
        "CASE is_night WHEN 1 THEN 'Night' ELSE 'Day' END",
    ),
]
CITY = {
    "Bengaluru": r"\b(bengaluru|bangalore|blr)\b",
    "Mumbai": r"\b(mumbai|bombay)\b",
    "Gurugram": r"\b(gurugram|gurgaon)\b",
    "Hyderabad": r"\b(hyderabad|hyd)\b",
}
MONTHS = {
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
}
DAYS = {d: i for i, d in enumerate("sunday monday tuesday wednesday thursday friday saturday".split())}
# Words that carry no meaning of their own. Anything left over that is not here stops the answer.
FILLER = set(
    """a an the of in at on for to from is are was were be been do does did has have had we our us i me my you it its this that these those there
    show give tell find get list compare please what whats what's which who when how many much number count total overall all average avg mean typical value rate
    order orders ordered delivery deliveries delivered placed made make got get per by each every across and vs versus or with than
    most highest lowest best worst least fewest more less biggest largest smallest top bottom busiest quietest profitable loses lose losing lost money
    city cities store stores hour hours week weeks since launch only during between night nights day days daytime midnight zippto data rupees rs inr""".split()
)
HELP = "I can answer about orders, GMV, order value, margin, repeat rate, refunds, discounts, late or on-time orders, delivery minutes, customers and the experiment, by city, store, hour, week or group."


def clock(hour, half):
    """'2', 'am' -> 2. None when the hour is not on a clock."""
    return int(hour) % 12 + (12 if half == "pm" else 0) if 1 <= int(hour) <= 12 else None


def beyond_orders(t):
    """Questions the orders table can't answer but the project can: the forecast, and rows removed in cleaning."""
    if re.search(r"\b(yesterday|today|tomorrow|tonight|this (week|month|year)|right now)\b", t):
        return (
            None,
            "The data ends on 22 November 2026. It has no live orders, so try “sales last week” or “orders in October”.",
        )
    if re.search(r"forecast|predict|next (few |4 |four )?(weeks?|months?)|\bwill\b", t):
        if any(re.search(p, t) for p in CITY.values()) or re.search(
            r"\bcit(y|ies)\b|margin|profit|gmv|sales|revenue|\bday\b", t
        ):
            return (
                None,
                "The forecast covers night orders for all cities together. Ask “forecast night orders”. Section 7 of the report splits it by city.",
            )
        one = " WHERE week=17" if re.search(r"next week\b", t) else ""
        return (
            f"SELECT week, starts, waiver_on AS forecast_night_orders, on_lo AS low_95, on_hi AS high_95\nFROM forecast{one} ORDER BY week",
            "night orders only, if nothing changes; 95% range 3,385 to 3,691 a week; weeks start 23 November 2026",
        )
    removed = {
        r"cancel+ed|cancellations?": ("Remove cancelled orders", "cancelled_orders"),
        r"duplicates?": ("Remove duplicates", "duplicate_rows"),
        r"test orders?": ("Remove test orders", "test_orders"),
    }
    for pattern, (step, name) in removed.items():
        if re.search(pattern, t):
            rest = [
                w
                for w in re.findall(r"[a-z0-9']+|%", re.sub(pattern, " ", t))
                if w
                not in FILLER
                - {"by", "per", "night", "nights", "day", "city", "week", "hour", "store", "since", "launch"}
            ]
            if set(rest) - {"rows", "removed", "cleaning", "remove"}:
                return (
                    None,
                    "I only have the overall count of rows removed in cleaning. Try “how many cancelled orders”, without a split.",
                )
            return (
                f"SELECT -change AS {name}\nFROM cleaning WHERE step='{step}'",
                "all 16 weeks; removed in cleaning, so not part of any other answer",
            )
    return None


def rules_sql(q):
    """Return (sql, note), or (None, reason). Every meaningful word must be used, or the question is turned down."""
    t = " " + re.sub(r"[?!,;:“”\"]", " ", q.lower().replace("’", "'")).strip() + " "
    special = beyond_orders(t)
    if special:
        return special
    left = t  # what has not been understood yet

    def take(pattern):
        nonlocal left
        m = re.search(pattern, t)
        if m:
            left = re.sub(pattern, " ", left)
        return m

    where, notes = [], []

    # --- when
    m = take(r"\bweeks? (\d+)(?:\s*(?:-|to|–|and)\s*(?:week )?(\d+))?")
    if m:
        a, b = sorted((int(m[1]), int(m[2] or m[1])))
        if a < 1 or b > 16:
            return None, "The data covers weeks 1 to 16. Nights launched in week 9."
        where.append(f"week BETWEEN {a} AND {b}")
        notes.append(f"weeks {a} to {b}" if a != b else f"week {a}")
    elif take(r"\b(last|latest|final|most recent) week\b"):
        where.append("week=16")
        notes.append("week 16, the last in the data")
    elif take(r"\b(before|pre.?) ?launch\b"):
        where.append("since_launch=0")
        notes.append("before launch, weeks 1 to 8")
    elif take(r"\b(all (the )?(16 )?weeks|all time|whole period|entire period)\b"):
        notes.append("all 16 weeks")
    elif not re.search(r"\b(" + "|".join(MONTHS) + r")\b", t):
        where.append("since_launch=1")
        notes.append("since launch, weeks 9 to 16")
    months = sorted({MONTHS[w] for w in re.findall(r"[a-z]+", t) if w in MONTHS})
    if months:
        take(r"\b(" + "|".join(MONTHS) + r")\b")
        where.append(f"CAST(substr(order_date,6,2) AS INT) IN ({','.join(map(str, months))})")
        notes.append("in " + ", ".join(["August", "September", "October", "November"][k - 8] for k in months))
    days = sorted({DAYS[w] for w in re.findall(r"[a-z]+?day(?=s?\b)", t) if w in DAYS})
    if take(r"\bweekends?\b"):
        days = [0, 6]
    elif take(r"\bweekdays?\b"):
        days = [1, 2, 3, 4, 5]
    if days:
        take(r"\b(" + "|".join(DAYS) + r")s?\b")
        where.append(f"CAST(strftime('%w',order_date) AS INT) IN ({','.join(map(str, days))})")
        notes.append("on " + ", ".join(list(DAYS)[k].capitalize() for k in days))
    m = take(r"\b(?:between|from) (\d{1,2}) ?(am|pm) (?:and|to|till|until) (\d{1,2}) ?(am|pm)\b")
    if m:
        a, b = clock(m[1], m[2]), clock(m[3], m[4])
        if a is None or b is None or a >= (b or 24):
            return None, "Give the hours in order within one day, such as “between 1 am and 3 am”."
        where.append(f"hour BETWEEN {a} AND {(b or 24) - 1}")
        notes.append(f"{a:02d}:00 to {b:02d}:00")
    else:
        m = take(r"\b(\d{1,2}) ?(am|pm)\b")
        if m:
            h = clock(m[1], m[2])
            if h is None or len(re.findall(r"\d{1,2} ?(?:am|pm)\b", t)) > 1:
                return (
                    None,
                    "Ask about one hour, such as “orders at 2 am”, or a range, such as “between 1 am and 3 am”.",
                )
            where.append(f"hour={h}")
            notes.append(f"{h:02d}:00 to {(h + 1) % 24:02d}:00")

    # --- what
    unit = None
    if re.search(AVG, t):
        unit = take(r"\b(?:per|a|each) (day|night|week)\b(?! orders?)")
    else:
        unit = take(r"\b(?:per|a|each) (day|night)\b(?! orders?)")
    superlative = re.search(
        r"\b(best|worst|most|least|highest|lowest|busiest|quietest|top|bottom|fewest|biggest|smallest|largest)\b",
        t,
    )
    hit = next(((p, l, s) for p, l, s in METRICS if re.search(p, t)), None)
    if not any(re.search(p, t) for p, _ in DIMS):  # "highest order value" on its own means one single order
        m = re.search(r"\b(highest|biggest|largest|lowest|smallest) (single )?(orders?( value)?|basket)\b", t)
        if m:
            top = m[1] in ("highest", "biggest", "largest")
            hit = (
                re.escape(m[0]),
                "largest_order" if top else "smallest_order",
                "MAX(gmv)" if top else "MIN(gmv)",
            )
            superlative = None
    if hit is None and re.search(r"\b(best|worst)\b", t):
        hit = next(x for x in METRICS if x[1] == "margin_per_order")
    if hit is None:
        return None, HELP
    pattern, label, expr = hit
    take(pattern)
    if unit:
        per = {
            "orders": "COUNT(*)",
            "gmv": "SUM(gmv)",
            "net_gmv": "SUM(gmv-refund_gmv)",
            "margin_per_order": "SUM(contribution_margin)",
            "total_margin": "SUM(contribution_margin)",
        }
        if label not in per:
            return (
                None,
                f"I can't work out {label.replace('_', ' ')} per {unit[1]}. Try orders, GMV or margin per {unit[1]}.",
            )
        column = "week" if unit[1] == "week" else "order_date"
        name = "margin" if "margin" in label else label
        expr, label = f"ROUND(1.0*{per[label]}/COUNT(DISTINCT {column}),2)", f"{name}_per_{unit[1]}"
        if unit[1] == "night":
            where.append("is_night=1")
            notes.append("night only")
    elif label == "orders" and re.search(AVG, t):
        return None, "Average orders per what? Try “average orders per night”, “per week” or “per customer”."

    # --- split by
    dims = [d for p, d in DIMS if take(p)]
    if len(dims) > 2:
        return None, "I can split by two things at most, such as “AOV by city night vs day”."
    both = any("is_night" in d for d in dims)
    skip = (
        take(r"\b(except|excluding|without|other than|outside|not in|apart from|but not)\b")
        if any(re.search(p, t) for p in CITY.values())
        else None
    )
    cities = [c for c, p in CITY.items() if take(p)]
    if cities:
        if (
            skip
            and re.search(r"[a-z]", t[: skip.start()])
            and any(re.search(p, t[: skip.start()]) for p in CITY.values())
        ):
            return None, "Name either the cities to keep or the cities to leave out, not both."
        where.append(f"city {'NOT ' if skip else ''}IN (" + ",".join(f"'{c}'" for c in cities) + ")")
        notes.append(("all cities except " if skip else "") + ", ".join(cities))
        if len(cities) > 1 and not skip and "city" not in dims:
            dims.insert(0, "city")
    if not both and label != "night_share_pct" and not (unit and unit[1] == "night"):
        rest = re.sub(r"\b(?:per|a|each) day\b", " ", t)
        if re.search(r"\bnights?\b|midnight|late.?night", rest):
            take(r"\blate.?night\b")
            where.append("is_night=1")
            notes.append("night only")
        elif re.search(r"\bday(time|s)?\b", rest):
            where.append("is_night=0")
            notes.append("day only")
    if "experiment_group" not in dims and label != "experiment":
        if take(r"\bcontrol( group)?\b"):
            where.append("experiment_group='control'")
            notes.append("control group")
        elif take(r"\bfree.?delivery( group)?\b"):
            where.append("experiment_group='free_delivery'")
            notes.append("free-delivery group")
    elif label == "experiment":
        take(r"\b(free.?delivery|control)( group)?\b|\bfree\b")
    m = take(r"\b(?:top|bottom|best|worst) (\d+)\b")
    limit = f" LIMIT {int(m[1])}" if m and dims else ""

    unknown = [w for w in re.findall(r"[a-z0-9']+|%", left) if w not in FILLER]
    if unknown:
        words = ", ".join(f"“{w}”" for w in dict.fromkeys(unknown))
        return None, f"I don't know how to use {words}, so I'd rather not guess. " + HELP

    if superlative and not dims:
        return None, "Highest or lowest across what? Add a split, such as “by city”, “by store” or “by hour”."
    scope = "; ".join(dict.fromkeys(notes))
    if label == "experiment":
        return experiment_sql(dims, where, scope)

    names = {d: ("period" if d.startswith("CASE") else d) for d in dims}
    sel = "".join(f"{d} AS {names[d]}, " if d.startswith("CASE") else f"{d}, " for d in dims)
    grp = ",".join(names[d] for d in dims)
    w_sql = (" WHERE " + " AND ".join(dict.fromkeys(where))) if where else ""
    high_is_bad = label in (
        "refund_rate_pct",
        "refunded_gmv",
        "refund_count",
        "late_orders",
        "late_pct",
        "avg_delivery_minutes",
    )
    desc = not re.search(r"\b(lowest|least|smallest|fewest|bottom|quietest|losing|loses?|lost)\b", t)
    if re.search(r"\bworst\b", t):
        desc = high_is_bad
    elif re.search(r"\bbest\b", t):
        desc = not high_is_bad
    in_order = any(d in ("week", "hour") for d in dims) and not superlative
    order = (
        ""
        if not dims
        else f" ORDER BY {grp}" if in_order else f" ORDER BY {label} {'DESC' if desc else 'ASC'}"
    )
    group = f" GROUP BY {grp}" if grp else ""
    if label == "repeat_rate_pct":
        inner = f"SELECT {sel}customer_id, COUNT(*) AS n FROM orders{w_sql} GROUP BY {grp + ',' if grp else ''}customer_id"
        head = f"SELECT {grp + ', ' if grp else ''}ROUND(100.0*SUM(n>=2)/COUNT(*),2) AS repeat_rate_pct, COUNT(*) AS customers"
        return f"{head}\nFROM ({inner}){group}{order}{limit}", scope
    extra = "" if label == "orders" else ", COUNT(*) AS orders"
    return f"SELECT {sel}{expr} AS {label}{extra}\nFROM orders{w_sql}{group}{order}{limit}", scope


def experiment_sql(dims, where, scope):
    """Night orders per ASSIGNED user in each group, and the lift; overall, by week or by city."""
    if (
        any(d not in ("week", "city") for d in dims if d != "experiment_group")
        or len(set(dims) - {"experiment_group"}) > 1
    ):
        return None, "I can show the experiment overall, by week or by city."
    if "since_launch=0" in where:
        return None, "The experiment started at launch, in week 9."
    dim = next((d for d in dims if d != "experiment_group"), None)
    city = next((w for w in where if w.startswith("city")), None)
    orders = " AND ".join(dict.fromkeys([w for w in where if w != "is_night=1"] + ["is_night=1"]))
    by = f"{dim}, " if dim else ""
    by_user = "city, " if dim == "city" else ""
    keys = "experiment_group, city" if dim == "city" else "experiment_group"
    return (
        f"WITH u AS (SELECT {by_user}experiment_group, COUNT(*) users FROM users{' WHERE ' + city if city else ''} GROUP BY {by_user}experiment_group),\n"
        f"     o AS (SELECT {by}experiment_group, COUNT(*) night_orders FROM orders WHERE {orders} GROUP BY {by}experiment_group),\n"
        f"     r AS (SELECT {by}experiment_group, 1.0*night_orders/users per_user FROM o JOIN u USING({keys}))\n"
        f"SELECT {f'f.{dim}, ' if dim else ''}ROUND(f.per_user,4) AS free_delivery_per_user, ROUND(c.per_user,4) AS control_per_user, "
        f"ROUND(100*(f.per_user/c.per_user-1),2) AS lift_pct\n"
        f"FROM r f JOIN r c ON f.experiment_group='free_delivery' AND c.experiment_group='control'{f' AND f.{dim}=c.{dim}' if dim else ''}"
        f"{f' ORDER BY f.{dim}' if dim == 'week' else ' ORDER BY lift_pct DESC' if dim else ''}",
        "night orders per assigned user; " + scope.replace("night only; ", "").replace("; night only", ""),
    )


def connect(csv_path, users_path, outputs=None):
    con = sqlite3.connect(":memory:", check_same_thread=False)
    pd.read_csv(csv_path).to_sql("orders", con, index=False)
    pd.read_csv(users_path).to_sql("users", con, index=False)
    outputs = Path(outputs or Path(__file__).parent / "outputs")
    pd.read_csv(outputs / "forecast_4_weeks.csv").to_sql("forecast", con, index=False)
    pd.read_csv(outputs / "cleaning_waterfall.csv").to_sql("cleaning", con, index=False)
    con.execute("CREATE INDEX i1 ON orders(since_launch,is_night)")
    con.commit()
    lock(con)
    return con


def lock(con):
    ok = {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
        getattr(sqlite3, "SQLITE_RECURSIVE", 33),
    }
    con.set_authorizer(
        lambda a, x, *_: (
            sqlite3.SQLITE_OK
            if a in ok and not (a == sqlite3.SQLITE_FUNCTION and _ and _[0] == "load_extension")
            else sqlite3.SQLITE_DENY
        )
    )


def run(con, sql, seconds=8, limit=500):
    end = time.monotonic() + seconds
    con.set_progress_handler(lambda: 1 if time.monotonic() > end else 0, 10000)
    try:
        cur = con.execute(sql)
        return pd.DataFrame(cur.fetchmany(limit), columns=[d[0] for d in cur.description])
    finally:
        con.set_progress_handler(None, 0)


def llm_sql(q, key, base_url, model):
    msgs = [
        {
            "role": "system",
            "content": "You write one SQLite SELECT statement that answers the question. Reply with SQL only. If the tables cannot answer it, reply NONE.\n"
            "Night = is_night=1. Unless the question says otherwise, restrict to since_launch=1. Never average pre-averaged values. Experiment results are per ASSIGNED user, so divide by counts from users.\n"
            + SCHEMA,
        },
        {"role": "user", "content": q},
    ]
    r = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        json.dumps(dict(model=model, messages=msgs)).encode(),
        {"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    txt = json.load(urllib.request.urlopen(r, timeout=30))["choices"][0]["message"]["content"].strip()
    m = re.search(r"```(?:sql)?\s*(.*?)```", txt, re.S)
    txt = (m[1] if m else txt).strip().rstrip(";")
    return None if txt.upper() == "NONE" else txt


def ask(con, q, key=None, base_url=None, model=None):
    """Returns dict(sql, table, note, mode). A failed model call falls back to the rules."""
    if key and base_url and model:
        try:
            sql = llm_sql(q, key, base_url, model)
            if sql:
                return dict(
                    sql=sql,
                    table=run(con, sql),
                    note="SQL written by the model. Read it before you use the number.",
                    mode="model",
                )
        except Exception:
            pass
    sql, note = rules_sql(q)
    if not sql:
        return dict(sql=None, table=None, note=note, mode="rules")
    return dict(sql=sql, table=run(con, sql), note="Scope: " + note + ".", mode="rules")
