"""Checks that do not share code with the pipeline. Run: python tests/test_all.py
1. The 12 answers are recomputed from the raw CSV in pandas, with a different de-duplication and refund method.
2. The dashboard is opened in Chrome and its figures are compared with SQL for 14 filter combinations (skipped without Node + Playwright).
3. The ask-the-data chat is checked for right answers, read-only access and fallback when a model call fails.
"""

import json, os, shutil, sqlite3, subprocess, sys, threading, types, zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import pandas as pd

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
close = lambda a, b, t=0.011: abs(a - b) <= t


def test_answers():
    q = json.load(open(R / "outputs/results.json", encoding="utf-8"))["questions"]
    raw = pd.read_csv(zipfile.ZipFile(R / "data/raw/orders.zip").open("orders.csv"))
    D = R / "data/raw"
    assert raw.created_at.str.contains("T").sum() == q["q11"][0]["utc_rows"]
    # parse with real time zones rather than adding 330 minutes
    z = raw.created_at.str.endswith("Z")
    t = pd.Series(pd.NaT, raw.index, dtype="datetime64[ns, Asia/Kolkata]")
    t[z] = pd.to_datetime(raw.created_at[z], utc=True).dt.tz_convert("Asia/Kolkata")
    t[~z] = pd.to_datetime(raw.created_at[~z]).dt.tz_localize("Asia/Kolkata")
    raw["t"] = t
    d = raw.sort_values("created_at").drop_duplicates("order_id", keep="last")
    assert len(raw) - len(d) == q["q10"][0]["duplicate_rows_removed"]  # keeps the OTHER copy
    d = d[d.customer_id != "C_TEST_QA"]
    o = d[d.status == "DELIVERED"].copy()
    assert len(o) == q["q1"][0]["delivered_orders"]
    r = d[d.gmv < 0]
    o["ref"] = o.order_id.map(dict(zip(r.order_id.str.replace("-R", ""), -r.gmv))).fillna(0)
    st = pd.read_csv(D / "stores.csv")
    o["c"] = o.store_id.map(st.set_index("store_id").city)  # city from the store, not from the messy column
    o = o[o.t >= pd.Timestamp("2026-09-28", tz="Asia/Kolkata")]
    n = o.t.dt.hour < 4
    N, Y = o[n], o[~n]
    net = (o.gmv - o.ref).groupby(o.c).sum().sort_values(ascending=False)
    assert [x["city"] for x in q["q2"]] == list(net.index) and all(
        close(x["net_gmv"], net[x["city"]]) for x in q["q2"]
    )
    assert close(q["q3"][0]["night_share_pct"], 100 * len(N) / len(o))
    val = lambda k, f: (q[k][0][f], q[k][1][f])
    for x, g in zip(val("q4", "aov"), (N, Y)):
        assert close(x, g.gmv.mean())
    for x, g in zip(val("q5", "on_time_pct"), (N, Y)):
        assert close(x, 100 * (g.delivered_minutes <= g.promised_minutes).mean())
    for x, g in zip(val("q9", "refund_rate_pct"), (N, Y)):
        assert close(x, 100 * g.ref.sum() / g.gmv.sum())
    c = pd.read_csv(D / "cost_rider_by_hour.csv").set_index("hour").iloc[:, 0]
    v = 0.22 * (o.gmv - o.discount) + o.delivery_fee - o.t.dt.hour.map(c) - 7
    fixed = st.night_enabled.sum() * 56 * 2300
    a, b = val("q6", "cm_per_order")
    assert close(a, (v[n].sum() - fixed) / len(N)) and close(b, v[~n].mean())
    cm = ((v[n].groupby(N.c).sum() - 4 * 56 * 2300) / N.groupby("c").size()).sort_values()
    assert cm.index[0] == q["q7"][0]["city"] == "Hyderabad" and all(
        close(x["cm_per_night_order"], cm[x["city"]]) for x in q["q7"]
    )
    k = N.customer_id.value_counts()
    assert close(q["q8"][0]["night_repeat_rate_pct"], 100 * (k > 1).mean())
    e = pd.read_csv(D / "experiment_assignment.csv").set_index("customer_id").experiment_group
    w = N.customer_id.map(e).value_counts() / e.value_counts()
    assert close(q["q12"][0]["night_orders_per_user"], w.free_delivery, 1e-4) and close(
        q["q12"][0]["lift_vs_control_pct"], 100 * (w.free_delivery / w.control - 1)
    )
    return "12 of 12 answers match an independent recomputation"


def test_dashboard():
    if not shutil.which("node") or not os.environ.get("PLAYWRIGHT"):
        return "skipped (set PLAYWRIGHT and CHROME to run)"
    con = sqlite3.connect(R / "data/zippto.db")
    C = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
    H = [(0, 24), (0, 4), (6, 12), (12, 17), (17, 22), (22, 24)]
    S = [s[0] for s in con.execute("SELECT store_id FROM raw_stores ORDER BY raw_row")]
    K = [
        (-1, 0, 1, 16, -1, -1, -1),
        (-1, 1, 9, 16, -1, -1, -1),
        (0, 1, 9, 16, -1, -1, -1),
        (3, 1, 9, 16, 1, -1, -1),
        (1, 0, 9, 12, 0, -1, -1),
        (2, 2, 1, 8, -1, -1, -1),
        (-1, 5, 5, 5, 1, -1, -1),
        (1, 4, 3, 14, -1, -1, -1),
        (-1, 1, 16, 16, 0, -1, -1),
        (0, 1, 10, 13, 1, 2, -1),
        (2, 1, 9, 16, -1, 14, 3),
        (3, 3, 9, 16, -1, 27, -1),
        (-1, 0, 9, 16, 1, -1, 19),
        (1, 1, 13, 16, -1, 8, 0),
    ]
    cs = [dict(zip(("city", "band", "w0", "w1", "grp", "store", "hour"), k)) for k in K]
    p = subprocess.run(
        ["node", str(R / "tests/test_dashboard.cjs"), str(R / "docs/index.html")],
        env={**os.environ, "CASES": json.dumps(cs)},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
    )
    out = json.loads(p.stdout.strip().splitlines()[0])
    assert not out["err"], out["err"]
    for c, j in zip(cs, out["out"]):
        w = [f"week BETWEEN {c['w0']} AND {c['w1']}", "hour>=%d AND hour<%d" % H[c["band"]]]
        if c["city"] >= 0:
            w.append(f"city='{C[c['city']]}'")
        if c["grp"] >= 0:
            w.append(f"experiment_group='{['control','free_delivery'][c['grp']]}'")
        if c["store"] >= 0:
            w.append(f"store_id='{S[c['store']]}'")
        if c["hour"] >= 0:
            w.append(f"hour={c['hour']}")
        W = " AND ".join(w)
        a = con.execute(
            f"SELECT COUNT(*),SUM(gmv),SUM(refund_gmv),SUM(variable_cm-store_cost_alloc),SUM(on_time),COUNT(DISTINCT customer_id),(SELECT COUNT(*) FROM (SELECT 1 FROM fct_margin WHERE {W} GROUP BY customer_id HAVING COUNT(*)>1)) FROM fct_margin WHERE {W}"
        ).fetchone()
        for x, f in zip(a, ("n", "gmv", "ref", "cm", "ot", "cust", "rep")):
            assert abs((x or 0) - j[f]) < 0.05, (c, f, x, j[f])
    ex = json.load(open(R / "outputs/results.json", encoding="utf-8"))["experiment"]
    m = ex["metrics"]["Night orders per assigned user"]
    for l, e in zip(out["lifts"], [m] + [ex["by_city"][c] for c in C]):
        assert close(l["l"], e["lift"], 0.01) and close(l["lo"], e["lift_lo"], 0.01)
    sc = json.load(open(R / "outputs/results.json", encoding="utf-8"))["scenarios"]["city"]
    want = [[sc[c][k] for c in C] for k in ("status_quo", "fee_all", "fee_all", "stress_fee_all")]
    want[2][2:] = [0, 0]  # the simulator's three presets, then full costs
    assert all(close(a, b, 0.5) for w, g in zip(want, out["sims"]) for a, b in zip(w, g))
    assert out["wide"] <= 0
    return (
        f"{len(cs)} filter combinations x 7 metrics, 5 lifts and 4 simulator scenarios match, no page errors"
    )


def test_ask():
    import ask_data as A

    con = A.connect(R / "data/orders_clean.csv.gz", R / "data/users.csv.gz")
    q = json.load(open(R / "outputs/results.json", encoding="utf-8"))["questions"]
    first = lambda s, **k: A.ask(con, s, **k)["table"]
    assert first("Which city loses the most per night order?").iloc[0].tolist()[:2] == ["Hyderabad", -52.14]
    assert (
        first("repeat rate at night").iloc[0, 0] == q["q8"][0]["night_repeat_rate_pct"]
        and first("experiment lift").iloc[0, 2] == q["q12"][0]["lift_vs_control_pct"]
    )
    assert (
        first("net gmv by city").net_gmv.round(2).tolist() == [x["net_gmv"] for x in q["q2"]]
        and A.ask(con, "tell me a joke")["table"] is None
    )
    # Words the chat cannot use must stop the answer, never be ignored
    for ask in (
        "sales yesterday",
        "cancelled orders by city",
        "gmv forecast",
        "highest margin",
        "median order value",
        "margin per customer",
        "aov and repeat rate",
        "average number of orders",
        "orders week 20",
    ):
        assert A.ask(con, ask)["table"] is None, ask
    # ...and these readings are compared with SQL written by hand
    N = "FROM orders WHERE since_launch=1"
    by_hand = {
        "how many cancelled orders": "SELECT 8661",
        "orders except mumbai": f"SELECT COUNT(*) {N} AND city<>'Mumbai'",
        "orders between 1 am and 3 am": f"SELECT COUNT(*) {N} AND hour IN (1,2)",
        "highest order value": f"SELECT MAX(gmv) {N}",
        "what's the average sales": f"SELECT ROUND(AVG(gmv),2) {N}",
        "average orders per night": f"SELECT ROUND(COUNT(*)/56.0,2) {N} AND is_night=1",
        "how many orders at 2 am": f"SELECT COUNT(*) {N} AND hour=2",
        "orders on sunday": f"SELECT COUNT(*) {N} AND strftime('%w',order_date)='0'",
        "orders in october": "SELECT COUNT(*) FROM orders WHERE order_date LIKE '2026-10-%'",
        "gmv last week": "SELECT ROUND(SUM(gmv),2) FROM orders WHERE week=16",
        "how many orders were late": f"SELECT COUNT(*) {N} AND delivered_minutes>promised_minutes",
        "how many refunds": f"SELECT COUNT(*) {N} AND refund_gmv>0",
        "orders per customer": f"SELECT ROUND(1.0*COUNT(*)/COUNT(DISTINCT customer_id),2) {N}",
    }
    assert first("predict next week orders").forecast_night_orders.tolist() == [3538]
    for ask, sql in by_hand.items():
        assert close(first(ask).iloc[0, 0], A.run(con, sql).iloc[0, 0]), ask
    for bad in ("DROP TABLE orders", "DELETE FROM orders", "ATTACH 'x' AS y", "UPDATE orders SET gmv=0"):
        try:
            A.run(con, bad)
            raise SystemExit("write was allowed: " + bad)
        except sqlite3.DatabaseError:
            pass
    reply = {"t": "```sql\nSELECT COUNT(*) AS n FROM orders;\n```"}

    class H(BaseHTTPRequestHandler):
        def do_POST(s):
            s.rfile.read(int(s.headers["Content-Length"]))
            s.send_response(200)
            s.end_headers()
            s.wfile.write(json.dumps({"choices": [{"message": {"content": reply["t"]}}]}).encode())

        def log_message(s, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    k = dict(key="x", base_url=f"http://127.0.0.1:{srv.server_port}", model="m")
    r = A.ask(con, "how many orders", **k)
    assert r["mode"] == "model" and r["table"].iloc[0, 0] == 316981
    reply["t"] = "DROP TABLE orders"
    r = A.ask(con, "how many orders all weeks", **k)
    assert r["mode"] == "rules" and r["table"].iloc[0, 0] == 316981
    # run the Streamlit script against a stand-in module, to catch errors in its logic
    calls = []

    class Any:
        def __getattr__(s, n):
            return lambda *a, **k: calls.append((n, a)) or Any()

        def __enter__(s):
            return s

        def __exit__(s, *a):
            return False

    class State(dict):
        __getattr__ = dict.__getitem__
        __setattr__ = dict.__setitem__

    st = types.ModuleType("streamlit")
    st.__path__ = []
    comp = types.ModuleType("streamlit.components")
    comp.__path__ = []
    v1 = types.ModuleType("streamlit.components.v1")
    v1.html = lambda *a, **k: calls.append(("embed", a))
    comp.v1 = v1
    st.components = comp
    for n in ("set_page_config", "subheader", "caption", "write", "dataframe", "code", "text", "markdown"):
        setattr(st, n, lambda *a, _n=n, **k: calls.append((_n, a)))
    st.cache_data = lambda f: f
    st.cache_resource = lambda **k: (lambda f: f)
    st.tabs = lambda x: [Any() for _ in x]
    st.chat_message = st.expander = lambda *a: Any()
    st.container = lambda **k: Any()
    st.columns = lambda n: [Any() for _ in range(n)]
    st.button = lambda *a, **k: False
    st.chat_input = lambda *a: "AOV by city"
    st.session_state = State()
    st.secrets = {}
    sys.modules.update({"streamlit": st, "streamlit.components": comp, "streamlit.components.v1": v1})
    exec(
        compile((R / "streamlit_app.py").read_text(encoding="utf-8"), "streamlit_app.py", "exec"),
        {"__file__": str(R / "streamlit_app.py"), "__name__": "__main__"},
    )
    assert any(c[0] == "embed" for c in calls) and any(
        c[0] == "dataframe" and len(c[1][0]) == 4 for c in calls
    )
    import ask_view as V

    shown = [c[1][0] for c in calls if c[0] == "markdown"]
    assert any("Hyderabad has the lowest margin per order: −₹52.14" in x for x in shown)
    r = A.ask(con, "<script>alert(1)</script> orders by city")
    assert "<script>" not in V.card("<script>alert(1)</script> orders by city", r)[0]
    return "answers, read-only lock, model fallback and app script all pass"


if __name__ == "__main__":
    for t in (test_answers, test_dashboard, test_ask):
        print(f"{t.__name__}: {t()}")
