import html
import io
import os
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st

import analyzer as az
import guides

st.set_page_config(page_title="UPI Spend Analyzer", page_icon="💸", layout="wide")
st.markdown("""<style>
.block-container {padding-top: 1.8rem; max-width: 1300px;}
.kpi {border: 1px solid rgba(128,128,128,.28); border-radius: 14px; padding: 14px 18px; background: rgba(128,128,128,.07);}
.kpi .l {font-size: .8rem; opacity: .7;} .kpi .v {font-size: 1.7rem; font-weight: 700; line-height: 1.3;}
.kpi .s {font-size: .78rem; opacity: .65;}
.kpis {display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 12px;}
@media (max-width: 640px) {
  .block-container {padding: 1rem 0.8rem;}
  .kpi {padding: 10px 12px;} .kpi .v {font-size: 1.3rem;}
}
.note {border-left: 4px solid #14b8a6; padding: 8px 14px; margin: 6px 0; background: rgba(20,184,166,.08); border-radius: 0 8px 8px 0;}
</style>""", unsafe_allow_html=True)

PALETTE = alt.Scale(scheme="tableau10")
TEAL, AMBER = "#14b8a6", "#f59e0b"


def show(chart):
    """Render an Altair chart; works on old and new Streamlit versions."""
    try:
        st.altair_chart(chart, width="stretch")
    except Exception:
        st.altair_chart(chart, use_container_width=True)


def kpi_grid(items):
    """Summary cards in a grid that wraps: 5 across on a desktop, 2 across on a phone."""
    cells = "".join(f'<div class="kpi"><div class="l">{html.escape(l)}</div><div class="v">{html.escape(v)}</div>'
                    f'<div class="s">{html.escape(s)}</div></div>' for l, v, s in items)
    st.markdown(f'<div class="kpis">{cells}</div>', unsafe_allow_html=True)


def safe(title, fn, *args):
    """One broken chart should never take the whole dashboard down."""
    try:
        fn(*args)
    except Exception as e:  # noqa: BLE001
        st.warning(f"Could not draw {title}: {e}")


@st.cache_data(show_spinner=False)
def parse_bytes(name: str, data: bytes, password: str = "") -> pd.DataFrame:
    bio = io.BytesIO(data)
    bio.name = name
    return az.load_statement(bio, password or None)


def card_grid(items):
    cells = "".join(f'<div class="kpi"><div class="v" style="font-size:1.15rem">{html.escape(t)}</div>'
                    f'<div class="s" style="font-size:.9rem;opacity:.8;margin-top:6px">{html.escape(b)}</div></div>'
                    for t, b in items)
    st.markdown(f'<div class="kpis">{cells}</div>', unsafe_allow_html=True)


PERIOD_LABELS = {"Last 1 month": "1 month", "Last 3 months": "3 months", "Last 6 months": "6 months", "Last 1 year": "1 year"}


def connect_panel(prefix):
    """Pick a bank or app and a period; get the exact steps to download that statement."""
    st.subheader("Get your transactions")
    st.caption("Choose where your money is and how far back you want to look, and you'll see exactly what to tap.")
    left, right = st.columns(2)
    with left:
        where = st.selectbox("Where are your transactions?", list(guides.GUIDES), key=prefix + "_where")
    with right:
        label = st.selectbox("How far back?", list(PERIOD_LABELS), index=2, key=prefix + "_period")
    end = date.today()
    start = end - timedelta(days=az.PERIOD_DAYS[PERIOD_LABELS[label]] - 1)
    guide = guides.GUIDES[where]
    fill = {"period": label.lower(), "start": f"{start:%d %b %Y}", "end": f"{end:%d %b %Y}"}
    for i, step in enumerate(guide["steps"], 1):
        st.markdown(f"**{i}.** {step.format(**fill)}")
    st.markdown(f"**{len(guide['steps']) + 1}.** Add the file in the sidebar (on a phone, tap the arrow at the top left to open it), "
                "or save it in the `statements` folder and refresh this page.")
    st.caption(guide.get("note", "") + " Steps come from each bank's or app's public help pages and can differ slightly by version.")


def welcome():
    """Shown until the first real statement is added (no fake numbers)."""
    st.title("💸 UPI Spend Analyzer")
    st.markdown("See where your money really goes across all your UPI apps. Everything runs on your own computer, "
                "and nothing is uploaded anywhere.")
    st.write("")
    card_grid([("1. Download", "Export your transaction statement from your payment app or bank, as a PDF, Excel or CSV file."),
               ("2. Add", "Open the sidebar and add the files, or put them in the statements folder and refresh the page."),
               ("3. Explore", "Pick a bank account and a period (1 month to 1 year), then get categories, trends, budgets and insights.")])
    st.write("")
    connect_panel("welcome")
    st.write("")
    st.subheader("Supported statements")
    st.markdown("- **PhonePe**: CSV or PDF\n- **Google Pay**: PDF\n- **Paytm**: PDF\n- **Fam** and **Navi**: PDF\n"
                "- **Bank statements**: CSV, Excel or PDF with a transaction table")
    st.caption("Mix as many apps and months as you like. Overlapping statements are de-duplicated automatically. "
               "Want to see what the dashboard looks like first? Tick \"Preview with demo data\" in the sidebar.")


# ------------------------------------------------------------------ data sources
st.sidebar.header("Data")
uploads = st.sidebar.file_uploader("Add statements (PhonePe, Google Pay, Paytm, bank CSV/Excel/PDF)",
                                   type=["csv", "pdf", "xlsx"], accept_multiple_files=True)
password = st.sidebar.text_input("PDF password (only if your bank protected the file)", type="password",
                                 help="Used only to open the file in this session. It is never saved.")
folder = st.sidebar.text_input("Auto-load folder", "statements",
                               help="Every CSV/PDF in this folder is loaded automatically. Drop new statements in and refresh.")
files = [(f.name, f.getvalue()) for f in (uploads or [])]
for path in az.list_statement_files(folder):
    with open(path, "rb") as fh:
        files.append((os.path.basename(path), fh.read()))

frames = []
for name, data in files:
    try:
        frames.append(parse_bytes(name, data, password))
    except Exception as e:  # noqa: BLE001
        st.sidebar.warning(f"{name}: {e}")
if not frames:
    demo = st.sidebar.checkbox("Preview with demo data", value=False,
                               help="Fake, generated transactions just to look around. Your real statements are never mixed with it.")
    if not demo:
        welcome()
        st.stop()
    frames = [az.load_statement("sample_statement.csv")]
    st.warning("Demo data: these transactions are generated, not yours. Add your statements to see real numbers.")

LABELS_PATH, BUDGET_PATH = "merchants.csv", "budgets.json"
alld = az.apply_labels(az.combine(frames), az.load_labels(LABELS_PATH))
dates = pd.to_datetime(alld["date"])
lo, hi = dates.min().date(), dates.max().date()

st.sidebar.header("Filters")
alld["account"] = alld["account"].replace("", "Unspecified")
accounts = sorted(alld["account"].unique())
sel_acc = st.sidebar.multiselect("Bank account", accounts, default=accounts,
                                 help="Accounts are read from your statements, so the same bank account is recognised across apps.")
period = st.sidebar.radio("Period", [*az.PERIOD_DAYS, "All time", "Custom"], index=4, horizontal=True,
                          help="Counted back from your latest transaction.")
if period == "Custom":
    rng = st.sidebar.date_input("Date range", (lo, hi), min_value=lo, max_value=hi)
    d0, d1 = (rng[0], rng[1]) if isinstance(rng, (tuple, list)) and len(rng) == 2 else (lo, hi)
else:
    d0, d1 = az.period_bounds(lo, hi, period)
apps = sorted(alld["source"].unique())
sel_apps = st.sidebar.multiselect("Apps", apps, default=apps)
cats = sorted(alld["category"].unique())
sel_cats = st.sidebar.multiselect("Categories", cats, default=cats)

mask = (dates.dt.date >= d0) & (dates.dt.date <= d1) & alld["source"].isin(sel_apps) & alld["category"].isin(sel_cats) & alld["account"].isin(sel_acc)
df = alld[mask].reset_index(drop=True)
k = az.kpis(df)

st.title("💸 UPI Spend Analyzer")
st.caption(f"{len(df)} transactions · {', '.join(sel_acc) or 'no account selected'} · {d0:%d %b %Y} to {d1:%d %b %Y}")
if not k:
    st.info("No spending in the current selection. Widen the filters in the sidebar.")
    st.stop()

kpi_grid([("Total spent", f"₹{k['spent']:,.0f}", f"{k['txns']} payments"),
          ("Per day", f"₹{k['per_day']:,.0f}", f"over {k['days']} days"),
          ("Money received", f"₹{k['received']:,.0f}", "incoming UPI"),
          ("Top category", k["top_category"], f"{k['top_share']:.0%} of spend"),
          ("Uncategorized", f"{k['uncategorized']:.0%}", "of payments in 'Other'")])
st.write("")

conn = az.to_sqlite(df)
tab_over, tab_cat, tab_merch, tab_time, tab_tx, tab_label, tab_budget, tab_add = st.tabs(
    ["Overview", "Categories", "Merchants", "Patterns", "Transactions", "Labels", "Budgets", "Add data"])


# ------------------------------------------------------------------ charts
def chart_daily():
    d = az.daily_spend(df)
    bars = alt.Chart(d).mark_bar(opacity=0.55, color=TEAL).encode(
        x=alt.X("date:T", title=None), y=alt.Y("spend:Q", title="₹ per day"),
        tooltip=[alt.Tooltip("date:T"), alt.Tooltip("spend:Q", title="Spent", format=",.0f")])
    line = alt.Chart(d).mark_line(color=AMBER, strokeWidth=2.5).encode(
        x="date:T", y="avg7:Q", tooltip=[alt.Tooltip("avg7:Q", title="7-day average", format=",.0f")])
    show((bars + line).properties(height=280))


def chart_period():
    g, unit = az.spend_by_period(df)
    show(alt.Chart(g).mark_bar().encode(
        x=alt.X("period:O", title=unit), y=alt.Y("spend:Q", title="₹"),
        color=alt.Color("category:N", scale=PALETTE, legend=alt.Legend(title=None, orient="bottom")),
        tooltip=[alt.Tooltip("period:O", title=unit), alt.Tooltip("category:N"),
                 alt.Tooltip("spend:Q", title="Spent", format=",.0f")]).properties(height=300))


def chart_pace():
    m = az.month_cumulative(df)
    show(alt.Chart(m).mark_line(strokeWidth=2.5).encode(
        x=alt.X("day:Q", title="Day of month"), y=alt.Y("cumulative:Q", title="Running total (₹)"),
        color=alt.Color("month:N", legend=alt.Legend(title=None, orient="bottom")),
        tooltip=["month:N", "day:Q", alt.Tooltip("cumulative:Q", format=",.0f")]).properties(height=280))


def chart_donut(by_cat):
    show(alt.Chart(by_cat).mark_arc(innerRadius=70, outerRadius=135).encode(
        theta=alt.Theta("spend:Q"), color=alt.Color("category:N", scale=PALETTE, legend=alt.Legend(title=None, orient="bottom")),
        tooltip=["category:N", alt.Tooltip("spend:Q", title="Spent", format=",.0f")]).properties(height=320))


def chart_cat_bars(by_cat):
    show(alt.Chart(by_cat).mark_bar().encode(
        y=alt.Y("category:N", sort="-x", title=None), x=alt.X("spend:Q", title="₹"),
        color=alt.Color("category:N", scale=PALETTE, legend=None),
        tooltip=["category:N", alt.Tooltip("spend:Q", title="Spent", format=",.0f")]).properties(height=320))


def chart_merchants(top):
    show(alt.Chart(top).mark_bar(color=TEAL).encode(
        y=alt.Y("merchant:N", sort="-x", title=None), x=alt.X("spend:Q", title="₹"),
        tooltip=["merchant:N", "txns:Q", alt.Tooltip("spend:Q", title="Spent", format=",.0f")]).properties(height=360))


def chart_weekday():
    w = az.weekday_stats(df)
    show(alt.Chart(w).mark_bar(color=TEAL).encode(
        x=alt.X("weekday:N", sort=az.WEEKDAYS, title=None, axis=alt.Axis(labelAngle=-30)),
        y=alt.Y("avg_spend:Q", title="Average ₹ per day"),
        tooltip=["weekday:N", alt.Tooltip("avg_spend:Q", title="Average", format=",.0f")]).properties(height=280))


def chart_heatmap():
    h = az.calendar_heatmap(df)
    show(alt.Chart(h).mark_rect(cornerRadius=3).encode(
        x=alt.X("week:O", title="Week starting"), y=alt.Y("weekday:O", sort=az.WEEKDAYS, title=None),
        color=alt.Color("spend:Q", scale=alt.Scale(scheme="tealblues"), title="₹"),
        tooltip=["week:O", "weekday:O", alt.Tooltip("spend:Q", title="Spent", format=",.0f")]).properties(height=260))


# ------------------------------------------------------------------ tabs
with tab_over:
    for line in az.insights(df):
        st.markdown(f'<div class="note">{html.escape(line)}</div>', unsafe_allow_html=True)
    st.download_button("Download findings (Markdown, no names)", az.summary_markdown(df), "findings.md", "text/markdown",
                       help="Totals, top categories and insights without merchant or people names, safe to paste in a README.")
    st.subheader("Daily spending")
    safe("the daily chart", chart_daily)
    left, right = st.columns(2)
    with left:
        st.subheader("Spend by category over time")
        safe("the category chart", chart_period)
    with right:
        st.subheader("This month vs earlier months")
        if len(az.month_cumulative(df)["month"].unique()) >= 2:
            safe("the pace chart", chart_pace)
        else:
            st.caption("Needs data from at least two months.")
    st.subheader("Heads-up")
    monthly = az.run(conn, "monthly_total")
    if len(monthly) >= 3:
        st.metric("Forecast for next month", f"₹{az.forecast_next_month(monthly.set_index('month')['spend']):,.0f}")
    else:
        st.caption("A next-month forecast appears once you have three or more months of data.")
    unusual = az.weekly_anomalies(df)
    for _, r in unusual.head(5).iterrows():
        st.warning(f"{r['category']}: ₹{r['amount']:,.0f} in the week {r['week']} is {r['ratio']}x your usual (₹{r['usual']:,.0f}).")
    if unusual.empty:
        st.success("No unusual weeks found.")

with tab_cat:
    by_cat = az.run(conn, "monthly_by_category").groupby("category", as_index=False)["spend"].sum()
    by_cat = by_cat.sort_values("spend", ascending=False)
    left, right = st.columns(2)
    with left:
        safe("the donut chart", chart_donut, by_cat[by_cat["spend"] > 0])
    with right:
        safe("the category bars", chart_cat_bars, by_cat)
    by_cat["share"] = (by_cat["spend"] / by_cat["spend"].sum() * 100).round(1)
    st.dataframe(by_cat.rename(columns={"category": "Category", "spend": "Spent (₹)", "share": "Share (%)"}), hide_index=True)

with tab_merch:
    top = az.run(conn, "top_merchants")
    left, right = st.columns([3, 2])
    with left:
        safe("the merchants chart", chart_merchants, top)
    with right:
        st.subheader("Recurring payments")
        rec = az.run(conn, "recurring")
        if rec.empty:
            st.caption("Same merchant, similar amount, three or more months. Needs a longer history.")
        else:
            st.dataframe(rec, hide_index=True)

with tab_time:
    left, right = st.columns(2)
    with left:
        st.subheader("Average spend by weekday")
        safe("the weekday chart", chart_weekday)
    with right:
        st.subheader("Spending calendar")
        safe("the calendar heatmap", chart_heatmap)

with tab_tx:
    q = st.text_input("Search merchant")
    view = df[["date", "merchant", "category", "amount", "type", "source"]]
    if q:
        view = view[view["merchant"].str.contains(q, case=False, regex=False)]
    st.dataframe(view, hide_index=True)
    st.download_button("Download as CSV", view.to_csv(index=False), "transactions.csv", "text/csv")

with tab_label:
    st.caption("Give a merchant a category once and it sticks. Labels are saved in merchants.csv next to the app "
               "and override the built-in rules. Shops (local) and People are guesses from the UPI ID.")

    def label_editor():
        loose = df[(df["type"] == "DEBIT") & df["category"].isin(["Other", "People", "Shops (local)"])]
        todo = (loose.groupby("merchant", as_index=False).agg(payments=("amount", "size"), spend=("amount", "sum"))
                .sort_values("spend", ascending=False).head(25))
        if todo.empty:
            st.success("Every payment already has a specific category.")
            return
        todo["category"] = ""
        options = [""] + sorted((set(az.RULES) | set(az.TAG_MAP.values()) | {"Shops (local)", "People"}) - {"Self transfer"})
        edited = st.data_editor(todo, hide_index=True, disabled=["merchant", "payments", "spend"], key="label_editor",
                                column_config={"category": st.column_config.SelectboxColumn("Category", options=options),
                                               "spend": st.column_config.NumberColumn("Spent (₹)", format="%.0f")})
        if st.button("Save labels"):
            chosen = edited[edited["category"] != ""].rename(columns={"merchant": "match"})
            if chosen.empty:
                st.info("Pick a category for at least one merchant first.")
            else:
                n = az.save_labels(chosen, LABELS_PATH)
                st.success(f"Saved {n} label(s).")
                st.rerun()

    safe("the label editor", label_editor)

with tab_budget:
    def budget_ui():
        saved = az.load_budgets(BUDGET_PATH)
        ranked = df[df["type"] == "DEBIT"].groupby("category")["amount"].sum().sort_values(ascending=False)
        names = [c for c in ranked.index if ranked[c] > 0][:8]
        st.caption("Set a monthly limit per category (0 means no limit). Progress is for the latest month in your data, "
                   "and the projection assumes you keep the same daily pace.")
        cols, chosen = st.columns(2), {}
        for i, name in enumerate(names):
            chosen[name] = cols[i % 2].number_input(f"{name} (₹ per month)", min_value=0, step=100,
                                                    value=int(saved.get(name, 0)), key=f"budget_{name}")
        if st.button("Save budgets"):
            az.save_budgets({**saved, **chosen}, BUDGET_PATH)
            st.success("Budgets saved.")
        active = {k: v for k, v in {**saved, **chosen}.items() if v > 0}
        if not active:
            st.info("Enter a limit above to see your progress.")
            return
        for _, r in az.budget_status(df, active).iterrows():
            icon = {"over": "🔴", "watch": "🟠", "ok": "🟢"}[r["status"]]
            st.markdown(f"{icon} **{r['category']}**: ₹{r['spent']:,.0f} of ₹{r['budget']:,.0f}")
            st.progress(float(min(max(r["pct"], 0.0), 1.0)))
            if r["status"] == "watch":
                st.caption(f"At this pace you will reach about ₹{r['projected']:,.0f} by month end.")
            elif r["status"] == "over":
                st.caption(f"Over budget by ₹{r['spent'] - r['budget']:,.0f}.")

    safe("the budgets", budget_ui)

with tab_add:
    connect_panel("tab")
    st.subheader("What's loaded")
    st.dataframe(az.coverage_table(alld), hide_index=True)
    st.caption("Check that each app and bank account covers the period you want. Add more statements to fill any gaps.")
