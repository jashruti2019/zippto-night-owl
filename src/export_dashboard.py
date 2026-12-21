"""Pack every clean order into the single-file dashboard (docs/index.html) and write the clean CSV used by Streamlit."""

import base64, gzip, json, sqlite3
import numpy as np, pandas as pd
from pipeline import ROOT

CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]


def build_chat_db(orders, users):
    """A small SQLite file for the chat, so the hosted app opens it instead of loading every row into memory."""
    path = ROOT / "data/ask.db"
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    orders.drop(columns=["order_id", "created_ist", "variable_cm", "store_cost_alloc"]).to_sql(
        "orders", db, index=False
    )
    users.to_sql("users", db, index=False)
    pd.read_csv(ROOT / "outputs/forecast_4_weeks.csv").to_sql("forecast", db, index=False)
    pd.read_csv(ROOT / "outputs/cleaning_waterfall.csv").to_sql("cleaning", db, index=False)
    db.commit()
    db.execute("VACUUM")
    db.close()


def export(con):
    (ROOT / "docs").mkdir(exist_ok=True)
    m = pd.read_sql("SELECT * FROM fct_margin ORDER BY order_date, hour, order_id", con)
    st = pd.read_sql("SELECT * FROM raw_stores", con)
    u = pd.read_sql("SELECT customer_id, experiment_group, city FROM mart_user ORDER BY customer_id", con)
    cust = m.customer_id.str[1:].astype(int).to_numpy()
    day = (pd.to_datetime(m.order_date) - pd.Timestamp("2026-08-03")).dt.days.to_numpy()
    hr = m.hour.to_numpy()
    sid = {s: i for i, s in enumerate(st.store_id)}
    s = m.store_id.map(sid).to_numpy()
    paise = lambda c: np.rint(m[c].to_numpy() * 100).astype(np.uint32)
    assert (u.customer_id.str[1:].astype(int).to_numpy() == np.arange(42000)).all()
    # the page derives these from other fields, so prove the rules hold for every row
    fee = np.where(m.is_night == 1, np.where(m.experiment_group == "free_delivery", 0, 25), 15)
    assert (fee == m.delivery_fee).all()
    assert (
        (np.where(m.is_night == 1, 15, 10) == m.promised_minutes).all()
        and m.gmv.max() * 100 < 2**19
        and m.delivered_minutes.max() < 32
    )
    A = (cust | day << 16 | hr << 23).astype("<u4")
    B = (paise("gmv") | s << 19 | m.delivered_minutes.astype(int).to_numpy() << 24).astype("<u4")
    U = (
        (
            (u.experiment_group == "free_delivery").astype(int)
            | u.city.map({c: i for i, c in enumerate(CITIES)}) * 2
        )
        .to_numpy()
        .astype("u1")
    )
    blob = b"".join(
        [
            A.tobytes(),
            B.tobytes(),
            paise("refund_gmv").astype("<u4").tobytes(),
            paise("discount").astype("<u2").tobytes(),
            U.tobytes(),
        ]
    )
    sn = np.zeros(28 * 112, int)
    np.add.at(sn, (s * 112 + day)[hr < 4], 1)
    meta = dict(
        n=len(m),
        cities=CITIES,
        stores=[dict(id=a, c=CITIES.index(b)) for a, b in zip(st.store_id, st.city)],
        sn=sn.tolist(),
        rider=pd.read_sql("SELECT rider_cost_per_order r FROM raw_rider_cost ORDER BY hour", con).r.tolist(),
    )
    html = (
        (ROOT / "src/dashboard_template.html")
        .read_text(encoding="utf-8")
        .replace("__DATA__", base64.b64encode(gzip.compress(blob, 9, mtime=0)).decode())
        .replace("__META__", json.dumps(meta, separators=(",", ":")))
    )
    (ROOT / "docs/index.html").write_text(html, encoding="utf-8")
    cols = [
        "order_id",
        "customer_id",
        "store_id",
        "city",
        "created_ist",
        "order_date",
        "week",
        "hour",
        "hour_band",
        "is_night",
        "since_launch",
        "experiment_group",
        "gmv",
        "discount",
        "delivery_fee",
        "refund_gmv",
        "promised_minutes",
        "delivered_minutes",
        "on_time",
        "variable_cm",
        "store_cost_alloc",
    ]
    d = m[cols].copy()
    d["contribution_margin"] = d.variable_cm - d.store_cost_alloc
    d[["variable_cm", "store_cost_alloc", "contribution_margin"]] = d[
        ["variable_cm", "store_cost_alloc", "contribution_margin"]
    ].round(4)
    d["hour_band"] = d.hour_band.str[2:]
    d.to_csv(
        ROOT / "data/orders_clean.csv.gz",
        index=False,
        compression=dict(method="gzip", compresslevel=9, mtime=0),
    )
    u[["customer_id", "city", "experiment_group"]].to_csv(
        ROOT / "data/users.csv.gz", index=False, compression=dict(method="gzip", compresslevel=9, mtime=0)
    )
    build_chat_db(d, u[["customer_id", "city", "experiment_group"]])
