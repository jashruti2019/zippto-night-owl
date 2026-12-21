"""M1 log, M2 tables, M4 experiment readout, scenarios and bonus analyses. Writes outputs/*.csv and outputs/results.json."""

import json
import numpy as np, pandas as pd
from scipy import stats
from pipeline import build, run_questions, OUT

RNG = np.random.default_rng(20260928)
LAUNCH = pd.Timestamp("2026-09-28")
CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]


# ---------------------------------------------------------------- M1
def data_quality(con):
    one = lambda q: con.execute(q).fetchone()[0]
    raw = one("SELECT COUNT(*) FROM raw_orders")
    dup = one("SELECT COUNT(*) FROM stg_orders WHERE dup_rank>1")
    exact = raw - one(
        "SELECT COUNT(*) FROM (SELECT DISTINCT order_id,customer_id,store_id,rider_id,city,created_at,source_system,status,gmv,discount,delivery_fee,promo_code,promised_minutes,delivered_minutes,is_test FROM raw_orders)"
    )
    test_raw = one("SELECT COUNT(*) FROM raw_orders WHERE is_test='True'")
    test = one("SELECT COUNT(*) FROM stg_orders WHERE is_test=1 AND dup_rank=1")
    canc = one("SELECT COUNT(*) FROM stg_orders WHERE is_test=0 AND dup_rank=1 AND status='CANCELLED'")
    ref = one("SELECT COUNT(*) FROM clean_refunds")
    final = one("SELECT COUNT(*) FROM fct_orders")
    utc = one("SELECT COUNT(*) FROM raw_orders WHERE created_at LIKE '%Z'")
    city = one(
        "SELECT COUNT(*) FROM raw_orders WHERE city NOT IN ('Bengaluru','Mumbai','Gurugram','Hyderabad')"
    )
    space = one("SELECT COUNT(*) FROM raw_orders WHERE city<>trim(city)")
    pairs = one(
        "SELECT COUNT(*) FROM (SELECT order_id FROM raw_orders GROUP BY 1 HAVING COUNT(DISTINCT source_system)>1)"
    )
    moved = one(
        "SELECT COUNT(*) FROM clean_refunds r JOIN fct_orders o USING(order_id) WHERE o.is_night=1 AND CAST(strftime('%H',r.refunded_ist) AS INT)>=4"
    )
    allnight = one(
        "SELECT COUNT(*) FROM clean_refunds r JOIN fct_orders o USING(order_id) WHERE o.is_night=1"
    )
    fake = one("SELECT COUNT(*) FROM clean_refunds WHERE CAST(strftime('%H',refunded_ist) AS INT)<4")
    log = [
        (
            "Duplicate order rows",
            dup,
            f"{exact:,} are exact copies. The other {dup-exact:,} differ in city spelling or were logged by both systems ({pairs:,} pairs, one UTC and one IST).",
            "Keep one row per order_id. All pairs agree on amount, status and IST time, so either copy gives the same answer.",
        ),
        (
            "UTC and IST mixed",
            utc,
            "Every legacy_pos row ends in 'Z' (UTC). App rows are IST.",
            "Add 5h30m to rows ending in 'Z', then derive date, hour, week and night.",
        ),
        (
            "City spellings",
            city,
            f"13 spellings for 4 cities. {space:,} rows also carry a trailing space.",
            "Trim, lower-case, map. Checked against the store's city: 0 mismatches.",
        ),
        (
            "Test orders",
            test_raw,
            "is_test = True, ids start with T, customer C_TEST_QA, GMV ₹1.",
            f"Removed ({test:,} left after de-duplication).",
        ),
        (
            "Refunds as negative rows",
            one("SELECT COUNT(*) FROM raw_orders WHERE status='REFUNDED'"),
            f"{ref:,} after de-duplication, id = order id + '-R', stamped exactly 6 hours after the order.",
            "Joined to the parent order and stored as refund_gmv. Never counted as orders.",
        ),
        (
            "Cancelled orders",
            one("SELECT COUNT(*) FROM raw_orders WHERE status='CANCELLED'"),
            f"{canc:,} after removing duplicates and tests.",
            "Excluded: the questions ask for delivered orders.",
        ),
    ]
    pd.DataFrame(log, columns=["issue", "raw_rows_affected", "what_we_found", "fix"]).to_csv(
        OUT / "data_quality_log.csv", index=False
    )
    wf = [
        ("Raw rows", raw, 0),
        ("Remove duplicates", raw - dup, -dup),
        ("Remove test orders", raw - dup - test, -test),
        ("Move refunds to their parent order", raw - dup - test - ref, -ref),
        ("Remove cancelled orders", raw - dup - test - ref - canc, -canc),
    ]
    assert wf[-1][1] == final
    pd.DataFrame(wf, columns=["step", "rows_after", "change"]).to_csv(
        OUT / "cleaning_waterfall.csv", index=False
    )
    checks = {
        "city_equals_store_city_mismatches": one(
            "SELECT COUNT(*) FROM fct_orders o JOIN raw_stores s USING(store_id) WHERE o.city<>s.city"
        ),
        "unmapped_cities": one("SELECT COUNT(*) FROM stg_orders WHERE city IS NULL"),
        "refunds_without_delivered_parent": one(
            "SELECT COUNT(*) FROM clean_refunds r LEFT JOIN fct_orders o USING(order_id) WHERE o.order_id IS NULL"
        ),
        "refund_larger_than_order": one("SELECT COUNT(*) FROM fct_orders WHERE refund_gmv>gmv+0.01"),
        "night_orders_before_launch": one(
            "SELECT COUNT(*) FROM fct_orders WHERE is_night=1 AND since_launch=0"
        ),
        "night_orders_at_stores_not_night_enabled": one(
            "SELECT COUNT(*) FROM fct_orders o JOIN raw_stores s USING(store_id) WHERE is_night=1 AND s.night_enabled='False'"
        ),
        "orders_between_04_and_06": one("SELECT COUNT(*) FROM fct_orders WHERE hour IN (4,5)"),
        "duplicate_pairs_that_disagree_on_ist_time_amount_or_status": one(
            "SELECT COUNT(*) FROM (SELECT order_id FROM stg_orders GROUP BY 1 HAVING COUNT(DISTINCT created_ist)>1 OR COUNT(DISTINCT gmv)>1 OR COUNT(DISTINCT status)>1)"
        ),
        "delivered_orders_without_experiment_group": one(
            "SELECT COUNT(*) FROM fct_orders WHERE experiment_group IS NULL"
        ),
    }
    assert not any(checks.values()), checks
    # What each trap would have done to the answers
    nn = one(
        "SELECT COUNT(*) FROM stg_orders WHERE dup_rank=1 AND is_test=0 AND status='DELIVERED' AND CAST(substr(created_at_raw,12,2) AS INT)<4 AND substr(created_at_raw,1,10)>='2026-09-28'"
    )
    nn0 = one(
        "SELECT COUNT(*) FROM stg_orders WHERE dup_rank=1 AND is_test=0 AND status='DELIVERED' AND CAST(substr(created_at_raw,12,2) AS INT)<4 AND substr(created_at_raw,1,10)<'2026-09-28'"
    )
    ngmv = one("SELECT SUM(gmv) FROM fct_orders WHERE is_night=1")
    nref = one(
        "SELECT SUM(refund_gmv) FROM clean_refunds WHERE CAST(strftime('%H',refunded_ist) AS INT)<4 AND refunded_ist>='2026-09-28'"
    )
    traps = [
        (
            "Leave UTC rows unconverted",
            f"Night orders since launch: {nn:,} instead of 29,343, plus {nn0:,} impossible night orders before launch",
        ),
        (
            "Drop only exact duplicate rows",
            f"{exact:,} removed instead of {dup:,}. {dup-exact:,} orders counted twice",
        ),
        (
            "Use the refund row's own timestamp",
            f"Night refund rate {100*nref/ngmv:.2f}% instead of 2.72%: all {moved:,} night refunds land in the day, and {fake:,} evening refunds land in the night",
        ),
        ("Map city names without trimming", f"{space:,} rows fall out of the city tables"),
        ("Leave out night store cost", "Night margin looks like +₹48.71 per order instead of -₹21.52"),
    ]
    pd.DataFrame(traps, columns=["mistake", "effect"]).to_csv(
        OUT / "cost_of_getting_cleaning_wrong.csv", index=False
    )
    return dict(log=log, waterfall=wf, checks=checks, traps=traps)


# ---------------------------------------------------------------- M2
def unit_economics(con, m):
    P = m[m.since_launch == 1]
    sn = pd.read_sql("SELECT * FROM dim_store_night", con)

    def build_up(g):
        n = len(g)
        return pd.Series(
            dict(
                orders=n,
                gmv=g.gmv.mean(),
                discount=g.discount.mean(),
                goods_margin=g.goods_margin.mean(),
                delivery_fee=g.delivery_fee.mean(),
                net_revenue=g.net_revenue.mean(),
                rider=g.rider_cost.mean(),
                packaging=g.packaging_cost.mean(),
                cm_before_store=g.variable_cm.mean(),
                store_cost=g.store_cost_alloc.sum() / n,
                cm_per_order=(g.variable_cm.sum() - g.store_cost_alloc.sum()) / n,
                total_cm=g.variable_cm.sum() - g.store_cost_alloc.sum(),
            )
        )

    cols = [
        "is_night",
        "hour_band",
        "city",
        "gmv",
        "discount",
        "goods_margin",
        "delivery_fee",
        "net_revenue",
        "rider_cost",
        "packaging_cost",
        "variable_cm",
        "store_cost_alloc",
    ]
    Q = P[cols]
    bu = lambda by: Q.groupby(by).apply(build_up).reset_index()
    assert sn.orders.min() > 0  # no empty store-night, so allocated cost equals full cost
    assert abs(P.store_cost_alloc.sum() - sn.store_cost.sum()) < 1e-3
    t = dict(period=bu("is_night"), band=bu("hour_band"), band_city=bu(["hour_band", "city"]))
    N = P[P.is_night == 1]
    st = N.groupby(["city", "store_id"]).agg(orders=("gmv", "size"), vcm=("variable_cm", "sum")).reset_index()
    st["orders_per_night"] = st.orders / 56
    st["total_cm"] = st.vcm - 56 * 2300
    st["cm_per_order"] = st.total_cm / st.orders
    t["store"] = st
    hr = N.groupby("hour").agg(orders=("gmv", "size"), cm_before_store=("variable_cm", "mean")).reset_index()
    hr["orders_per_store_hour"] = hr.orders / 896
    t["night_hour"] = hr
    for k, v in t.items():
        v.round(2).to_csv(OUT / f"unit_economics_{k}.csv", index=False)
    # Stress: the cost sheet charges only 22% of a discount and nothing for refunds
    n, base = len(N), (N.variable_cm.sum() - sn.store_cost.sum()) / len(N)
    stress = [
        ("Cost sheet as given", base),
        ("Discounts cost their full rupee value", base - 0.78 * N.discount.mean()),
        ("Refunds lose the 22% margin", base - 0.22 * N.refund_gmv.mean()),
        ("Refunds lose the full refunded amount", base - N.refund_gmv.mean()),
        ("Full discount and full refund cost", base - 0.78 * N.discount.mean() - N.refund_gmv.mean()),
    ]
    pd.DataFrame(stress, columns=["assumption", "night_cm_per_order"]).round(2).to_csv(
        OUT / "margin_stress_test.csv", index=False
    )
    return t, stress


# ---------------------------------------------------------------- M4
def diff(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = a.mean() - b.mean()
    va, vb = a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
    se = np.sqrt(va + vb)
    r = a.mean() / b.mean()
    ser = abs(r) * np.sqrt(va / a.mean() ** 2 + vb / b.mean() ** 2)  # delta method
    return dict(
        free=a.mean(),
        control=b.mean(),
        diff=d,
        lo=d - 1.96 * se,
        hi=d + 1.96 * se,
        lift=100 * (r - 1),
        lift_lo=100 * (r - 1 - 1.96 * ser),
        lift_hi=100 * (r - 1 + 1.96 * ser),
        p=2 * stats.norm.sf(abs(d / se)),
    )


def ratio(num_a, den_a, num_b, den_b):
    """Ratio metric (e.g. AOV) with the USER as the unit: linearised variance."""

    def one(n, d):
        r = n.sum() / d.sum()
        return r, ((n - r * d).var(ddof=1) / len(n)) / d.mean() ** 2

    ra, va = one(np.asarray(num_a, float), np.asarray(den_a, float))
    rb, vb = one(np.asarray(num_b, float), np.asarray(den_b, float))
    d, se = ra - rb, np.sqrt(va + vb)
    ser = ra / rb * np.sqrt(va / ra**2 + vb / rb**2)
    return dict(
        free=ra,
        control=rb,
        diff=d,
        lo=d - 1.96 * se,
        hi=d + 1.96 * se,
        lift=100 * (ra / rb - 1),
        lift_lo=100 * (ra / rb - 1 - 1.96 * ser),
        lift_hi=100 * (ra / rb - 1 + 1.96 * ser),
        p=2 * stats.norm.sf(abs(d / se)),
    )


def experiment(m, u):
    F, C = u[u.experiment_group == "free_delivery"], u[u.experiment_group == "control"]
    out = {}
    out["srm"] = dict(free=len(F), control=len(C), p=stats.chisquare([len(F), len(C)]).pvalue)
    out["city_balance_p"] = stats.chi2_contingency(pd.crosstab(u.city, u.experiment_group))[1]
    ten = lambda d: (LAUNCH - pd.to_datetime(d.signup_date)).dt.days
    out["balance"] = {
        "Orders per user, 8 weeks before launch": diff(F.pre_orders, C.pre_orders),
        "GMV per user, 8 weeks before launch (₹)": diff(F.pre_gmv, C.pre_gmv),
        "Days since signup": diff(ten(F), ten(C)),
        "Placed any order before launch (share)": diff(F.pre_orders > 0, C.pre_orders > 0),
    }
    # Joint balance test, then the effect adjusted for every pre-launch covariate (OLS, robust SE)
    X = np.column_stack(
        [ten(u), u.pre_orders > 0, u.pre_orders, u.pre_gmv, pd.get_dummies(u.city, drop_first=True)]
    ).astype(float)
    X -= X.mean(0)
    T = (u.experiment_group == "free_delivery").to_numpy(float)

    def ols(Z, y):
        XX = np.linalg.inv(Z.T @ Z)
        b = XX @ Z.T @ y
        e = y - Z @ b
        return b, XX @ ((Z.T * e**2) @ Z) @ XX, e

    one_ = np.ones(len(u))
    e = ols(np.column_stack([one_, X]), T)[2]
    k = X.shape[1]
    r0 = ((T - T.mean()) ** 2).sum()
    out["joint_balance_p"] = stats.f.sf(((r0 - e @ e) / k) / (e @ e / (len(T) - k - 1)), k, len(T) - k - 1)
    b, V, _ = ols(np.column_stack([one_, T, X]), u.night_orders.to_numpy(float))
    s1 = V[1, 1] ** 0.5
    c0 = C.night_orders.mean()
    out["adjusted"] = dict(diff=b[1], lo=b[1] - 1.96 * s1, hi=b[1] + 1.96 * s1, lift=100 * b[1] / c0)
    M = {}
    M["Night conversion (share of users with 1+ night order)"] = diff(F.night_orders > 0, C.night_orders > 0)
    M["Night orders per assigned user"] = diff(F.night_orders, C.night_orders)
    a, b = F[F.night_orders > 0], C[C.night_orders > 0]
    M["Night orders per night customer"] = diff(a.night_orders, b.night_orders)
    M["Night AOV (₹)"] = ratio(F.night_gmv, F.night_orders, C.night_gmv, C.night_orders)
    M["Night margin per order, before store cost (₹)"] = ratio(
        F.night_vcm, F.night_orders, C.night_vcm, C.night_orders
    )
    M["Night margin per assigned user, before store cost (₹)"] = diff(F.night_vcm, C.night_vcm)
    M["Day orders per assigned user"] = diff(F.day_orders, C.day_orders)
    M["Day margin per assigned user (₹)"] = diff(F.day_vcm, C.day_vcm)
    M["Night + day margin per assigned user (₹)"] = diff(F.night_vcm + F.day_vcm, C.night_vcm + C.day_vcm)
    ps = sorted(M, key=lambda k: M[k]["p"])
    run = 0
    for i, k in enumerate(ps):
        run = max(run, min(1, M[k]["p"] * (len(ps) - i)))
        M[k]["p_holm"] = run
    out["metrics"] = M
    # Permutation check on the headline metric, no normality assumption
    x = u.night_orders.to_numpy(float)
    nf = len(F)
    obs = M["Night orders per assigned user"]["diff"]
    hits = 0
    for _ in range(5000):
        s = x[RNG.permutation(len(x))[:nf]].sum()
        hits += abs(s / nf - (x.sum() - s) / (len(x) - nf)) >= abs(obs)
    out["perm_p"] = (hits + 1) / 5001
    # CUPED: adjust for pre-period orders
    th = np.cov(u.night_orders, u.pre_orders)[0, 1] / u.pre_orders.var()
    adj = u.night_orders - th * (u.pre_orders - u.pre_orders.mean())
    out["cuped"] = diff(adj[F.index], adj[C.index])
    # Weekly lift and novelty
    N = m[(m.since_launch == 1) & (m.is_night == 1)]
    W = N.pivot_table(
        index="customer_id", columns="week", values="gmv", aggfunc="size", fill_value=0
    ).reindex(u.customer_id, fill_value=0)
    W.index = u.index
    out["weekly"] = [dict(week=int(w), **diff(W.loc[F.index, w], W.loc[C.index, w])) for w in W.columns]
    early, late = W[[9, 10, 11, 12]].sum(axis=1), W[[13, 14, 15, 16]].sum(axis=1)
    out["early"], out["late"] = diff(early[F.index], early[C.index]), diff(late[F.index], late[C.index])
    out["novelty"] = diff((early - late)[F.index], (early - late)[C.index])
    sl = W.to_numpy(float) @ (np.arange(8) - 3.5) / ((np.arange(8) - 3.5) ** 2).sum()
    sl = pd.Series(sl, u.index)
    out["slope"] = diff(sl[F.index], sl[C.index])
    out["last3"] = diff(W.loc[F.index, [14, 15, 16]].sum(axis=1), W.loc[C.index, [14, 15, 16]].sum(axis=1))
    # Does the lift differ by city?
    out["by_city"] = {c: diff(F[F.city == c].night_orders, C[C.city == c].night_orders) for c in CITIES}
    d = np.array([v["diff"] for v in out["by_city"].values()])
    se = np.array([(v["hi"] - v["lo"]) / 3.92 for v in out["by_city"].values()])
    wt = 1 / se**2
    out["city_heterogeneity_p"] = stats.chi2.sf((wt * (d - (wt * d).sum() / wt.sum()) ** 2).sum(), 3)
    # Repeat by arm; retention of the week-9 cohort; service quality by arm
    out["repeat"] = dict(
        free=(a.night_orders >= 2).mean() * 100,
        control=(b.night_orders >= 2).mean() * 100,
        p=diff(a.night_orders >= 2, b.night_orders >= 2)["p"],
    )
    out["week9_cohort"] = {
        g: [float((W.loc[ix][W.loc[ix, 9] > 0][w] > 0).mean() * 100) for w in W.columns]
        for g, ix in (("free", F.index), ("control", C.index))
    }
    g = N.groupby("experiment_group")
    out["service"] = dict(
        on_time=(g.on_time.mean() * 100).to_dict(),
        minutes=g.delivered_minutes.mean().to_dict(),
        refund=(100 * g.refund_gmv.sum() / g.gmv.sum()).to_dict(),
    )
    # Economics of the waiver
    dv = M["Night margin per assigned user, before store cost (₹)"]
    do = M["Night orders per assigned user"]
    out["waiver"] = dict(
        cost_per_user=-dv["diff"],
        cost_lo=-dv["hi"],
        cost_hi=-dv["lo"],
        total=-dv["diff"] * len(F),
        total_lo=-dv["hi"] * len(F),
        total_hi=-dv["lo"] * len(F),
        extra_orders=do["diff"] * len(F),
        cost_per_extra_order=-dv["diff"] / do["diff"],
        fee_forgone=25 * len(N[N.experiment_group == "free_delivery"]),
    )
    se_u = np.sqrt(F.night_orders.var() / len(F) + C.night_orders.var() / len(C))
    out["mde_pct"] = 100 * 2.8 * se_u / C.night_orders.mean()
    rows = [dict(metric=k, **v) for k, v in M.items()]
    pd.DataFrame(rows).to_csv(OUT / "experiment_metrics.csv", index=False)
    pd.DataFrame(out["weekly"]).to_csv(OUT / "experiment_weekly_lift.csv", index=False)
    return out


# ---------------------------------------------------------------- decision scenarios
def scenarios(m, u):
    """If everyone behaved like the control arm (pays ₹25), what would each city earn? User-level bootstrap."""
    C = u[u.experiment_group == "control"]
    F = u[u.experiment_group == "free_delivery"]
    cost = 4 * 56 * 2300
    res = {}
    B = 4000
    draws = {}
    for c in CITIES:
        x, f = C[C.city == c], F[F.city == c]
        tot = (u.city == c).sum()
        v = x.night_vcm.to_numpy()
        k = x.night_orders.to_numpy(float)
        vf = f.night_vcm.to_numpy()
        ix = RNG.integers(0, len(v), (B, len(v)))
        bs = v[ix].mean(1) * tot
        draws[c] = bs - cost
        vm = v.sum() / k.sum()
        o = k.mean() * tot
        res[c] = dict(
            status_quo=v.sum() + vf.sum() - cost,
            fee_all=v.mean() * tot - cost,
            lo=np.percentile(bs - cost, 2.5),
            hi=np.percentile(bs - cost, 97.5),
            p_profit=float((bs > cost).mean()),
            orders_fee_all=o,
            orders_per_store_night_fee_all=o / 224,
            cm_per_order_fee_all=(v.mean() * tot - cost) / o,
            breakeven_fee_all=2300 / vm,
            orders_per_store_night_now=(k.sum() + f.night_orders.sum()) / 224,
            breakeven_now=2300 / ((v.sum() + vf.sum()) / (k.sum() + f.night_orders.sum())),
            two_stores_full_retention=v.mean() * tot - cost / 2,
            retention_needed_two_stores=(cost / 2) / (v.mean() * tot),
        )
        res[c]["stress_fee_all"] = 0.0
    N = m[(m.since_launch == 1) & (m.is_night == 1) & (m.experiment_group == "control")]
    for c in CITIES:
        n = N[N.city == c]
        scale = (u.city == c).sum() / ((C.city == c).sum())
        res[c]["stress_fee_all"] = res[c]["fee_all"] - scale * (0.78 * n.discount.sum() + n.refund_gmv.sum())
    P = {
        "All 4 cities, waiver on (today)": sum(r["status_quo"] for r in res.values()),
        "All 4 cities, waiver off": sum(r["fee_all"] for r in res.values()),
        "Bengaluru + Mumbai only, waiver off": res["Bengaluru"]["fee_all"] + res["Mumbai"]["fee_all"],
    }
    q = lambda d: [float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))]
    ci = {
        "All 4 cities, waiver off": q(sum(draws.values())),
        "Bengaluru + Mumbai only, waiver off": q(draws["Bengaluru"] + draws["Mumbai"]),
    }
    pd.DataFrame(res).T.round(3).to_csv(OUT / "scenarios_by_city.csv")
    return dict(city=res, portfolio=P, ci=ci)


# ---------------------------------------------------------------- bonus 1: do night users buy more in the day?
def habit(u):
    a, b = u[u.night_orders > 0], u[u.night_orders == 0]
    did = diff((a.day_orders - a.pre_orders), (b.day_orders - b.pre_orders))
    heavy = u[u.night_orders >= 4]
    dh = diff((heavy.day_orders - heavy.pre_orders), (b.day_orders - b.pre_orders))
    return dict(
        night_pre=a.pre_orders.mean(),
        night_post=a.day_orders.mean(),
        other_pre=b.pre_orders.mean(),
        other_post=b.day_orders.mean(),
        did=did,
        did_heavy=dh,
        n_night=len(a),
        n_other=len(b),
        n_heavy=len(heavy),
    )


# ---------------------------------------------------------------- bonus 2: 4-week forecast
def forecast(m, u):
    N = m[(m.since_launch == 1) & (m.is_night == 1)]
    nF, nC = (u.experiment_group == "free_delivery").sum(), (u.experiment_group == "control").sum()
    day = N.groupby(["order_date", "experiment_group"]).size().unstack()
    wk = N.groupby(["week", "experiment_group"]).size().unstack()
    f, c = wk.free_delivery, wk.control
    tot = f + c

    def fading(f, c, h):
        """Control stays at its mean; the free arm sits above it by a lift that decays exponentially (least squares on weekly lifts)."""
        lift = ((f / nF) / (c / nC) - 1).to_numpy()
        t = np.arange(len(lift))
        fits = []
        for r in np.linspace(0.3, 1, 141):
            z = r**t
            a = (z @ lift) / (z @ z)
            fits.append((((lift - a * z) ** 2).sum(), a, r))
        _, a, r = min(fits)
        base = c.iloc[-4:].mean() / nC
        return base * nC + base * nF * (1 + a * r ** (len(lift) + np.arange(h)))

    def models(f, c, h):
        y = (f + c).to_numpy(float)
        return {
            "Last week repeated": np.full(h, y[-1]),
            "Average of all weeks": np.full(h, y.mean()),
            "Straight-line trend": np.polyval(np.polyfit(np.arange(len(y)), y, 1), len(y) + np.arange(h)),
            "Flat control + fading free-delivery lift": fading(f, c, h),
        }

    err = {}
    for cut in (4, 5, 6, 7):  # rolling origin: fit on the first 4..7 weeks, score the rest
        for k, v in models(f.iloc[:cut], c.iloc[:cut], 8 - cut).items():
            err.setdefault(k, []).extend(np.abs(v - tot.iloc[cut:]) / tot.iloc[cut:])
    mape = {k: 100 * float(np.mean(v)) for k, v in err.items()}
    best = min(mape, key=mape.get)
    pred = models(f, c, 4)[best]
    sd = lambda x: x.iloc[-28:].std() * np.sqrt(7)  # week-level noise implied by the last 28 days
    s_on = sd(day.sum(axis=1)) * np.sqrt(2)
    lvl = c.iloc[-4:].mean() * len(u) / nC
    s_off = sd(day.control) * len(u) / nC * np.sqrt(1 + 1 / 4)
    rows = [
        dict(
            week=17 + i,
            starts=str((LAUNCH + pd.Timedelta(weeks=8 + i)).date()),
            waiver_on=pred[i],
            on_lo=pred[i] - 1.96 * s_on,
            on_hi=pred[i] + 1.96 * s_on,
            waiver_off=lvl,
            off_lo=lvl - 1.96 * s_off,
            off_hi=lvl + 1.96 * s_off,
        )
        for i in range(4)
    ]
    pd.DataFrame(rows).round(0).to_csv(OUT / "forecast_4_weeks.csv", index=False)
    cs = N[N.week >= 13].groupby("city").size()
    first = N.sort_values("created_ist").groupby("customer_id").week.first().value_counts().sort_index()
    act = N.groupby("week").customer_id.nunique()
    city = {
        k: dict(
            orders_4wk=float(sum(pred) * cs[k] / cs.sum()),
            per_store_night=float(sum(pred) * cs[k] / cs.sum() / 112),
        )
        for k in CITIES
    }
    pd.DataFrame(city).T.round(1).to_csv(OUT / "forecast_by_city.csv")
    return dict(
        rows=rows,
        mape=mape,
        best=best,
        history={int(k): int(v) for k, v in tot.items()},
        city=city,
        new_customers={int(k): int(v) for k, v in first.items()},
        active_customers={int(k): int(v) for k, v in act.items()},
    )


def main():
    con = build()
    q = run_questions(con)
    m = pd.read_sql("SELECT * FROM fct_margin", con)
    u = pd.read_sql("SELECT * FROM mart_user", con)
    dq = data_quality(con)
    ue, stress = unit_economics(con, m)
    R = dict(
        questions=q,
        data_quality=dq,
        unit={k: v.to_dict("records") for k, v in ue.items()},
        stress=stress,
        experiment=experiment(m, u),
        scenarios=scenarios(m, u),
        habit=habit(u),
        forecast=forecast(m, u),
    )
    (OUT / "results.json").write_text(
        json.dumps(
            R, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x), ensure_ascii=False
        ),
        encoding="utf-8",
    )
    return con, m, u, R


if __name__ == "__main__":
    main()
