from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pandas as pd
import streamlit as st


ROOT = Path(__file__).resolve().parent
OUTPUTS = ROOT / "outputs"
ORDERS_FILE = OUTPUTS / "clean_orders.csv"
ASSIGNMENTS_FILE = OUTPUTS / "customer_assignment.csv"
EFFECTS_FILE = OUTPUTS / "experiment_effects.csv"
BALANCE_FILE = OUTPUTS / "experiment_balance.csv"
FORECAST_FILE = OUTPUTS / "night_demand_forecast.csv"
DAY_HABIT_FILE = OUTPUTS / "daytime_habit.csv"
REPORT_FILE = OUTPUTS / "report.md"
MEMO_FILE = OUTPUTS / "cfo_memo.md"
ANSWERS_FILE = OUTPUTS / "answers.csv"
QUERIES_FILE = OUTPUTS / "queries.sql"
AUDIT_FILE = OUTPUTS / "quality_audit.csv"
LAUNCH = pd.Timestamp("2026-09-28 00:00:00")
REQUIRED_OUTPUTS = (
    ORDERS_FILE,
    ASSIGNMENTS_FILE,
    EFFECTS_FILE,
    BALANCE_FILE,
    FORECAST_FILE,
    DAY_HABIT_FILE,
)

st.set_page_config(
    page_title="Night Owl | Zippto",
    page_icon="🌙",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    :root {
      --ink: #172338; --muted: #68758a; --paper: #f5f7fb;
      --navy: #101c32; --violet: #7357ef; --mint: #22b88a;
      --orange: #ee8b43; --line: #e6eaf1;
    }
    html, body, [class*="css"] { font-family: 'Aptos', 'Segoe UI', sans-serif; }
    .stApp { background: var(--paper); color: var(--ink); }
    [data-testid="stHeader"] { background: rgba(245,247,251,.9); }
    [data-testid="stSidebar"] { background: #fff; border-right: 1px solid var(--line); }
    .block-container { max-width: 1440px; padding-top: 2rem; padding-bottom: 4rem; }
    h1, h2, h3 { font-family: 'Aptos Display', 'Segoe UI', sans-serif; color: var(--ink); letter-spacing: -.035em; }
    h1 { font-weight: 800; }
    div[data-testid="stMetric"] {
      background: #fff; border: 1px solid var(--line); padding: 18px 20px;
      border-radius: 16px; box-shadow: 0 5px 18px rgba(27,39,62,.035);
    }
    div[data-testid="stMetricLabel"] p { color: var(--muted); font-size: .79rem; font-weight: 600; }
    div[data-testid="stMetricValue"] { color: var(--ink); font-family: 'Aptos Display','Segoe UI',sans-serif; font-size: 1.65rem; }
    .hero {
      background: radial-gradient(circle at 85% 12%, rgba(119,91,255,.35), transparent 30%),
                  linear-gradient(118deg, #101c32 0%, #1b2b4a 62%, #26345b 100%);
      border-radius: 24px; padding: 32px 38px; color: white; margin-bottom: 22px;
      box-shadow: 0 14px 36px rgba(18,30,54,.15);
    }
    .hero h1 { color: white; font-size: 2.45rem; margin: 0 0 6px 0; }
    .hero p { color: #d3dbeb; margin: 0; font-size: 1rem; }
    .eyebrow { color: #a99aff; font-size: .74rem; font-weight: 700; letter-spacing: .16em;
      text-transform: uppercase; margin-bottom: 10px; }
    .decision {
      background: #fff; border: 1px solid #f2c99e; border-left: 5px solid var(--orange);
      border-radius: 14px; padding: 15px 19px; margin: 15px 0 21px 0;
      box-shadow: 0 4px 14px rgba(27,39,62,.025);
    }
    .decision strong { color: #a6571d; }
    .section-note { color: var(--muted); font-size: .89rem; margin-top: -.5rem; }
    .source-note { color: var(--muted); font-size: .76rem; border-top: 1px solid var(--line);
      padding-top: 14px; margin-top: 28px; }
    div[data-testid="stTabs"] button { font-weight: 600; }
    </style>
    """,
    unsafe_allow_html=True,
)

missing_outputs = [path.name for path in REQUIRED_OUTPUTS if not path.exists()]
if missing_outputs:
    st.info("Preparing the analysis data for this dashboard. The source dataset is downloaded locally once.")
    try:
        with st.spinner("Downloading and analyzing the supplied dataset…"):
            subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "inspect_dataset.py")],
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "analyze.py")],
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
            )
    except subprocess.CalledProcessError as error:
        details = error.stderr.strip() or error.stdout.strip() or str(error)
        st.error(f"Could not prepare dashboard data: {details}")
        st.stop()
    st.cache_data.clear()


@st.cache_data
def load_csv(path: Path, **kwargs: object) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Missing {path.name}. Run `python scripts/analyze.py` first.")
    return pd.read_csv(path, **kwargs)


try:
    orders = load_csv(ORDERS_FILE, parse_dates=["local_ts"])
    assignments = load_csv(ASSIGNMENTS_FILE, parse_dates=["assigned_at"])
    experiment_effects = load_csv(EFFECTS_FILE)
    experiment_balance = load_csv(BALANCE_FILE)
    forecast = load_csv(FORECAST_FILE)
    day_habit = load_csv(DAY_HABIT_FILE)
except FileNotFoundError as error:
    st.error(str(error))
    st.stop()

orders["week_start"] = orders["week_start"].astype(str)
assignments["city"] = assignments["city"].astype(str)
assignments["experiment_group"] = assignments["experiment_group"].astype(str)
orders = orders[orders["local_ts"] >= LAUNCH].copy()

st.markdown(
    """
    <div class="hero">
      <div class="eyebrow">Zippto · 8-week launch review · 4 cities</div>
      <h1>Night Owl Economics</h1>
      <p>Are midnight orders building a habit—or quietly burning cash?</p>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.markdown("## Explore the data")
    st.caption("Filters update the headline metrics, charts and order drill-down.")
    city_options = sorted(orders["city"].dropna().unique())
    band_options = sorted(orders["hour_band"].dropna().unique())
    week_options = sorted(orders["week_start"].dropna().unique())
    group_options = sorted(orders["experiment_group"].dropna().unique())
    selected_cities = st.multiselect("City", city_options, default=city_options)
    selected_bands = st.multiselect("Hour band", band_options, default=band_options)
    selected_weeks = st.multiselect("Week starting", week_options, default=week_options)
    selected_groups = st.multiselect("Experiment group", group_options, default=group_options)
    st.divider()
    st.caption("Night window: 00:00–03:59 IST")
    st.caption("Launch cohort: from 28 Sep 2026")

filtered = orders[
    orders["city"].isin(selected_cities)
    & orders["hour_band"].isin(selected_bands)
    & orders["week_start"].isin(selected_weeks)
    & orders["experiment_group"].isin(selected_groups)
].copy()

night_orders = filtered[filtered["is_night"].eq(1)]
per_customer_nights = night_orders.groupby("customer_id").size()
night_repeat = (
    100 * per_customer_nights.ge(2).sum() / len(per_customer_nights)
    if len(per_customer_nights) else 0.0
)
count_orders = len(filtered)
net_gmv = float((filtered["gmv"] - filtered["refund_gmv"]).sum())
average_order_value = float(filtered["gmv"].mean()) if count_orders else 0.0
margin_per_order = float(filtered["contribution_margin"].mean()) if count_orders else 0.0
on_time_pct = 100 * float(filtered["on_time"].mean()) if count_orders else 0.0
night_share = 100 * len(night_orders) / count_orders if count_orders else 0.0
night_cm = float(night_orders["contribution_margin"].mean()) if len(night_orders) else 0.0

if len(night_orders) and night_cm < 0:
    decision_text = (
        f"<strong>Recommendation · Hold broad expansion.</strong> Night contribution is "
        f"INR {night_cm:,.2f} per order in the current selection. The offer is creating "
        "frequency; improve city-level economics before scaling."
    )
else:
    decision_text = (
        "<strong>Filtered view.</strong> Review the complete launch period before making "
        "an expansion decision; this selection may omit loss-making city/hour segments."
    )
st.markdown(f'<div class="decision">{decision_text}</div>', unsafe_allow_html=True)

st.markdown("### Launch-period pulse")
metric_cols = st.columns(6)
metric_cols[0].metric("Delivered orders", f"{count_orders:,}")
metric_cols[1].metric("Net GMV · INR", f"{net_gmv:,.0f}")
metric_cols[2].metric("Gross AOV · INR", f"{average_order_value:,.2f}")
metric_cols[3].metric("Margin / order · INR", f"{margin_per_order:,.2f}")
metric_cols[4].metric("Night order share", f"{night_share:.1f}%")
metric_cols[5].metric("Night repeat rate", f"{night_repeat:.1f}%")
st.caption(f"On-time delivery in the selected orders: **{on_time_pct:.1f}%**")

overview_tab, economics_tab, experiment_tab, drilldown_tab, report_tab = st.tabs(
    ["Overview", "Unit economics", "Experiment", "Order explorer", "Case files"]
)

with overview_tab:
    trend_col, city_col = st.columns([1.3, 1])
    with trend_col:
        st.markdown("### Orders over time")
        st.markdown('<p class="section-note">Night volume versus daytime demand, by launch week.</p>',
                    unsafe_allow_html=True)
        if filtered.empty:
            st.info("No orders match the current filters.")
        else:
            weekly = filtered.groupby(["week_start", "is_night"], as_index=False).agg(
                orders=("order_id", "count")
            )
            weekly["Period"] = weekly["is_night"].map({1: "Night", 0: "Day"})
            weekly = weekly.pivot(index="week_start", columns="Period", values="orders").fillna(0)
            st.line_chart(weekly, color=["#7357ef", "#a9b3c5"], height=310)
    with city_col:
        st.markdown("### Night margin by city")
        st.markdown('<p class="section-note">Contribution per cleaned night order · INR.</p>',
                    unsafe_allow_html=True)
        if night_orders.empty:
            st.info("No night orders match the current filters.")
        else:
            city_margin = night_orders.groupby("city").agg(
                margin_per_order=("contribution_margin", "mean")
            ).sort_values("margin_per_order")
            st.bar_chart(city_margin, color="#7357ef", horizontal=True, height=310)
    left, right = st.columns([1, 1])
    with left:
        st.markdown("### Delivery promise")
        st.markdown('<p class="section-note">Share delivered within promised minutes.</p>',
                    unsafe_allow_html=True)
        if not filtered.empty:
            on_time_by_period = filtered.groupby("is_night")["on_time"].mean().mul(100)
            on_time_by_period.index = on_time_by_period.index.map({0: "Day", 1: "Night"})
            st.bar_chart(on_time_by_period, color="#22b88a", height=230)
    with right:
        st.markdown("### City demand mix")
        if not filtered.empty:
            city_mix = filtered.groupby("city").agg(
                orders=("order_id", "count"),
                night_orders=("is_night", "sum"),
            )
            city_mix["night_share_pct"] = 100 * city_mix["night_orders"] / city_mix["orders"]
            st.dataframe(
                city_mix[["orders", "night_orders", "night_share_pct"]]
                .sort_values("orders", ascending=False)
                .style.format({"orders": "{:,.0f}", "night_orders": "{:,.0f}", "night_share_pct": "{:.1f}%"}),
                use_container_width=True,
            )
    st.markdown("### Daytime habit among night users")
    st.markdown(
        '<p class="section-note">Descriptive customer-level comparison since launch; night behavior '
        'is self-selected, so this is not a causal estimate.</p>',
        unsafe_allow_html=True,
    )
    st.dataframe(
        day_habit.style.format({
            "night_user_n": "{:,.0f}",
            "no_night_user_n": "{:,.0f}",
            "night_user_mean": "{:,.2f}",
            "no_night_user_mean": "{:,.2f}",
            "difference": "{:,.2f}",
            "ci95_low": "{:,.2f}",
            "ci95_high": "{:,.2f}",
            "p_value": "{:.3g}",
        }),
        use_container_width=True,
        hide_index=True,
    )

with economics_tab:
    st.markdown("### Where does each rupee go?")
    st.markdown(
        '<p class="section-note">Revenue and direct costs by city and hour band. Night-store overhead '
        'is charged across every enabled-store night in the launch window, including zero-order nights.</p>',
        unsafe_allow_html=True,
    )
    if filtered.empty:
        st.info("No orders match the current filters.")
    else:
        economics = filtered.groupby(["city", "hour_band"], observed=True).agg(
            orders=("order_id", "count"),
            gmv=("gmv", "sum"),
            refunds=("refund_gmv", "sum"),
            net_revenue=("net_revenue", "sum"),
            rider_cost=("rider_cost", "sum"),
            packaging_cost=("packaging_cost", "sum"),
            night_store_cost=("night_store_fixed_cost", "sum"),
            contribution_margin=("contribution_margin", "sum"),
        ).reset_index()
        economics["margin_per_order"] = economics["contribution_margin"] / economics["orders"]
        city_col, band_col = st.columns(2)
        with city_col:
            st.markdown("#### Margin per order · INR")
            city_hour = economics.pivot(index="city", columns="hour_band", values="margin_per_order")
            st.dataframe(
                city_hour.style.format("{:,.2f}").background_gradient(cmap="RdYlGn", axis=None),
                use_container_width=True,
            )
        with band_col:
            st.markdown("#### Order volume by hour band")
            band_volume = economics.groupby("hour_band", observed=True)["orders"].sum()
            st.bar_chart(band_volume, color="#22b88a", horizontal=True, height=330)
        st.markdown("#### Margin bridge by city")
        bridge = economics.groupby("city").agg(
            net_revenue=("net_revenue", "sum"),
            rider_cost=("rider_cost", "sum"),
            packaging_cost=("packaging_cost", "sum"),
            night_store_cost=("night_store_cost", "sum"),
            contribution_margin=("contribution_margin", "sum"),
        )
        st.dataframe(
            bridge.style.format("{:,.0f}").background_gradient(
                subset=["contribution_margin"], cmap="RdYlGn"
            ),
            use_container_width=True,
        )
        with st.expander("How contribution margin is calculated"):
            st.markdown(
                "**Net revenue** = 22% × (GMV − discounts − linked refunds) + delivery fee. "
                "Then subtract hour-specific rider cost, packaging, and allocated night-store cost. "
                "The full fixed cost remains in city totals; the dashboard only spreads it over the "
                "city's night orders when showing per-order margin."
            )

with experiment_tab:
    st.markdown("### Free delivery: more nights, better economics?")
    st.markdown(
        '<p class="section-note">Intention-to-treat: every assigned customer stays in the denominator, '
        'including zero-order customers. Confidence intervals are 95%.</p>',
        unsafe_allow_html=True,
    )
    st.caption(
        "The table below responds to the selected city, week and hour filters. The inference table "
        "and randomization checks below it report the full launch cohort."
    )
    selection_assignments = assignments[
        assignments["city"].isin(selected_cities)
        & assignments["experiment_group"].isin(selected_groups)
    ]
    group_counts = selection_assignments.groupby("experiment_group").size()
    selected_orders = filtered[filtered["is_night"].eq(1)]
    arm_rows = []
    for arm in selected_groups:
        users = int(group_counts.get(arm, 0))
        arm_orders = selected_orders[selected_orders["experiment_group"].eq(arm)]
        n_orders = len(arm_orders)
        active = arm_orders["customer_id"].nunique()
        gross = float(arm_orders["gmv"].sum())
        contribution = float(arm_orders["contribution_margin"].sum())
        arm_rows.append({
            "Experiment arm": arm.replace("_", " ").title(),
            "Assigned users": users,
            "Night orders": n_orders,
            "Night conversion": active / users if users else 0,
            "Night orders / assigned user": n_orders / users if users else 0,
            "Night AOV · INR": gross / n_orders if n_orders else 0,
            "Margin / assigned user · INR": contribution / users if users else 0,
            "Margin / night order · INR": contribution / n_orders if n_orders else 0,
        })
    if arm_rows:
        arms = pd.DataFrame(arm_rows)
        st.dataframe(
            arms.style.format({
                "Assigned users": "{:,.0f}",
                "Night orders": "{:,.0f}",
                "Night conversion": "{:.1%}",
                "Night orders / assigned user": "{:.3f}",
                "Night AOV · INR": "{:,.2f}",
                "Margin / assigned user · INR": "{:,.2f}",
                "Margin / night order · INR": "{:,.2f}",
            }),
            use_container_width=True,
            hide_index=True,
        )
    st.markdown("#### Effect estimates and uncertainty")
    st.dataframe(
        experiment_effects.style.format({
            "free_delivery": "{:,.4f}",
            "control": "{:,.4f}",
            "absolute_effect": "{:,.4f}",
            "relative_lift_pct": "{:,.2f}%",
            "ci95_low": "{:,.4f}",
            "ci95_high": "{:,.4f}",
            "p_value": "{:.3g}",
        }).background_gradient(subset=["p_value"], cmap="RdYlGn_r"),
        use_container_width=True,
        hide_index=True,
    )
    st.markdown("#### Assignment balance")
    st.dataframe(
        experiment_balance.style.format({
            "free_delivery_mean": "{:,.3f}",
            "control_mean": "{:,.3f}",
            "standardized_mean_difference": "{:,.3f}",
            "p_value": "{:.3g}",
        }),
        use_container_width=True,
        hide_index=True,
    )
    weekly_file = OUTPUTS / "experiment_weekly.csv"
    if weekly_file.exists():
        weekly_trial = pd.read_csv(weekly_file, parse_dates=["week_start"])
        gap = weekly_trial.drop_duplicates("week_start").set_index("week_start")[
            ["free_delivery", "control"]
        ]
        st.markdown("#### Weekly night orders per assigned user")
        st.line_chart(gap, color=["#7357ef", "#a9b3c5"], height=280)
    st.markdown("#### Four-week night demand forecast")
    if not forecast.empty:
        st.dataframe(forecast, use_container_width=True, hide_index=True)
    with st.expander("Method and caveats"):
        st.markdown(
            "Arm-level effects use the full assigned-user population. Conversion compares users "
            "with at least one night order; frequency counts all night orders. The 95% intervals "
            "use a user-level Welch/delta-method or two-proportion approximation. Weekly trends are "
            "descriptive and do not replace a treatment-by-week causal interaction. Signup tenure "
            "shows a small baseline imbalance; interpret p-values alongside balance checks."
        )

with drilldown_tab:
    st.markdown("### Order-level detail")
    st.markdown(
        '<p class="section-note">Filtered cleaned delivered orders. Use this view to inspect a city, '
        'hour, or experiment arm behind the aggregate figures.</p>',
        unsafe_allow_html=True,
    )
    search = st.text_input("Find order or customer ID")
    drilldown = filtered
    if search.strip():
        query = search.strip().lower()
        drilldown = drilldown[
            drilldown["order_id"].astype(str).str.lower().str.contains(query, regex=False)
            | drilldown["customer_id"].astype(str).str.lower().str.contains(query, regex=False)
        ]
    columns = [
        "order_id", "local_ts", "customer_id", "city", "store_id", "hour", "hour_band",
        "experiment_group", "gmv", "discount", "refund_gmv", "delivery_fee", "rider_cost",
        "packaging_cost", "night_store_fixed_cost", "contribution_margin", "on_time",
    ]
    st.caption(f"{len(drilldown):,} matching orders · showing at most the latest 1,000")
    st.dataframe(
        drilldown[columns].sort_values("local_ts", ascending=False).head(1000),
        use_container_width=True,
        hide_index=True,
        height=500,
    )

with report_tab:
    st.markdown("### Selection-round deliverables")
    st.markdown(
        "Everything is reproducible from the downloaded source data. Use the buttons below to "
        "review the report or download the key files for your submission."
    )
    download_cols = st.columns(4)
    if REPORT_FILE.exists():
        download_cols[0].download_button(
            "Download full report",
            REPORT_FILE.read_bytes(),
            file_name="zippto_night_owl_report.md",
            mime="text/markdown",
            use_container_width=True,
        )
    if MEMO_FILE.exists():
        download_cols[1].download_button(
            "Download CFO memo",
            MEMO_FILE.read_bytes(),
            file_name="zippto_cfo_memo.md",
            mime="text/markdown",
            use_container_width=True,
        )
    if ANSWERS_FILE.exists():
        download_cols[2].download_button(
            "Download 12 answers",
            ANSWERS_FILE.read_bytes(),
            file_name="zippto_answers.csv",
            mime="text/csv",
            use_container_width=True,
        )
    if AUDIT_FILE.exists():
        download_cols[3].download_button(
            "Download quality audit",
            AUDIT_FILE.read_bytes(),
            file_name="zippto_quality_audit.csv",
            mime="text/csv",
            use_container_width=True,
        )
    if QUERIES_FILE.exists():
        st.download_button(
            "Download SQL queries",
            QUERIES_FILE.read_bytes(),
            file_name="zippto_queries.sql",
            mime="text/sql",
        )
    with st.expander("Read the CFO memo"):
        if MEMO_FILE.exists():
            st.markdown(MEMO_FILE.read_text(encoding="utf-8"))
    with st.expander("Read the full analysis report"):
        if REPORT_FILE.exists():
            st.markdown(REPORT_FILE.read_text(encoding="utf-8"))
    st.info(
        "This dashboard and its downloads are local. When you are ready, publish the repository "
        "yourself and deploy the Streamlit app if you need public URLs for the selection submission."
    )

st.markdown(
    '<div class="source-note">Source: supplied Zippto Night Owl v1.1 dataset. '
    'Cleaning, cost definitions, experiment checks and query-backed answers are documented in '
    '<code>outputs/report.md</code>. Prepared as a local selection-round case study; not published.</div>',
    unsafe_allow_html=True,
)
